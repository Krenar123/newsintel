"""The cache may serve yesterday's numbers. Never yesterday's client.

The dashboard payload is cached whole, and the payload carries the
client record: name, type, plan, language, is_active. Watchlist edits
clear the cache; nothing clears it when the client row itself changes.

client_type is the field that decides which workspace renders, which
prompts are offered and what the page calls the reader, so a client
re-typed from pr_agency to political_figure kept being shown the
agency desk until the cache expired -- the product addressing the
wrong person with the wrong tools, confidently.

Counts can be a few minutes old. Identity cannot.
"""

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.models.database import (
    Client,
    ClientType,
    ClientWatchlistItem,
    SubscriptionPlan,
    User,
    UserRole,
    WatchlistItemType,
)

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'identity.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def account(client):
    session = main.SessionFactory()
    try:
        record = Client(
            name="Old Name",
            email="identity@example.com",
            client_type=ClientType.PR_AGENCY,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
            language="mk",
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="identity.user@example.com",
            name="Identity User",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        session.add(ClientWatchlistItem(
            client_id=record.id,
            item_type=WatchlistItemType.KEYWORD,
            label="Watched",
            value="Watched",
        ))
        session.commit()
        return record.id
    finally:
        session.close()


@pytest.fixture(scope="module")
def headers(client, account):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "identity.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def dashboard(client, account, headers):
    response = client.get(f"/api/v1/clients/{account}/dashboard?days=30", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_a_re_typed_client_is_not_served_the_old_workspace(client, account, headers):
    first = dashboard(client, account, headers)
    assert first["metrics"]["cache_status"] == "miss"
    assert first["client"]["client_type"] == "pr_agency"

    session = main.SessionFactory()
    try:
        record = session.get(Client, account)
        record.client_type = ClientType.POLITICAL_FIGURE
        record.name = "New Name"
        record.plan = SubscriptionPlan.ENTERPRISE
        session.commit()
    finally:
        session.close()

    second = dashboard(client, account, headers)
    assert second["metrics"]["cache_status"] == "hit", "this test needs the cached path"
    assert second["client"]["client_type"] == "political_figure"
    assert second["client"]["name"] == "New Name"
    assert second["client"]["plan"] == "enterprise"


def test_the_expensive_half_is_still_cached(client, account, headers):
    """Only identity is re-read; the point of the cache survives."""
    served = dashboard(client, account, headers)

    assert served["metrics"]["cache_status"] == "hit"
    assert served["metrics"]["cache_age_seconds"] >= 0
    assert "risk_items" in served
