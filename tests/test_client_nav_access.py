"""Everything a client-role user's own nav offers must be reachable.

The dashboard gated these queries behind a staff-only flag while still
listing the pages in a client's nav, so five of their six pages rendered
empty. The frontend now derives both from one list; this pins the other
half of that contract, so adding require_staff to one of these endpoints
fails here rather than in a client's browser.
"""

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.models.database import (
    Client,
    ClientType,
    SubscriptionPlan,
    User,
    UserRole,
)

PASSWORD = "Str0ng-Passw0rd!"

# The paths behind a client's nav: News, People & Orgs, Story Spread,
# Trends, Alerts, plus the filters and panels those pages render.
CLIENT_NAV_ENDPOINTS = [
    "/api/v1/articles?limit=5",
    "/api/v1/saved-searches",
    "/api/v1/categories?days=90",
    "/api/v1/sources/stats?days=90",
    "/api/v1/entities?limit=5",
    "/api/v1/topics/briefing?q=tender",
    "/api/v1/story-clusters?country_code=mk&days=30&limit=5",
    "/api/v1/trends?days=90&limit=5",
    "/api/v1/alerts",
]

STAFF_ONLY_ENDPOINTS = [
    "/api/v1/admin/entities/review",
    "/api/v1/admin/ingestion/runs",
    "/api/v1/admin/live-ops",
]


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'nav.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def client_token(api):
    session = main.SessionFactory()
    try:
        record = Client(
            name="Political Figure",
            email="figure@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="nav.client@example.com",
            name="Nav Client",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        session.commit()
    finally:
        session.close()

    login = api.post(
        "/api/v1/auth/login",
        json={"email": "nav.client@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


@pytest.mark.parametrize("path", CLIENT_NAV_ENDPOINTS)
def test_a_client_can_load_every_page_their_nav_offers(api, client_token, path):
    response = api.get(path, headers={"Authorization": f"Bearer {client_token}"})

    assert response.status_code == 200, f"{path} -> {response.status_code} {response.text}"


@pytest.mark.parametrize("path", STAFF_ONLY_ENDPOINTS)
def test_a_client_is_still_refused_the_staff_pages(api, client_token, path):
    """Widening the nav must not have widened anything else."""
    response = api.get(path, headers={"Authorization": f"Bearer {client_token}"})

    assert response.status_code == 403, f"{path} -> {response.status_code}"


@pytest.mark.parametrize("path", CLIENT_NAV_ENDPOINTS + STAFF_ONLY_ENDPOINTS)
def test_none_of_these_are_open_without_a_token(api, path):
    assert api.get(path).status_code in (401, 403)


def test_every_page_in_the_client_nav_has_a_query_enabled_for_it():
    """The drift this fixes, guarded in the direction it drifted.

    visibleViews lists the pages a client sees; canSeeView decides which
    queries run. Adding a page to that list without enabling its data is
    what left five pages blank, and it fails here now.
    """
    import pathlib
    import re

    source = (
        pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src" / "App.tsx"
    ).read_text(encoding="utf-8")

    listed = re.search(
        r"return views\.filter\(\(item\) => \[([^\]]+)\]\.includes\(item\.id\)\)",
        source,
    )
    assert listed, "could not find the client branch of visibleViews"
    client_views = re.findall(r'"([a-z]+)"', listed.group(1))
    assert client_views, "client nav list parsed as empty"

    gated = set(re.findall(r'canSeeView\("([a-z]+)"\)', source))
    missing = [view for view in client_views if view not in gated]

    assert missing == [], f"client nav offers {missing} but no query is enabled for them"
