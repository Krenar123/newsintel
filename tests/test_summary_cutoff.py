"""Written summaries for new coverage, free ones for the archive.

History is ingested to be searched, and search runs on the stored
text, the entities and the clusters -- none of which cost anything. A
written summary is for coverage somebody might actually read, which
means today's, not 2020's.

Two things were in the way. The pipeline never asked for an AI
summary at all: `prefer_ai` was left at its default on every ingested
article, so turning ENABLE_AI_SUMMARIES on changed nothing and the
setting had been inert since it was added. And once it does ask,
nothing separated a new article from a backfilled one -- the same
`process_unprocessed` loop handles both, so an archive walking
through it would have bought a summary for every article in it.
"""

import datetime
from types import SimpleNamespace

import pytest

from config import settings
from src.processing.pipeline import ProcessingPipeline

BOUNDARY = "2026-11-04"


class _Pipeline(ProcessingPipeline):
    """Only the summary decision; the rest of the pipeline needs a database."""

    def __init__(self, enable_ai: bool = True):
        self.enable_ai = enable_ai


def _article(published=None, fetched=None, ingested=None):
    return SimpleNamespace(
        published_at=published, fetched_at=fetched, ingested_at=ingested,
    )


@pytest.fixture
def cutoff(monkeypatch):
    monkeypatch.setattr(settings, "ai_summaries_from", BOUNDARY)
    return datetime.datetime.fromisoformat(BOUNDARY)


class TestTheArchiveStaysFree:
    def test_a_2020_article_gets_no_written_summary(self, cutoff):
        """The whole point: a backfill walks the same pipeline."""
        article = _article(published=datetime.datetime(2020, 5, 1, 9, 0))

        assert not _Pipeline().wants_ai_summary(article)

    def test_an_article_from_today_does(self, cutoff):
        article = _article(published=datetime.datetime(2026, 11, 4, 9, 0))

        assert _Pipeline().wants_ai_summary(article)

    def test_the_boundary_itself_counts_as_new(self, cutoff):
        assert _Pipeline().wants_ai_summary(_article(published=cutoff))

    def test_the_moment_before_it_does_not(self, cutoff):
        just_before = cutoff - datetime.timedelta(seconds=1)

        assert not _Pipeline().wants_ai_summary(_article(published=just_before))

    def test_an_undated_article_is_treated_as_history(self, cutoff):
        """No date to judge by, so it does not get to spend money.
        The extractive summary is still written either way."""
        assert not _Pipeline().wants_ai_summary(_article())

    def test_a_missing_published_date_falls_back_to_when_it_arrived(self, cutoff):
        article = _article(fetched=datetime.datetime(2026, 11, 5, 8, 0))

        assert _Pipeline().wants_ai_summary(article)


class TestTheSwitchesStillWork:
    def test_ai_off_means_no_written_summary_at_all(self, cutoff):
        article = _article(published=datetime.datetime(2026, 11, 4, 9, 0))

        assert not _Pipeline(enable_ai=False).wants_ai_summary(article)

    def test_no_cutoff_means_every_article(self, monkeypatch):
        """The easy way to break the archive rule is to make the
        cutoff do nothing; this is the only setting where it should."""
        monkeypatch.setattr(settings, "ai_summaries_from", "")
        article = _article(published=datetime.datetime(2020, 5, 1, 9, 0))

        assert _Pipeline().wants_ai_summary(article)

    def test_an_unreadable_cutoff_spends_nothing(self, monkeypatch):
        """A typo in a date must not silently become 'summarize
        everything', which is the expensive direction to fail in."""
        monkeypatch.setattr(settings, "ai_summaries_from", "4 November")
        article = _article(published=datetime.datetime(2026, 11, 4, 9, 0))

        assert not _Pipeline().wants_ai_summary(article)

    def test_an_offset_in_the_cutoff_does_not_raise(self, monkeypatch):
        """Stored timestamps are naive UTC; comparing them against an
        aware value raises instead of being quietly wrong."""
        monkeypatch.setattr(settings, "ai_summaries_from", "2026-11-04T00:00:00+02:00")
        article = _article(published=datetime.datetime(2026, 11, 4, 12, 0))

        assert _Pipeline().wants_ai_summary(article) is True


def test_the_pipeline_actually_asks_for_one():
    """`prefer_ai` was never passed, so the setting was inert: every
    ingested article got the extractive summary whatever the config
    said."""
    import inspect

    source = inspect.getsource(ProcessingPipeline._process_single)

    assert "prefer_ai=self.wants_ai_summary(article)" in source, source
