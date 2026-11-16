"""The flagged-article count has to be a backlog, not a page size.

The audit stopped scanning as soon as it had filled the page it was
asked for, and reported the length of that page as `issue_count`. An
operator looking at "25 flagged" was looking at the number 25. They
approved one, the next flagged article moved up into the page, and the
count sat exactly where it was -- the same defect the fix queue's badge
had and had already been fixed for, one layer further down, where the
fix did not reach: the queue asked the audit for 25 issues and counted
what came back, so `by_area.article_quality` was 25 however many were
really waiting.

Here with 27 flagged articles and a page of 5.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.clock import utc_now
from src.models.database import (
    Article, Source, User, UserRole,
)
from src.search.normalization import search_blob

PASSWORD = "Str0ng-Passw0rd!"
FLAGGED = 27
PAGE = 5


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'quality.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def corpus(client):
    """Twenty-seven stored homepage captures and three real reports."""
    session = main.SessionFactory()
    now = utc_now()
    try:
        session.add(User(
            email="quality.ops@example.com", name="Operations",
            password_hash=main._hash_password(PASSWORD), role=UserRole.ADMIN,
        ))
        source = Source(
            name="Vecer", url="https://vecer.test", country_code="mk",
            source_type="news", is_active=True, language="mk",
        )
        session.add(source)
        session.flush()

        for index in range(FLAGGED):
            title = "Почетна | Вечер"
            body = "Почетна Вести Спорт Магазин Контакт"
            session.add(Article(
                source_id=source.id, url=f"https://vecer.test/home-{index}",
                title=title, content=body, search_text=search_blob(title, body),
                content_hash=f"flagged-{index}", language="mk",
                ingestion_method="scrape", is_processed=True,
                word_count=len(body.split()),
                published_at=now - datetime.timedelta(hours=index),
                fetched_at=now, ingested_at=now - datetime.timedelta(hours=index),
            ))

        body = (
            "Sobranie debated the budget amendment on Thursday, with the "
            "opposition asking for a separate vote on the energy line. The "
            "session ran past midnight and the vote was postponed until the "
            "committee reports back, which the chair said would be within a "
            "fortnight at the latest, after the ministry supplies its costings."
        )
        for index in range(3):
            title = f"Budget amendment postponed {index}"
            session.add(Article(
                source_id=source.id, url=f"https://vecer.test/real-{index}",
                title=title, content=body, search_text=search_blob(title, body),
                content_hash=f"real-{index}", language="mk",
                ingestion_method="scrape", is_processed=True,
                word_count=len(body.split()),
                published_at=now - datetime.timedelta(days=1, hours=index),
                fetched_at=now, ingested_at=now - datetime.timedelta(days=1, hours=index),
            ))
        session.commit()
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, corpus):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "quality.ops@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _audit(client, headers, limit=PAGE):
    return client.get(
        f"/api/v1/admin/article-quality?country_code=mk&method=all&limit={limit}",
        headers=headers,
    ).json()


class TestTheCountIsTheBacklog:
    def test_it_counts_past_the_page_it_returns(self, client, headers):
        payload = _audit(client, headers)

        assert payload["issue_count"] == FLAGGED, (
            "issue_count is the page size again, so clearing items will "
            "not move it"
        )
        assert len(payload["issues"]) == PAGE

    def test_the_page_is_still_the_size_that_was_asked_for(self, client, headers):
        """Counting everything must not mean sending everything."""
        assert len(_audit(client, headers, limit=2)["issues"]) == 2

    def test_the_count_does_not_depend_on_the_page_size(self, client, headers):
        assert _audit(client, headers, limit=2)["issue_count"] == FLAGGED
        assert _audit(client, headers, limit=25)["issue_count"] == FLAGGED

    def test_real_articles_are_not_counted(self, client, headers):
        """A count that is really "every article" would pass the tests
        above and tell the operator nothing."""
        assert _audit(client, headers)["issue_count"] == FLAGGED
        assert FLAGGED < 30

    def test_the_reason_breakdown_covers_everything_counted(self, client, headers):
        """The reason tally was accumulated inside the page loop, so it
        described five articles beside a count of twenty-seven."""
        payload = _audit(client, headers)

        assert sum(payload["reason_counts"].values()) >= payload["issue_count"]

    def test_it_says_when_the_count_is_a_floor(self, client, headers):
        """Below the scan ceiling the number is exact, and the page
        must not hedge a number it is sure of."""
        assert _audit(client, headers)["issue_count_capped"] is False


class TestTheQueueBreakdownAgrees:
    def test_the_queue_reports_the_backlog_not_its_own_page(self, client, headers):
        payload = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=5", headers=headers,
        ).json()

        assert payload["summary"]["by_area"]["article_quality"] == FLAGGED
        assert payload["summary"]["shown"] == 5

    def test_the_tiles_still_add_up_to_the_badge(self, client, headers):
        summary = client.get(
            "/api/v1/admin/ops/fix-queue?country_code=mk&limit=5", headers=headers,
        ).json()["summary"]

        assert sum(summary["by_area"].values()) == summary["total"]
