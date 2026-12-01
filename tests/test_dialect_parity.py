"""The two databases have to find the same articles.

Development runs on SQLite and production runs on PostgreSQL, and the
search predicate takes a different branch on each. Nobody had ever run
the PostgreSQL branch: the whole suite has only ever used SQLite, so
the production path had no test, no walkthrough and no evidence behind
it at all.

It did not work. The ``simple`` text-search configuration does no
stemming, so "тендерот" is a single lexeme and a watchlist on "тендер"
matched it on SQLite -- a substring -- and matched nothing whatsoever
on PostgreSQL. Macedonian inflects heavily; that is most of a client's
coverage, vanishing on the day the product is deployed.

Running PostgreSQL needs a server, so the live comparison skips
without one. ``NEWSINTEL_TEST_POSTGRES`` points at it, e.g.
``postgresql+psycopg2://user@127.0.0.1:5432/newsintel_test``. The
query-shape tests below need no server and always run.

Run for the first time on 1 December 2026, against PostgreSQL 16 that
turned out to be installed on the machine all along. The article half
passed -- the fix above, reasoned out without a server, was right.
Covering one branch was not the same as covering the dialect: there
are three places the code asks which database it is on, and only this
one had a test. ``entity_text_match`` had the same shape of defect
and nobody had looked, because on SQLite it does not show.
"""

import datetime
import os

import pytest
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.search.normalization import search_blob
from src.search.predicates import (
    _prefix_tsquery, article_text_match, entity_text_match,
)
from src.models.database import (
    Article,
    Entity,
    EntityStatus,
    EntityType,
    Source,
    create_all_tables,
    get_engine,
    get_session_factory,
)

POSTGRES_URL = os.environ.get("NEWSINTEL_TEST_POSTGRES", "")

# Real shapes a Macedonian watchlist runs into: the bare noun against
# its definite, plural and adjectival forms, and the transliteration.
ARTICLES = [
    ("definite", "Владата го објави тендерот за автопатот."),
    ("plural", "Тендерите беа поништени по жалбата."),
    ("adjective", "Тендерската постапка траеше шест месеци."),
    ("transliterated", "Vladata go objavi tenderot za avtopatot."),
    ("multiword", "Јавната набавка за софтвер е објавена."),
    ("person", "Христијан Мицкоски зборуваше во Собранието."),
    ("unrelated", "Времето утре ќе биде сончево."),
]
TERMS = [
    "тендер", "tender", "Мицкоски", "Mickoski",
    "јавна набавка", "собрание", "нема",
]


class TestThePrefixQueryIsWellFormed:
    """to_tsquery raises on malformed input rather than returning
    nothing, so the term is rebuilt from its words rather than escaped."""

    @pytest.mark.parametrize("value,expected", [
        ("тендер", "тендер:*"),
        ("јавна набавка", "јавна:* & набавка:*"),
        ("Hristijan Mickoski", "Hristijan:* & Mickoski:*"),
    ])
    def test_each_word_becomes_a_prefix(self, value, expected):
        assert _prefix_tsquery(value) == expected

    @pytest.mark.parametrize("value", ["", "   ", "&|!():*", "_"])
    def test_nothing_usable_yields_no_query(self, value):
        assert _prefix_tsquery(value) is None

    def test_operators_in_a_term_cannot_reach_the_parser(self):
        """A watchlist value is user input and goes into to_tsquery."""
        query = _prefix_tsquery("корупција & 'drop' | (x)")

        assert query == "корупција:* & drop:* & x:*"
        for char in "&|!()'":
            assert char not in query.replace(" & ", "")


def _seed(url: str) -> Session:
    engine = get_engine(url)
    create_all_tables(engine)
    session = get_session_factory(engine)()
    source = Source(
        name="Parity", url="https://parity.test", country_code="mk",
        language="mk", source_type="news", reliability_score=0.8,
    )
    session.add(source)
    session.flush()
    when = utc_now() - datetime.timedelta(hours=2)
    for index, (label, text) in enumerate(ARTICLES):
        session.add(Article(
            source_id=source.id, url=f"https://parity.test/{index}",
            title=label, content=text,
            search_text=search_blob(label, text),
            published_at=when, fetched_at=when, ingested_at=when,
            content_hash=f"parity-{index}", language="mk",
            ingestion_method="rss",
        ))
    session.add(Entity(
        name="Христијан Мицкоски", canonical_name="христијан мицкоски",
        entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
        search_text=search_blob("Христијан Мицкоски", ""),
    ))
    session.commit()
    return session


