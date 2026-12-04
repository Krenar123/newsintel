"""A value the code builds has to fit the column it is written to.

`EntityMention.context_snippet` is `String(500)` and
`EntityRegistry.context_for_span` defaults to `limit=500`, so the two
numbers were meant to agree. They did not: the function returned
`context[:limit] + "..."`, which is `limit + 3` for anything long
enough to be cut. Every trimmed snippet was three characters too wide
for the column it existed to fit.

**Nothing caught it, and nothing could have.** SQLite ignores
`VARCHAR` lengths entirely -- it stores 503 characters in a
`VARCHAR(500)` without complaint -- and every test in this suite ran
on SQLite. The whole suite was green while the production path was
broken.

On PostgreSQL the insert raises `StringDataRightTruncation`, which
poisons the SQLAlchemy session, which rolls back the entire batch.
One over-long Macedonian sentence therefore cost 200 articles per
cycle. Measured on the live deployment on 4 December 2026, forty
minutes after launch: 1002 articles ingested, **14 processed**.

The pure tests below always run. The PostgreSQL ones need a server --
`NEWSINTEL_TEST_POSTGRES`, as in `test_dialect_parity.py` -- and are
the only ones that would have failed before the fix. `test_postgres_
really_does_enforce_the_width` is the control: if *that* passes
without raising, the rest of this file proves nothing.
"""

import datetime
import os

import pytest
from sqlalchemy import String
from sqlalchemy.exc import DataError

