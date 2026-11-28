# -*- coding: utf-8 -*-
"""What an operator is told about articles the pipeline has not reached.

Every signal this product had was about ingestion: did the scheduler
run, did the sources answer, how much of what came back was new. An
article is stored with `is_processed = False` and has no entity
mentions until the pipeline reaches it, so until then it is invisible to
attack detection, to the chat's entity signal and to the dashboard's
connected entities -- and nothing said how many of those there were.

On the corpus the three eval sets were measured against, 1,478 of 1,578
stored articles had never been processed. The ingestion screen was
green the whole time.
"""

import datetime as dt

import pytest

from src.api.main import _processing_backlog
from src.models.database import (
    Article,
    Source,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.search.normalization import search_blob


@pytest.fixture
def session(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/backlog.db")
    create_all_tables(engine)
    return get_session_factory(engine)()


def _corpus(session, processed, pending, *, country="mk", oldest_days=3):
    source = Source(
        name=f"Portal {country}", url=f"https://backlog-{country}.example",
        country_code=country, language="mk",
    )
    session.add(source)
    session.flush()
    now = dt.datetime(2026, 11, 26, 12, 0)
    for index in range(processed + pending):
        is_processed = index < processed
        title = f"Вест број {index}"
        session.add(Article(
            source_id=source.id, title=title,
            url=f"https://backlog-{country}.example/{index}",
            content=f"{title} текст.", search_text=search_blob(title, title),
            language="mk", content_hash=f"backlog-{country}-{index}", word_count=5,
            is_processed=is_processed,
            published_at=now - dt.timedelta(days=oldest_days if not is_processed else 0),
        ))
    session.commit()
    return source


class TestWhatTheOperatorIsTold:
    def test_an_unprocessed_corpus_is_counted(self, session):
        _corpus(session, processed=100, pending=1478)
        backlog = _processing_backlog(session, "mk")
        assert backlog["stored"] == 1578
        assert backlog["pending"] == 1478
        assert backlog["processed"] == 100
        assert backlog["processed_share"] == pytest.approx(0.063, abs=0.001)

    def test_a_caught_up_corpus_reports_nothing_pending(self, session):
        _corpus(session, processed=40, pending=0)
        backlog = _processing_backlog(session, "mk")
        assert backlog["pending"] == 0
        assert backlog["processed_share"] == 1.0
        assert backlog["oldest_pending_at"] is None

    def test_the_oldest_waiting_article_is_named(self, session):
        """How long the backlog has been there, not only how big.

        A hundred articles waiting since this morning is a pipeline
        catching up; a hundred waiting since last month is a pipeline
        that stopped.
        """
        _corpus(session, processed=5, pending=5, oldest_days=9)
        backlog = _processing_backlog(session, "mk")
        assert backlog["oldest_pending_at"] is not None
        assert backlog["oldest_pending_age_hours"] is not None
        assert backlog["oldest_pending_age_hours"] > 0

    def test_another_country_is_not_counted(self, session):
        _corpus(session, processed=2, pending=3)
        _corpus(session, processed=0, pending=9, country="rs")
        assert _processing_backlog(session, "mk")["pending"] == 3
        assert _processing_backlog(session, "rs")["pending"] == 9

    def test_an_empty_corpus_does_not_divide_by_zero(self, session):
        assert _processing_backlog(session, "mk") == {
            "stored": 0, "processed": 0, "pending": 0, "processed_share": 0.0,
            "oldest_pending_at": None, "oldest_pending_age_hours": None,
            "processing_errors": 0,
        }


class TestTheOperatorScreen:
    """The number has to reach the screen, not only exist."""

    def test_live_ops_carries_the_backlog_and_stops_saying_healthy(self, session):
        import src.api.main as api
        _corpus(session, processed=100, pending=1478)

        class _Stub:
            @staticmethod
            def scheduler(**_kwargs):
                return {"status": "ok", "process": {"running": True},
                        "heartbeat": {"healthy": True, "age_minutes": 1},
                        "stale_minutes": 0, "stale_warning": False,
                        "next_expected_run_at": None}

            @staticmethod
            def health(**_kwargs):
                return {"run": {"status": "completed"}, "summary": {}, "sources": []}

        original = (api.get_scheduler_status, api.list_ingestion_source_health)
        api.get_scheduler_status = lambda **kwargs: _Stub.scheduler(**kwargs)
        api.list_ingestion_source_health = lambda **kwargs: _Stub.health(**kwargs)
        try:
            payload = api.get_live_operations_status(
                country_code="mk", db=session, _=None,
            )
        finally:
            api.get_scheduler_status, api.list_ingestion_source_health = original

        assert payload["processing"]["pending"] == 1478
        # Ingestion is perfect in this fixture and the screen must not
        # read healthy: the intelligence on top of it sees 6% of what
        # was stored.
        assert payload["overall"] == "action_required"
        assert any(
            "never been processed" in line for line in payload["recommendations"]
        ), payload["recommendations"]

    def test_a_caught_up_corpus_leaves_the_screen_alone(self, session):
        import src.api.main as api
        _corpus(session, processed=40, pending=0)
        original = (api.get_scheduler_status, api.list_ingestion_source_health)
        api.get_scheduler_status = lambda **kwargs: {
            "status": "ok", "process": {"running": True},
            "heartbeat": {"healthy": True, "age_minutes": 1},
            "stale_minutes": 0, "stale_warning": False,
            "next_expected_run_at": None,
        }
        api.list_ingestion_source_health = lambda **kwargs: {
            "run": {"status": "completed"}, "summary": {}, "sources": [],
        }
        try:
            payload = api.get_live_operations_status(
                country_code="mk", db=session, _=None,
            )
        finally:
            api.get_scheduler_status, api.list_ingestion_source_health = original
        assert payload["processing"]["pending"] == 0
        assert payload["overall"] == "healthy"