def _matches(session: Session, term: str) -> list[str]:
    condition = article_text_match(session, [term])
    if condition is None:
        return []
    return sorted(
        row.title for row in session.query(Article).filter(condition).all()
    )


@pytest.fixture(scope="module")
def sqlite_session(tmp_path_factory):
    path = tmp_path_factory.mktemp("parity") / "parity.db"
    return _seed(f"sqlite:///{path}")


@pytest.fixture(scope="module")
def postgres_session():
    if not POSTGRES_URL:
        pytest.skip("Set NEWSINTEL_TEST_POSTGRES to run the live comparison.")
    engine = get_engine(POSTGRES_URL)
    with engine.begin() as connection:
        from sqlalchemy import text

        connection.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    engine.dispose()
    return _seed(POSTGRES_URL)


class TestWhatSQLiteFindsPostgresFindsToo:
    @pytest.mark.parametrize("term", TERMS)
    def test_the_two_dialects_agree(self, term, sqlite_session, postgres_session):
        assert _matches(sqlite_session, term) == _matches(postgres_session, term)

    def test_an_inflected_word_is_found_at_all(self, postgres_session):
        """The failure this file exists for: whole-lexeme matching on
        a configuration that does not stem found nothing."""
        found = _matches(postgres_session, "тендер")

        assert "definite" in found, found
        assert "plural" in found, found
        assert "adjective" in found, found

    def test_a_term_that_is_in_nothing_still_matches_nothing(
        self, sqlite_session, postgres_session
    ):
        """Prefix matching is looser than exact; it must not become
        a match-everything."""
        assert _matches(sqlite_session, "нема") == []
        assert _matches(postgres_session, "нема") == []


class TestSQLiteStoppedRequiringAnAdjacentString:
    def test_a_two_word_topic_matches_an_inflected_phrase(self, sqlite_session):
        """A topic of "јавна набавка" never matched an article about
        "Јавната набавка": the literal substring is not there, and the
        inflected form is the one that gets written."""
        assert "multiword" in _matches(sqlite_session, "јавна набавка")

    def test_both_words_are_still_required(self, sqlite_session):
        """Requiring each word rather than the string must not become
        requiring any word."""
        found = _matches(sqlite_session, "јавна времето")

        assert found == [], found


# ---------------------------------------------------------------------------
# The other two branches
# ---------------------------------------------------------------------------

#: Entities chosen so that each column has to be read on its own.
#:
#: The first is written properly. The second's derived blob was never
#: filled -- what a row written before `canonicalize()` changed looks
#: like until `backfill_search_text.py` is run. The third is a
#: registry row whose canonical form is a short name rather than a
#: transliteration of the display name, which the registry really
#: does hold: "Собрание" is in `canonical_name` and "Северна"
#: is in `name`, and neither is reachable from the other.
#:
#: A first attempt used a Cyrillic display name against a Latin
#: canonical one and proved nothing: `search_variants` transliterates,
#: so "Димитров" also searches for "dimitrov" and the canonical
#: column answered for the name column. The mutation survived. Pick
#: words the expander cannot carry across.
ENTITIES = [
    ("Христијан Мицкоски", "христијан мицкоски", True),
    ("Ана Петровска", "ана петровска", False),
    ("Собрание на Република Северна Македонија", "собрание", False),
]


def _seed_entities(session: Session) -> None:
    session.query(Entity).delete()
    for name, canonical, indexed in ENTITIES:
        session.add(Entity(
            name=name, canonical_name=canonical,
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
            search_text=search_blob(name, "") if indexed else "",
        ))
    session.commit()


def _entities_found(session: Session, term: str) -> list[str]:
    condition = entity_text_match(session, [term])
    if condition is None:
        return []
    return sorted(
        row.name for row in session.query(Entity).filter(condition).all()
    )


