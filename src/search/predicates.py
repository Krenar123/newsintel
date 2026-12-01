"""Database-aware full-text predicates used by search and client intelligence.

The two dialects have to agree. Development runs on SQLite, where a
term matches as a substring, and production runs on PostgreSQL, where
it matched as a whole lexeme -- and the ``simple`` configuration does
no stemming, so "тендерот" is one lexeme and a watchlist on "тендер"
matched nothing at all. In a language that inflects as heavily as
Macedonian that is most of a client's coverage, disappearing on the
day the product is deployed and in no test, because the suite has
only ever run on SQLite.

The PostgreSQL side asks for a prefix now, which is what the SQLite
side has always meant for a suffixed word, and keeps the index that
the dialect branch exists for.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from sqlalchemy import and_, func, literal_column, or_

from src.models.database import Article, Entity, EntityStatus
from src.search.normalization import search_variants


_SIMPLE_CONFIG = literal_column("'simple'::regconfig")

# Word characters only. to_tsquery raises on malformed input rather
# than returning nothing, so the term is rebuilt from its words
# instead of being escaped.
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _prefix_tsquery(value: str) -> str | None:
    """``тендер`` -> ``тендер:*``; ``јавна набавка`` -> ``јавна:* & набавка:*``."""
    tokens = _WORD_RE.findall(value or "")
    if not tokens:
        return None
    return " & ".join(f"{token}:*" for token in tokens)


def _fts_conditions(column, values: list[str]):
    """Prefix-matched full-text conditions, or None when none are usable."""
    vector = func.to_tsvector(_SIMPLE_CONFIG, func.coalesce(column, ""))
    conditions = []
    for value in values:
        query = _prefix_tsquery(value)
        if query is None:
            continue
        conditions.append(
            vector.op("@@")(func.to_tsquery(_SIMPLE_CONFIG, query))
        )
    return conditions


def _name_column_conditions(values: list[str]):
    """Per-token matching on an entity's own name columns.

    `search_text` is a derived column: it is rebuilt by
    `scripts/backfill_search_text.py` and goes stale whenever
    `canonicalize()` changes, which the deployment runbook has a step
    for. A row written by an older normaliser, or never backfilled at
    all, carries an empty or wrong blob -- and the entity is still
    perfectly findable by the name on it.

    The SQLite branch always read `name` and `canonical_name` beside
    the blob; the PostgreSQL branch read only the blob. So an entity
    with an empty `search_text` was found in development and invisible
    in production. Measured 1 December 2026 against a live server:
    "Петровска" returned the row on SQLite and nothing on PostgreSQL.
    """
    conditions = []
    for value in values:
        tokens = _WORD_RE.findall(value)
        if not tokens:
            continue
        conditions.append(and_(*[
            or_(
                Entity.canonical_name.ilike(f"%{token}%"),
                Entity.name.ilike(f"%{token}%"),
            )
            for token in tokens
        ]))
    return conditions


def client_publishable_entity_filter():
    """SQL predicate for entities approved for client-facing surfaces."""
    return Entity.status == EntityStatus.APPROVED


def is_client_publishable_entity(entity: Entity | None) -> bool:
    """In-memory equivalent of client_publishable_entity_filter."""
    return bool(entity and entity.status == EntityStatus.APPROVED)


def article_text_match(session, terms: Iterable[str], *, exact: bool = False):
    """Build a PostgreSQL FTS predicate with a portable development fallback."""
    values = _expanded_terms(terms, exact=exact)
    if not values:
        return None

    if _dialect_name(session) == "postgresql":
        conditions = _fts_conditions(Article.search_text, values)
        return or_(*conditions) if conditions else None

    conditions = []
    for value in values:
        # Every word of the term, not the term as one literal string.
        # A topic of "јавна набавка" never matched an article about
        # "Јавната набавка", because the adjacent substring is not
        # there -- and in Macedonian the inflected form is the one
        # that gets written. PostgreSQL already required the words
        # rather than the string, so this is also what makes the two
        # dialects agree.
        tokens = _WORD_RE.findall(value)
        if not tokens:
            continue
        conditions.append(and_(*[
            Article.search_text.ilike(f"%{token}%") for token in tokens
        ]))
    return or_(*conditions) if conditions else None


def entity_text_match(session, terms: Iterable[str], *, exact: bool = False):
    """Build an entity-name predicate using the same database strategy."""
    values = _expanded_terms(terms, exact=exact)
    if not values:
        return None

    if _dialect_name(session) == "postgresql":
        # The blob where it is good, the name columns where it is not.
        conditions = (
            _fts_conditions(Entity.search_text, values)
            + _name_column_conditions(values)
        )
        return or_(*conditions) if conditions else None

    conditions = []
    for value in values:
        tokens = _WORD_RE.findall(value)
        if not tokens:
            continue
        # Each word has to appear somewhere in the entity's own text;
        # "Христијан Мицкоски" should find the record whichever
        # column carries which half.
        conditions.append(and_(*[
            or_(
                Entity.search_text.ilike(f"%{token}%"),
                Entity.canonical_name.ilike(f"%{token}%"),
                Entity.name.ilike(f"%{token}%"),
            )
            for token in tokens
        ]))
    return or_(*conditions) if conditions else None


def _expanded_terms(terms: Iterable[str], *, exact: bool) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for term in terms:
        cleaned = str(term or "").strip()
        if not cleaned:
            continue
        candidates = [cleaned] if exact else search_variants(cleaned)
        for candidate in candidates:
            value = candidate.strip()
            key = value.casefold()
            if value and key not in seen:
                seen.add(key)
                values.append(value)
    return values[:24]


def _dialect_name(session) -> str:
    bind = session.get_bind()
    return bind.dialect.name if bind is not None else ""
