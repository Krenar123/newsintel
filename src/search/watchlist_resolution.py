# -*- coding: utf-8 -*-
"""Turning a name somebody typed into the entity the product knows.

A watchlist item of type ENTITY carries a string an operator typed and,
optionally, the id of a row in `entities`. Nothing filled that id in:
the create route took `entity_id` from whoever called it and resolved
nothing itself, so in practice the id was null and the item matched by
its text.

Measured on the processed corpus (1,578 articles, 13,998 entity
mentions), with "Христијан Мицкоски" typed into the box:

    matched by text          95 articles
    matched by registry id  116 articles

The twenty-one the text misses are the ones that inflect the name, put
it in capitals, or name him in the body under a different form --
exactly the articles a client is watching for. Nothing was found by the
text that the entity missed.

The same measurement on "Венко Филипче" says the opposite in one
respect: the entity found three the text missed, and the text found
**ten** the entity missed, every one of them an Albanian-language
article spelling him "Filipçe".

The registry knows that spelling — `Filipche` is one of his aliases and
the canonicaliser folds ç to ch. What went wrong is older than the
watchlist: those articles' mentions were attached to separate rows
(`Filipçe`, `Venko Filipçe`, `Sipas Filipçes`), all `needs_review`,
because their stored `canonical_name` was written *before* the
canonicaliser learned to fold Albanian letters and was never recomputed.
766 of the corpus's 6,707 entity rows carry a `canonical_name` the
current canonicaliser would not produce, and the unique key is
(canonical_name, entity_type), so those rows cannot merge with the
approved one and the registry's alias lookup misses them.

So resolving a name must not mean *replacing* the text with an id. An
item that has both matches by either, and a client watching a name can
only see more than they saw yesterday, never less. The id is the better
signal; the text is the one that still catches what the registry has
not learned yet.
"""

from __future__ import annotations

import dataclasses
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from src.models.database import Entity, EntityStatus
from src.processing.entity_registry import canonicalize, load_country_registry

#: Only a published entity may be attached. The review gate exists so
#: that nothing unreviewed is shown to a client as a fact about them,
#: and an entity id on a watchlist item is exactly that.
PUBLISHABLE = EntityStatus.APPROVED


@dataclasses.dataclass(frozen=True)
class Resolution:
    """What the name turned out to be, and why."""
    entity_id: Optional[int] = None
    entity_name: Optional[str] = None
    #: matched_name | matched_alias | ambiguous | not_found | not_applicable
    reason: str = "not_found"
    #: Names an operator could pick from when this was ambiguous.
    candidates: tuple[str, ...] = ()

    @property
    def resolved(self) -> bool:
        return self.entity_id is not None

    def as_dict(self) -> dict:
        return {
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "reason": self.reason,
            "candidates": list(self.candidates),
        }


def _registry_names(typed: str, country_code: str) -> list[str]:
    """The curated entity names this string could be an alias of.

    "ВМРО-ДПМНЕ" and "Mickoski" are not what the `entities` table calls
    those rows; the curated registry is what knows they are the same
    thing, so it is asked before the database is.
    """
    try:
        registry = load_country_registry(country_code)
    except Exception:
        return []
    wanted = canonicalize(typed)
    if not wanted:
        return []
    names = []
    for entity in registry.entities:
        for alias in entity.aliases:
            if canonicalize(alias.value) == wanted:
                names.append(entity.name)
                break
    return names


def _approved_by_canonical(db: Session, canonical: str) -> list[Entity]:
    if not canonical:
        return []
    return (
        db.query(Entity)
        .filter(func.lower(Entity.canonical_name) == canonical.lower())
        .filter(Entity.status == PUBLISHABLE)
        .order_by(Entity.total_mentions.desc(), Entity.id.asc())
        .all()
    )


def resolve(
    db: Session,
    value: str,
    *,
    label: Optional[str] = None,
    country_code: str = "mk",
) -> Resolution:
    """Find the one approved entity this name means, or say why not.

    Never guesses between two. A watchlist item is what a client's whole
    dashboard is built from, and an id pointing at the wrong person is
    worse than no id at all: the text fallback at least matches the
    spelling that was typed, while a wrong id silently answers every
    question about somebody else.
    """
    typed = (value or "").strip()
    if not typed:
        return Resolution(reason="not_found")

    # The typed string first, then the label, then whatever the curated
    # registry says this is an alias of.
    attempts: list[tuple[str, str]] = [(typed, "matched_name")]
    if label and canonicalize(label) != canonicalize(typed):
        attempts.append((label.strip(), "matched_name"))
    for name in _registry_names(typed, country_code):
        attempts.append((name, "matched_alias"))

    seen: set[str] = set()
    for candidate, reason in attempts:
        canonical = canonicalize(candidate)
        if not canonical or canonical in seen:
            continue
        seen.add(canonical)
        rows = _approved_by_canonical(db, canonical)
        if not rows:
            continue
        # One canonical name can carry several types -- a party and the
        # person it is named after -- and the pair is unique, not the
        # name. Picking the busier one would be a guess.
        if len(rows) > 1:
            return Resolution(
                reason="ambiguous",
                candidates=tuple(
                    f"{row.name} ({row.entity_type.value if hasattr(row.entity_type, 'value') else row.entity_type})"
                    for row in rows
                ),
            )
        row = rows[0]
        return Resolution(
            entity_id=row.id, entity_name=row.name, reason=reason,
        )
    return Resolution(reason="not_found")


__all__ = ["Resolution", "resolve"]
