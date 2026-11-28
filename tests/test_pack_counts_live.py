"""A cap on what is shown is not a finding about how much there is.

The response pack listed at most eight articles, and then reported
eight as the amount of coverage: "8 matched articles in the response
window", "Evidence: 8 articles / 3 sources", beside a dashboard that
had just said ten. Worse than the disagreement, article volume feeds
the confidence score, so the slice bound rated the pack's own
confidence medium when the real coverage made it high.

These tests seed more coverage than either cap and hold the line that
the counts describe the coverage while the caps describe the list.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.clock import utc_now
from src.api import main
from src.search.normalization import search_blob
from src.models.database import (
    Article,
    Client,
    ClientType,
    ClientWatchlistItem,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"

# More than the pack's evidence cap (8) and its old analysis cap (12),
# so a count that comes from either one is visible as a wrong number.
ARTICLE_COUNT = 15


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'counts.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def seeded(client):
    session = main.SessionFactory()
    try:
        record = Client(
            name="Counted Figure",
            email="counted@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
            language="mk",
            identity_verified_at=datetime.datetime(2026, 11, 1),
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="counted.user@example.com",
            name="Counted User",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        item = ClientWatchlistItem(
            client_id=record.id,
            item_type=WatchlistItemType.KEYWORD,
            label="Ilir Besnik",
            value="Ilir Besnik",
        )
        session.add(item)

        sources = []
        for name in ("Telma", "Sitel", "Kanal5"):
            source = Source(
                name=name,
                url=f"https://{name.lower()}.test",
                country_code="mk",
                language="mk",
            )
            session.add(source)
            sources.append(source)
        session.flush()

        # Anchored to the clock, not to the day this was written. Pinned
        # to a literal date, every window below is measured from "now"
        # and the fixture simply ages out of it -- these passed when
        # written and failed nine days later, for no reason in the code.
        now = utc_now()
        for index in range(ARTICLE_COUNT):
            title = f"Opponent accused Ilir Besnik of corruption ({index})"
            body = "An opponent accused Ilir Besnik of corruption in the tender."
            session.add(Article(
                source_id=sources[index % len(sources)].id,
                title=title,
                url=f"https://news.test/counted/{index}",
                content=body,
                search_text=search_blob(title, body),
                published_at=now - datetime.timedelta(hours=index + 1),
                content_hash=f"counted-{index}",
                language="mk",
            ))
        session.commit()
        return {"client_id": record.id, "watchlist_item_id": item.id}
    finally:
        session.close()


@pytest.fixture(scope="module")
def pack(client, seeded):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "counted.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    response = client.get(
        f"/api/v1/clients/{seeded['client_id']}"
        f"/response-pack/{seeded['watchlist_item_id']}?days=30",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_the_pack_counts_the_coverage_not_its_own_evidence_cap(pack):
    assert pack["confidence"]["article_count"] == ARTICLE_COUNT


def test_the_pack_says_how_many_of_them_it_is_showing(pack):
    shown = pack["confidence"]["evidence_shown"]
    assert shown < ARTICLE_COUNT, "this fixture is meant to exceed the cap"
    assert shown == len(pack["source_articles"])


def test_volume_scores_on_the_coverage_not_on_the_cap(pack):
    """Eight capped articles scored 24 of the 30 volume points."""
    assert pack["confidence"]["score"] >= 75
    assert pack["confidence"]["level"] == "high"


def test_the_prose_and_the_numbers_agree(pack):
    """Every count on one screen describes the same set of articles."""
    assert f"{ARTICLE_COUNT} articles" in pack["attack_analysis"]["source_depth"]
    assert f"{ARTICLE_COUNT} item(s)" in pack["situation_summary"]


def test_the_pack_agrees_with_the_dashboard_that_opened_it(client, seeded):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "counted.user@example.com", "password": PASSWORD},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    dashboard = client.get(
        f"/api/v1/clients/{seeded['client_id']}/dashboard?days=30", headers=headers
    ).json()
    risk = next(
        row for row in dashboard["risk_items"]
        if row["watchlist_item_id"] == seeded["watchlist_item_id"]
    )
    pack = client.get(
        f"/api/v1/clients/{seeded['client_id']}"
        f"/response-pack/{seeded['watchlist_item_id']}?days=30",
        headers=headers,
    ).json()

    assert pack["confidence"]["article_count"] == risk["article_count"]
    assert pack["confidence"]["source_count"] == risk["source_count"]


def test_the_summary_does_not_list_one_headline_three_times(pack):
    """The "Latest examples" tail printed bare titles, so a burst of
    three portals carrying one story printed that story three times."""
    assert "Latest examples" not in pack["situation_summary"]
