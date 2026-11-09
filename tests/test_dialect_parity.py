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
"""

import datetime
import os

import pytest
from sqlalchemy.orm import Session

from src.clock import utc_now
from src.search.normalization import search_blob
from src.search.predicates import _prefix_tsquery, article_text_match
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
