# -*- coding: utf-8 -*-
"""What one live ingestion cycle leaves behind, and what it says it left.

Run against the 43 Macedonian sources on 1 December 2026. The fetching
worked -- 43 of 44 answered, zero errors, 306 articles in six and a half
minutes. Two things did not.

`scripts/ingest.py --country mk --process`, the line in the script's own
docstring and in its cron example, called `process_unprocessed` **once**.
It ingested 306 articles, processed 100, printed "Processed: 100,
Errors: 0" and then "Done." That is how the corpus the three eval sets
were scored against came to be 100 processed of 1,578 with every
operator signal green. The batch is ordered newest-first, so a standing
backlog is the *oldest* articles and they are never reached at all.

And the rule that decides how a source behaved existed in three copies
-- `scripts/ingest.py`, `scripts/scheduler.py`, `src/api/main.py` --
which had already drifted. Two of them called a dead source `failing`
and the third `no_links`; only two took `known_urls`, so the API copy
could not tell "every link is already stored" from "the scraper is
broken". Both of those, and a scraper that discovered five links and
extracted none, came out as `rss_only` -- a label an operator reads as
a choice somebody made.
"""

import datetime as dt
import re
from pathlib import Path

import pytest

from src.ingestion.source_status import SETTLED_STATUSES, source_status
from src.models.database import (
    Article,
    Source,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.processing.pipeline import ProcessingPipeline
from src.search.normalization import search_blob

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def session(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/cycle.db")
    create_all_tables(engine)
    return get_session_factory(engine)()


def _store(session, count, *, country="mk"):
    source = Source(
        name="Portal", url="https://cycle.example",
        country_code=country, language="mk",
    )
    session.add(source)
    session.flush()
    for index in range(count):
        title = f"Вест {index}"
        session.add(Article(
            source_id=source.id, title=title,
            url=f"https://cycle.example/{index}",
            content=f"{title} текст од статијата.",
            search_text=search_blob(title, title),
            language="mk", content_hash=f"cycle-{index}", word_count=5,
            is_processed=False,
            published_at=dt.datetime(2026, 12, 1, 9, 0) + dt.timedelta(minutes=index),
        ))
    session.commit()
    return source


class _CountingPipeline(ProcessingPipeline):
    """A pipeline that records nothing but how it was driven."""

    def __init__(self, session, *, fail_every=0):
        self.session = session
        self.batches = []
        self._fail_every = fail_every

    def process_unprocessed(self, batch_size=100, translate_to=None):
        rows = (
            self.session.query(Article)
            .filter(Article.is_processed == False)  # noqa: E712
            .order_by(Article.ingested_at.desc())
            .limit(batch_size)
            .all()
        )
        processed = errors = 0
        for position, article in enumerate(rows):
            article.is_processed = True
            if self._fail_every and position % self._fail_every == 0:
                article.processing_error = "boom"
                errors += 1
            else:
                processed += 1
        self.session.commit()
        self.batches.append({"processed": processed, "errors": errors})
        return {"processed": processed, "errors": errors}


class TestTheBacklogIsDrained:
    def test_more_than_one_batch_is_processed(self, session):
        _store(session, 306)
        pipeline = _CountingPipeline(session)
        result = pipeline.drain_unprocessed(batch_size=100, max_batches=20)
        assert len(pipeline.batches) > 1, (
            "one batch is not the backlog: 306 stored, "
            f"{pipeline.batches} processed"
        )
        assert result["processed"] == 306
        assert result["remaining"] == 0

    def test_what_is_left_is_counted_and_reported(self, session):
        _store(session, 306)
        pipeline = _CountingPipeline(session)
        result = pipeline.drain_unprocessed(batch_size=100, max_batches=2)
        assert result["processed"] == 200
        assert result["remaining"] == 106, (
            "a drain that stops short must say how much it left, or the "
            "caller prints a success over an unread corpus"
        )

    def test_a_batch_carrying_an_error_does_not_end_the_drain(self, session):
        # The scheduler's own copy stopped on `processed < batch_size`,
        # which a full batch holding one failure satisfies.
        _store(session, 300)
        pipeline = _CountingPipeline(session, fail_every=100)
        result = pipeline.drain_unprocessed(batch_size=100, max_batches=20)
        assert result["errors"] == 3
        assert result["remaining"] == 0, (
            "a single failed article ended the drain and left the rest "
            f"unread: {pipeline.batches}"
        )

    def test_pending_counts_what_the_drain_would_read(self, session):
        _store(session, 12)
        pipeline = _CountingPipeline(session)
        assert pipeline.pending_unprocessed() == 12
        pipeline.drain_unprocessed(batch_size=5, max_batches=1)
        assert pipeline.pending_unprocessed() == 7


class TestTheScriptDoesNotSayDoneOverABacklog:
    def _ingest_source(self):
        return (ROOT / "scripts" / "ingest.py").read_text(encoding="utf-8")

    def test_the_script_drains_rather_than_running_one_batch(self):
        source = self._ingest_source()
        processing = source[source.index("Step 2: Process"):source.index("Step 3")]
        assert "drain_unprocessed(" in processing
        assert "pipeline.process_unprocessed(" not in processing, (
            "ingest.py read one batch and reported its count as the result"
        )

    def test_the_script_reports_what_is_still_waiting(self):
        source = self._ingest_source()
        assert "STILL WAITING" in source
        assert 'print("\\nDone.")' in source
        # The unconditional "Done." is the thing that made a six per
        # cent corpus look finished.
        tail = source[source.index("engine.dispose()"):]
        assert "if pending:" in tail, (
            "'Done.' is printed without first asking whether anything "
            "is still unprocessed"
        )

    def test_an_ingest_only_run_is_not_judged_on_the_backlog(self):
        source = self._ingest_source()
        assert "if (args.process or args.process_only) else 0" in source, (
            "a run that was never asked to process must not report a "
            "backlog it was not told to clear"
        )


class TestOneRuleForSourceHealth:
    def test_a_scraper_that_extracts_nothing_is_not_called_rss_only(self):
        # Kurir and Telma, 1 December 2026: five links found, none
        # extracted, five RSS teasers stored instead.
        assert source_status(5, 0, {"total": 5, "new": 5}) == "scraper_failing"

    def test_a_feed_only_source_is_still_rss_only(self):
        assert source_status(0, 0, {"total": 5, "new": 5}) == "rss_only"

    def test_every_link_already_stored_is_caught_up(self):
        assert source_status(5, 0, {"total": 5, "new": 0}, known_urls=5) == "caught_up"

    def test_a_source_that_answered_nothing_is_failing(self):
        assert source_status(0, 0, {"total": 0}) == "failing"

    def test_a_working_source_is_healthy(self):
        assert source_status(5, 5, {"total": 10, "new": 10}) == "healthy"

    @pytest.mark.parametrize("module", [
        "scripts/ingest.py", "scripts/scheduler.py", "src/api/main.py",
    ])
    def test_no_module_keeps_its_own_copy_of_the_rule(self, module):
        source = (ROOT / module).read_text(encoding="utf-8")
        body = source[source.index("def _ingestion_source_status(")
                      if "def _ingestion_source_status(" in source
                      else source.index("def _source_status("):]
        body = body[:body.index("\n\n\n")] if "\n\n\n" in body else body
        assert '"rss_only"' not in body, (
            f"{module} decides source health itself; three copies of this "
            "rule had already drifted apart"
        )

    def test_a_status_nobody_thought_of_still_asks_for_an_operator(self):
        # The attention count used to be an allowlist of bad statuses,
        # so a new one counted as neither healthy nor needing help.
        main = (ROOT / "src" / "api" / "main.py").read_text(encoding="utf-8")
        attention = main[main.index("attention_runs = sum("):]
        attention = attention[:attention.index(")\n")]
        assert "not in SETTLED_SOURCE_STATUSES" in attention
        assert "scraper_failing" not in SETTLED_STATUSES
