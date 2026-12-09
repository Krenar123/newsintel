"""An article must survive being processed twice.

`_process_single` adds a Summary and ArticleCategory rows rather than
replacing them, so until `_clear_derived_rows` existed an article could
only ever be processed once. That was invisible while nothing ever
reprocessed anything -- and then the whole corpus was marked unprocessed
after an extractor change, and 31 of the first 50 articles failed on
`uq_article_category`, reporting a category clash for a change that was
about entity extraction and had nothing to do with categories.

The expensive part of that run was wasted: every failed article had
already paid for its model call before the insert blew up.
"""

from __future__ import annotations

import datetime

import pytest
from sqlalchemy import func

from src.clock import utc_now
from src.models.database import (
    Article,
    ArticleCategory,
    EntityMention,
    Source,
    Summary,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.processing.pipeline import ProcessingPipeline


@pytest.fixture
def session(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/idempotent.db")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    source = Source(
        name="Repeat", url="https://repeat.test", country_code="mk",
        language="mk", source_type="news", reliability_score=0.8,
    )
    session.add(source)
    session.flush()
    when = utc_now() - datetime.timedelta(hours=1)
    article = Article(
        source_id=source.id,
        url="https://repeat.test/1",
        title="Фудбалскиот натпревар во Скопје заврши без голови",
        content=(
            "Фудбалскиот натпревар меѓу двата тима во Скопје заврши без "
            "голови. Тренерот изјави дека екипата играше добро и дека "
            "следниот натпревар ќе биде потежок. Навивачите ја поддржаа "
            "екипата до крајот на натпреварот на стадионот."
        ),
        published_at=when, fetched_at=when, ingested_at=when,
        content_hash="repeat-1", language="mk", ingestion_method="rss",
    )
    session.add(article)
    session.commit()
    yield session, article.id
    session.close()


def _counts(session, article_id):
    def n(model):
        return session.query(func.count()).select_from(model).filter(
            model.article_id == article_id
        ).scalar()
    return {
        "summaries": n(Summary),
        "categories": n(ArticleCategory),
        "mentions": n(EntityMention),
    }


class TestProcessingTwiceIsSafe:
    def test_the_second_pass_does_not_error(self, session):
        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        article = session.get(Article, article_id)

        pipeline._process_single(article)
        session.commit()

        article.is_processed = False
        session.commit()

        # The exact failure: uq_article_category on a category that the
        # first pass already wrote.
        pipeline._process_single(article)
        session.commit()

        assert session.get(Article, article_id).processing_error is None

    def test_it_leaves_one_set_of_rows_not_two(self, session):
        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        article = session.get(Article, article_id)

        pipeline._process_single(article)
        session.commit()
        first = _counts(session, article_id)

        pipeline._process_single(article)
        session.commit()
        second = _counts(session, article_id)

        assert second == first, (
            f"reprocessing changed the row counts: {first} -> {second}; "
            "derived rows are accumulating rather than being replaced"
        )

    def test_the_first_pass_wrote_something_to_duplicate(self, session):
        """Control: with no rows written, the tests above are vacuous."""
        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        pipeline._process_single(session.get(Article, article_id))
        session.commit()
        counts = _counts(session, article_id)
        assert counts["summaries"] > 0, counts
        assert counts["categories"] > 0, counts


class TestASuccessfulRetryStopsReportingTheFailure:
    """An article that works on the second pass is not a failed article.

    All 31 articles that died on `uq_article_category` succeeded on
    retry and kept their error text, so every count of "articles with
    errors" said 31 while the true number was 0. Monitoring that lies
    in the safe-looking direction is worse than no monitoring.
    """

    def test_processing_clears_a_previous_error(self, session):
        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        article = session.get(Article, article_id)

        article.processing_error = "UniqueViolation: uq_article_category"
        article.is_processed = False
        session.commit()

        stats = pipeline.process_unprocessed()

        refreshed = session.get(Article, article_id)
        assert refreshed.is_processed is True
        assert refreshed.processing_error is None, (
            "the article processed successfully but still reports "
            f"{refreshed.processing_error!r}"
        )
        assert stats["errors"] == 0

    def test_a_real_failure_still_records_itself(self, session):
        """The control: clearing must not swallow genuine failures."""
        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        article = session.get(Article, article_id)
        article.is_processed = False
        session.commit()

        def boom(*_args, **_kwargs):
            raise RuntimeError("categoriser exploded")

        pipeline._process_single = boom
        pipeline.process_unprocessed()

        refreshed = session.get(Article, article_id)
        assert refreshed.processing_error is not None
        assert "categoriser exploded" in refreshed.processing_error


class TestTheMentionCounterDoesNotDrift:
    """`total_mentions` is incremented by every run and decremented by
    nothing, so reprocessing inflated it by one article's worth each
    pass. The number only ever grows, so nothing looks wrong -- an
    entity simply appears more talked about than it is.
    """

    def test_processing_twice_leaves_the_counter_where_it_was(self, session):
        from sqlalchemy import func
        from src.models.database import Entity

        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        article = session.get(Article, article_id)

        pipeline._process_single(article)
        session.commit()
        first = session.query(func.sum(Entity.total_mentions)).scalar() or 0
        assert first > 0, "control: the first pass must record some mentions"

        pipeline._process_single(article)
        session.commit()
        second = session.query(func.sum(Entity.total_mentions)).scalar() or 0

        assert second == first, (
            f"total_mentions drifted {first} -> {second} on a reprocess"
        )

    def test_the_counter_agrees_with_the_rows_after_a_reprocess(self, session):
        from sqlalchemy import func
        from src.models.database import Entity

        session, article_id = session
        pipeline = ProcessingPipeline(session, languages=["mk"])
        article = session.get(Article, article_id)
        pipeline._process_single(article)
        session.commit()
        pipeline._process_single(article)
        session.commit()

        stored = session.query(func.sum(Entity.total_mentions)).scalar() or 0
        actual = session.query(func.sum(EntityMention.mention_count)).scalar() or 0
        assert stored == actual, f"stored {stored} but the rows say {actual}"