from src.clock import utc_now
from src.models.database import (
    Article,
    Entity,
    EntityMention,
    EntityStatus,
    EntityType,
    Source,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.processing.entity_registry import ELLIPSIS, EntityRegistry, _fit
from src.search.normalization import search_blob

POSTGRES_URL = os.environ.get("NEWSINTEL_TEST_POSTGRES", "")

SNIPPET_WIDTH = EntityMention.__table__.c.context_snippet.type.length


def _default_limit() -> int:
    import inspect
    return inspect.signature(
        EntityRegistry.context_for_span
    ).parameters["limit"].default


def _long_macedonian(words: int = 120) -> str:
    return "Постои еден проблем за кој не се говори јавно, " + (
        "долгот на ЕСМ Дистрибуција на топлина ДООЕЛ Скопје " * words
    ) + " и ЕСМ остана без одговор."


class TestTheCapIncludesTheEllipsis:
    @pytest.mark.parametrize("length", [0, 1, 50, 499, 500, 501, 503, 5000])
    def test_fit_never_exceeds_the_limit(self, length):
        assert len(_fit("x" * length, 500)) <= 500

    @pytest.mark.parametrize("limit", [0, 1, 2, 3, 4, 10, 500])
    def test_fit_respects_small_and_silly_limits(self, limit):
        assert len(_fit("x" * 1000, limit)) <= limit

    def test_the_exact_regression(self):
        """`text[:500] + "..."` returned 503. This is that case."""
        assert len(_fit("x" * 600, 500)) == 500

    def test_something_short_is_left_alone(self):
        assert _fit("Скопје", 500) == "Скопје"
        assert ELLIPSIS not in _fit("Скопје", 500)

    def test_a_cut_string_still_says_it_was_cut(self):
        """Fitting must not become silent truncation: a reader has to
        be able to tell the sentence does not end there."""
        assert _fit("x" * 600, 500).endswith(ELLIPSIS)


class TestTheFunctionAgreesWithTheColumn:
    def test_the_default_limit_fits_the_column(self):
        """The two numbers are 500 in two different files. This is
        what ties them together, in both directions: narrowing the
        column or widening the default is caught here rather than in
        production."""
        assert _default_limit() <= SNIPPET_WIDTH, (
            f"context_for_span defaults to {_default_limit()} but "
            f"EntityMention.context_snippet is String({SNIPPET_WIDTH})"
        )

    def test_a_real_long_sentence_fits(self):
        text = _long_macedonian()
        start = text.find("ЕСМ")
        snippet = EntityRegistry.context_for_span(text, start, start + 3)
        assert len(snippet) <= SNIPPET_WIDTH

    def test_the_sentence_used_here_is_actually_long_enough_to_cut(self):
        """Anchors the test above. A sentence shorter than the column
        would pass whatever the function did."""
        assert len(_long_macedonian()) > SNIPPET_WIDTH * 2


@pytest.mark.skipif(not POSTGRES_URL,
                    reason="Set NEWSINTEL_TEST_POSTGRES to run these.")
class TestPostgresAcceptsWhatTheExtractorBuilds:
    """The only tests here that fail against the old code."""

    @staticmethod
    def _clear(session):
        """EntityMention is unique on (entity_id, article_id), so
        each test starts from none. Without this the second insert
        fails with IntegrityError and looks like a width problem."""
        session.rollback()
        session.query(EntityMention).delete()
        session.commit()

    @pytest.fixture(scope="class")
    def session(self):
        from sqlalchemy import text as sql
        engine = get_engine(POSTGRES_URL)
        with engine.begin() as connection:
            connection.execute(sql("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        engine.dispose()
        engine = get_engine(POSTGRES_URL)
        create_all_tables(engine)
        session = get_session_factory(engine)()
        source = Source(
            name="Width", url="https://width.test", country_code="mk",
            language="mk", source_type="news", reliability_score=0.8,
        )
        session.add(source)
        session.flush()
        when = utc_now() - datetime.timedelta(hours=1)
        article = Article(
            source_id=source.id, url="https://width.test/1",
            title="width", content=_long_macedonian(),
            search_text=search_blob("width", ""),
            published_at=when, fetched_at=when, ingested_at=when,
            content_hash="width-1", language="mk", ingestion_method="rss",
        )
        entity = Entity(
            name="ЕСМ", canonical_name="есм",
            entity_type=EntityType.ORGANIZATION, status=EntityStatus.APPROVED,
            search_text=search_blob("ЕСМ", ""),
        )
        session.add_all([article, entity])
        session.commit()
        # Returned, not stashed on self: pytest builds a fresh
        # instance per test, so a class-scoped fixture writing to
        # self is gone by the time the test runs.
        yield session, article.id, entity.id
        session.close()

    def test_postgres_really_does_enforce_the_width(self, session):
        session, article_id, entity_id = session
        self._clear(session)
        """The control. SQLite would accept this happily, and on a
        database that does not enforce the limit every other test in
        this class passes while proving nothing."""
        session.add(EntityMention(
            entity_id=entity_id, article_id=article_id,
            mention_count=1, context_snippet="x" * (SNIPPET_WIDTH + 1),
        ))
        with pytest.raises(DataError):
            session.commit()
        session.rollback()

    def test_exactly_the_column_width_is_accepted(self, session):
        session, article_id, entity_id = session
        self._clear(session)
        session.add(EntityMention(
            entity_id=entity_id, article_id=article_id,
            mention_count=1, context_snippet="x" * SNIPPET_WIDTH,
        ))
        session.commit()
        session.rollback()

    def test_what_the_extractor_builds_can_be_stored(self, session):
        session, article_id, entity_id = session
        self._clear(session)
        """The production failure, end to end: build the snippet the
        way the pipeline builds it, and write it where the pipeline
        writes it."""
        text = _long_macedonian()
        start = text.find("ЕСМ")
        snippet = EntityRegistry.context_for_span(text, start, start + 3)
        session.add(EntityMention(
            entity_id=entity_id, article_id=article_id,
            mention_count=1, context_snippet=snippet,
        ))
        session.commit()
        stored = session.query(EntityMention).order_by(
            EntityMention.id.desc()
        ).first()
        assert stored.context_snippet == snippet
        session.rollback()


@pytest.mark.skipif(not POSTGRES_URL,
                    reason="Set NEWSINTEL_TEST_POSTGRES to run these.")
class TestOneBadArticleCostsOneArticle:
    """The batch-level half of the same incident.

    `process_unprocessed` always caught per-article exceptions, but
    committed *after* the try/except. A failed flush leaves the
    session needing a rollback, so that commit raised
    `PendingRollbackError` from outside the guard and aborted the
    whole batch -- turning one unstorable sentence into 200
    unprocessed articles, every cycle, indefinitely.

    This drives the real loop against real PostgreSQL with one
    article rigged to fail, and requires the others to come out
    processed.
    """

    @pytest.fixture
    def pipeline_session(self):
        from sqlalchemy import text as sql
        engine = get_engine(POSTGRES_URL)
        with engine.begin() as connection:
            connection.execute(sql("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
        engine.dispose()
        engine = get_engine(POSTGRES_URL)
        create_all_tables(engine)
        session = get_session_factory(engine)()
        source = Source(
            name="Batch", url="https://batch.test", country_code="mk",
            language="mk", source_type="news", reliability_score=0.8,
        )
        session.add(source)
        session.flush()
        when = utc_now() - datetime.timedelta(hours=1)
        for index in range(5):
            session.add(Article(
                source_id=source.id, url=f"https://batch.test/{index}",
                title=f"article {index}", content="Владата објави тендер.",
                search_text=search_blob(f"article {index}", ""),
                published_at=when, fetched_at=when, ingested_at=when,
                content_hash=f"batch-{index}", language="mk",
                ingestion_method="rss", is_processed=False,
            ))
        session.commit()
        yield session
        session.close()

    def test_a_poisoned_flush_does_not_abort_the_rest(self, pipeline_session):
        session = pipeline_session
        from src.processing.pipeline import ProcessingPipeline

        pipeline = ProcessingPipeline(session)
        failed_on = {"id": None}
        real = pipeline._process_single

        def rigged(article, translate_to=None):
            # Article 3 writes an over-wide value, exactly as the
            # extractor did: this poisons the session rather than
            # raising cleanly, which is what broke the batch.
            if article.title == "article 3":
                failed_on["id"] = article.id
                session.execute(
                    EntityMention.__table__.insert().values(
                        entity_id=None, article_id=article.id,
                        mention_count=1,
                        context_snippet="x" * (SNIPPET_WIDTH + 50),
                    )
                )
                session.flush()
            return real(article, translate_to)

        pipeline._process_single = rigged
        stats = pipeline.process_unprocessed(batch_size=10)

        assert failed_on["id"] is not None, "the rigged article never ran"
        assert stats["errors"] == 1, stats
        assert stats["processed"] == 4, (
            f"one bad article took {5 - stats['processed'] - 0} others "
            f"with it: {stats}"
        )

        session.expire_all()
        done = session.query(Article).filter(Article.is_processed).count()
        assert done == 4
        broken = session.query(Article).filter(
            Article.id == failed_on["id"]
        ).one()
        assert not broken.is_processed
        assert broken.processing_error, "the failure was not recorded"


class TestEveryStringColumnTheExtractorWritesIsCheckedSomewhere:
    """`context_snippet` is not the only `String(n)` fed from article
    text, and the next one will fail the same way. This lists them so
    that adding a narrow column to this path is a deliberate act."""

    def test_the_known_narrow_columns_have_not_moved(self):
        widths = {
            column.name: column.type.length
            for column in EntityMention.__table__.columns
            if isinstance(column.type, String) and column.type.length
        }
        assert widths == {"context_snippet": 500}, (
            f"EntityMention's bounded text columns changed: {widths}. "
            "Anything written here from article text needs a cap that "
            "includes its ellipsis, and a PostgreSQL test above."
        )