class TestAnEntityIsFoundOnBothDatabases:
    """`search_text` is derived, and derived columns go stale.

    `backfill_search_text.py --force` exists because "rows written by
    an older normalizer look indexed and simply stop matching", and
    the deployment runbook has a step for it. The SQLite branch read
    `name` and `canonical_name` beside the blob and so kept working;
    the PostgreSQL branch read only the blob. Measured 1 December
    2026: "Петровска" returned the row on SQLite and nothing on
    PostgreSQL -- an entity findable all through development and
    invisible the day it is deployed.

    **Why this asserts a subset and not equality.** Chasing the above
    turned up a second difference, pointing the other way: SQLite's
    `lower()` is ASCII-only -- it has no ICU -- so `ILIKE` on a raw
    Cyrillic column is effectively case-sensitive there and is not on
    PostgreSQL. Measured on the same two servers, `lower()` of
    "Собрание на Република Северна Македонија" comes back unchanged on
    SQLite and lowercased on PostgreSQL, so `name ILIKE '%северна%'`
    finds nothing and one row respectively.

    That cannot be fixed in SQLite from here, and it does not need to
    be: the direction that matters is that **production must never
    find less than development**. A developer seeing a hit that a
    client will not is the bug. The reverse is a dev environment
    being pessimistic about a row whose blob was never built, which
    `backfill_search_text.py` is the answer to.
    """

    #: The row whose canonical form is a short name rather than a
    #: transliteration, so one word is in `name` only and another in
    #: `canonical_name` only.
    ASSEMBLY = "Собрание на Република Северна Македонија"

    @pytest.mark.parametrize("term", [
        "Мицкоски", "Петровска", "ана", "нема",
        "Северна", "собрание",
        "ана петровска", "ана северна",
    ])
    def test_production_never_finds_less_than_development(
        self, term, sqlite_session, postgres_session
    ):
        _seed_entities(sqlite_session)
        _seed_entities(postgres_session)
        on_sqlite = set(_entities_found(sqlite_session, term))
        on_postgres = set(_entities_found(postgres_session, term))
        missing = on_sqlite - on_postgres
        assert not missing, (
            f"{sorted(missing)} is findable in development and not in "
            "production"
        )

    @pytest.mark.parametrize("term", ["Мицкоски", "нема"])
    def test_an_indexed_entity_matches_identically(
        self, term, sqlite_session, postgres_session
    ):
        """Where the blob is current, the two agree exactly. The
        subset above must not become a licence for the two to drift."""
        _seed_entities(sqlite_session)
        _seed_entities(postgres_session)
        assert _entities_found(sqlite_session, term) == _entities_found(
            postgres_session, term
        )

    def test_a_stale_search_blob_does_not_hide_the_entity(self, postgres_session):
        _seed_entities(postgres_session)
        assert _entities_found(postgres_session, "Петровска") == ["Ана Петровска"]

    @pytest.mark.parametrize("term", ["Северна", "собрание"])
    def test_each_name_column_is_read_on_its_own(self, term, postgres_session):
        """"Северна" is in `name` only and "собрание" in
        `canonical_name` only, with no transliteration joining them,
        so dropping either column loses one of these."""
        _seed_entities(postgres_session)
        assert _entities_found(postgres_session, term) == [self.ASSEMBLY]

    def test_a_term_in_no_entity_still_matches_nothing(self, postgres_session):
        _seed_entities(postgres_session)
        assert _entities_found(postgres_session, "нема") == []

    def test_every_word_is_still_required(self, postgres_session):
        """Matching per word rather than per string must not become
        matching any word: "ана северна" is nobody."""
        _seed_entities(postgres_session)
        assert _entities_found(postgres_session, "ана северна") == []


class TestTheCoverageWindowIsTheSameWindow:
    """`client_articles` picks the date predicate by dialect too.

    PostgreSQL gets `coalesce(published, fetched, ingested)` and
    SQLite gets that COALESCE expanded into indexed columns. They are
    meant to select the same rows; nothing checked that they do, and
    a client's question would quietly search a different fortnight on
    production than in development.
    """

    @staticmethod
    def _window(session, since, until=None):
        """Calls the product's own predicate.

        An earlier draft restated the two branches here instead of
        importing them, so mutating the real one changed nothing and
        the test passed. That is the same mistake as asserting a
        restatement of a sentence rather than the sentence.
        """
        from src.search.client_articles import recent_article_window

        condition = recent_article_window(session, since, until)
        return sorted(
            row.title for row in session.query(Article).filter(condition).all()
        )

    def test_an_open_window_selects_the_same_rows(
        self, sqlite_session, postgres_session
    ):
        since = utc_now() - datetime.timedelta(days=1)
        assert self._window(sqlite_session, since) == self._window(
            postgres_session, since
        )

    def test_a_closed_window_selects_the_same_rows(
        self, sqlite_session, postgres_session
    ):
        since = utc_now() - datetime.timedelta(days=1)
        until = utc_now() - datetime.timedelta(hours=1)
        assert self._window(sqlite_session, since, until) == self._window(
            postgres_session, since, until
        )

    def test_a_window_that_ends_before_the_corpus_is_empty(
        self, sqlite_session, postgres_session
    ):
        since = utc_now() - datetime.timedelta(days=9)
        until = utc_now() - datetime.timedelta(days=8)
        assert self._window(sqlite_session, since, until) == []
        assert self._window(postgres_session, since, until) == []
