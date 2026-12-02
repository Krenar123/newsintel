# -*- coding: utf-8 -*-
"""The first number a weekly-brief reader sees.

The brief is public and free, and the module's own docstring says why:
it is the cheapest acquisition channel this product has, something a
reader abroad forwards to somebody. Its opening sentence is a count,
and the count was every article in the database for that week --
every country, and the ones the quality audit had already excluded --
while the stories under it come from one country's clusters.

With a second country on file, a brief headlined "North Macedonia"
announced 1,701 articles over eight Macedonian stories. 500 of those
were Serbian and none had informed a line of it.
"""

import datetime as dt

import pytest

from src.intelligence import weekly_brief
from src.models.database import (
    Article,
    Source,
    StoryCluster,
    StoryClusterArticle,
    create_all_tables,
    get_engine,
    get_session_factory,
)
from src.search.normalization import search_blob

NOW = dt.datetime(2026, 11, 29, 19, 0)


@pytest.fixture
def session(tmp_path):
    engine = get_engine(f"sqlite:///{tmp_path}/brief.db")
    create_all_tables(engine)
    return get_session_factory(engine)()


@pytest.fixture
def window():
    return weekly_brief.week_window(NOW)


def _articles(session, window, country, count, *, excluded=0):
    source = Source(
        name=f"Portal {country}", url=f"https://{country}.example",
        country_code=country, language="mk",
    )
    session.add(source)
    session.flush()
    rows = []
    for index in range(count):
        title = f"{country} вест {index}"
        article = Article(
            source_id=source.id, title=title,
            url=f"https://{country}.example/{index}", content=title,
            search_text=search_blob(title, title), language="mk",
            content_hash=f"{country}-{index}", word_count=3,
            published_at=window.start + dt.timedelta(hours=index % 100),
            quality_status="excluded" if index < excluded else None,
        )
        session.add(article)
        rows.append(article)
    session.flush()
    return rows


def _cluster(session, window, country, articles):
    cluster = StoryCluster(
        country_code=country, title=articles[0].title,
        canonical_key=f"{country}-{articles[0].id}",
        article_count=len(articles), source_count=len({a.source_id for a in articles}),
        first_published_at=window.start, last_published_at=window.start + dt.timedelta(hours=2),
    )
    session.add(cluster)
    session.flush()
    for article in articles:
        session.add(StoryClusterArticle(
            cluster_id=cluster.id, article_id=article.id,
            source_id=article.source_id,
        ))
    session.commit()
    return cluster


class TestTheCountIsAboutTheBrief:
    def test_another_country_is_not_counted(self, session, window):
        mk = _articles(session, window, "mk", 12)
        _cluster(session, window, "mk", mk[:4])
        _articles(session, window, "rs", 500)
        session.commit()

        brief = weekly_brief.compose(
            session, country_code="mk", window=window, now=NOW,
        )
        assert brief.article_count == 12
        assert "12 articles were collected" in brief.opening

    def test_an_excluded_article_is_not_counted(self, session, window):
        """The quality audit excludes an article from everything the
        client sees. Counting it in a public newsletter is counting it
        twice over: once as collected, never as used."""
        mk = _articles(session, window, "mk", 10, excluded=4)
        _cluster(session, window, "mk", mk[4:8])
        session.commit()
        brief = weekly_brief.compose(
            session, country_code="mk", window=window, now=NOW,
        )
        assert brief.article_count == 6

    def test_a_week_outside_the_window_is_not_counted(self, session, window):
        mk = _articles(session, window, "mk", 5)
        _cluster(session, window, "mk", mk[:3])
        old = _articles(session, weekly_brief.week_window(
            NOW - dt.timedelta(days=14)), "mk-old", 40)
        assert old
        session.commit()
        assert weekly_brief.compose(
            session, country_code="mk", window=window, now=NOW,
        ).article_count == 5


class TestTheTwoSilences:
    def test_nothing_collected_says_the_collection_is_the_gap(self, session, window):
        brief = weekly_brief.compose(
            session, country_code="mk", window=window, now=NOW,
        )
        assert brief.stories == []
        assert "gap in what we collected" in brief.opening

    def test_collected_but_ungrouped_says_the_grouping_has_not_run(
        self, session, window
    ):
        """Blaming the scrapers for the clustering job sends somebody
        to fix the wrong thing."""
        _articles(session, window, "mk", 500)
        session.commit()
        brief = weekly_brief.compose(
            session, country_code="mk", window=window, now=NOW,
        )
        assert brief.stories == []
        # Was "500 article(s) were collected". A developer's plural
        # in the first line a reader of the free brief sees, pinned
        # here by a test that only cared which silence it was.
        assert "500 articles were collected" in brief.opening
        assert "article(s)" not in brief.opening
        assert "the grouping has not run" in brief.opening
        assert "gap in what we collected" not in brief.opening
