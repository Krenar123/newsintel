"""An Albanian-language client gets Albanian drafts from the live endpoint."""

import datetime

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
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'test.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def albanian_client(client):
    """A political figure whose account language is Albanian."""
    session = main.SessionFactory()
    try:
        record = Client(
            name="Albanian Figure",
            email="figure@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
            language="sq",
            identity_verified_at=datetime.datetime(2026, 11, 1),
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="figure.user@example.com",
            name="Figure User",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        item = ClientWatchlistItem(
            client_id=record.id,
            item_type=WatchlistItemType.ENTITY,
            label="Test Figure",
            value="Test Figure",
        )
        session.add(item)
        session.commit()
        return {"client_id": record.id, "watchlist_item_id": item.id}
    finally:
        session.close()


@pytest.fixture(scope="module")
def response_pack(client, albanian_client):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "figure.user@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    response = client.get(
        f"/api/v1/clients/{albanian_client['client_id']}"
        f"/response-pack/{albanian_client['watchlist_item_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_the_pack_reports_the_client_language(response_pack):
    assert response_pack["client"]["language"] == "sq"


def test_every_template_draft_carries_albanian_text(response_pack):
    drafts = response_pack["draft_responses"]
    assert drafts, "no drafts were returned"
    for draft in drafts:
        assert draft["sq_text"], f"{draft['version_id']} has no Albanian text"


def test_albanian_text_differs_from_the_macedonian_text(response_pack):
    for draft in response_pack["draft_responses"]:
        assert draft["sq_text"] != draft["mk_text"]


def test_the_pack_answers_whether_this_happened_before(response_pack):
    """An empty archive must say so rather than imply a clean record."""
    precedent = response_pack["precedent"]

    assert precedent["status"] == "no_allegation"
    assert precedent["headline"]
    assert precedent["guidance"]


def test_the_history_card_is_filled_from_the_precedent_search(response_pack):
    """It used to be a fixed string promising a backfill that had happened."""
    assert (
        response_pack["attack_analysis"]["historical_context_note"]
        == response_pack["precedent"]["headline"]
    )
