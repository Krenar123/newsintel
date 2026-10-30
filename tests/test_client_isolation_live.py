"""One client must never reach another client's data.

The structural guards in test_api_authorization keep every client route
calling the ownership check. They cannot show the check works. These
drive two real clients through the API and try the crossing.
"""

import pytest


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'isolation.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def world(api):
    """Two unrelated clients, each with a watchlist item and a case."""
    from src.api import main
    from src.models.database import (
        Client, ClientIncident, ClientType, ClientWatchlistItem,
        SubscriptionPlan, User, UserRole, WatchlistItemType,
    )

    session = main.SessionFactory()
    made = {}
    try:
        for key in ("alpha", "beta"):
            client = Client(
                name=f"{key} office", email=f"{key}@example.com",
                client_type=ClientType.POLITICAL_FIGURE,
                plan=SubscriptionPlan.PRO, country_code="mk", is_active=True,
            )
            session.add(client)
            session.flush()
            session.add(User(
                email=f"{key}.user@example.com", name=key,
                password_hash=main._hash_password("Str0ng-Passw0rd!"),
                role=UserRole.CLIENT, client_id=client.id,
            ))
            item = ClientWatchlistItem(
                client_id=client.id, item_type=WatchlistItemType.KEYWORD,
                label=f"{key} subject", value=f"{key} subject",
                response_assist_enabled=True, priority=1,
            )
            session.add(item)
            incident = ClientIncident(
                client_id=client.id, title=f"{key} private case",
                severity="high", status="open",
                summary=f"Only {key} should ever see this.",
            )
            session.add(incident)
            session.flush()
            made[key] = {
                "client_id": client.id,
                "watchlist_item_id": item.id,
                "incident_id": incident.id,
            }
        session.add(User(
            email="staff.user@example.com", name="staff",
            password_hash=main._hash_password("Str0ng-Passw0rd!"),
            role=UserRole.ADMIN,
        ))
        session.commit()
    finally:
        session.close()
    return made


def token(api, email):
    response = api.post("/api/v1/auth/login", json={
        "email": email, "password": "Str0ng-Passw0rd!",
    })
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture(scope="module")
def alpha(api, world):
    return token(api, "alpha.user@example.com")


@pytest.fixture(scope="module")
def staff(api, world):
    return token(api, "staff.user@example.com")


def crossing_paths(world):
    """Alpha's token, beta's identifiers."""
    beta = world["beta"]
    client_id = beta["client_id"]
    return [
        f"/api/v1/clients/{client_id}/dashboard",
        f"/api/v1/clients/{client_id}/risk",
        f"/api/v1/clients/{client_id}/watchlist",
        f"/api/v1/clients/{client_id}/incidents",
        f"/api/v1/clients/{client_id}/saved-briefings",
        f"/api/v1/clients/{client_id}/saved-topics",
        f"/api/v1/clients/{client_id}/briefs/daily",
        f"/api/v1/clients/{client_id}/usage",
        f"/api/v1/clients/{client_id}/changes",
        f"/api/v1/clients/{client_id}/chat/conversations",
        f"/api/v1/clients/{client_id}/response-pack/{beta['watchlist_item_id']}",
        f"/api/v1/clients/{client_id}/attack-timeline/{beta['watchlist_item_id']}",
        f"/api/v1/clients/{client_id}/incidents/{beta['incident_id']}/evidence",
    ]


def test_the_crossing_list_covers_the_client_surface(world):
    """If this shrinks, the test below stops proving much."""
    assert len(crossing_paths(world)) >= 12


@pytest.mark.parametrize("index", range(13))
def test_one_client_cannot_read_another_by_client_id(api, alpha, world, index):
    path = crossing_paths(world)[index]

    response = api.get(path, headers=alpha)

    assert response.status_code == 403, f"{path} returned {response.status_code}"


def test_a_client_can_read_their_own(api, alpha, world):
    """The guard has to let the owner through, or it proves nothing."""
    own = world["alpha"]["client_id"]

    assert api.get(f"/api/v1/clients/{own}/dashboard", headers=alpha).status_code == 200
    assert api.get(f"/api/v1/clients/{own}/incidents", headers=alpha).status_code == 200


def test_a_case_belonging_to_another_client_is_not_reachable_through_your_own_id(
    api, alpha, world,
):
    """The id-swap: alpha's own client_id, beta's incident_id. A route
    that authorizes the client and then loads by bare id leaks here."""
    own = world["alpha"]["client_id"]
    theirs = world["beta"]["incident_id"]

    response = api.get(f"/api/v1/clients/{own}/incidents/{theirs}/evidence", headers=alpha)

    assert response.status_code == 404, response.text


def test_the_same_swap_on_a_write_route(api, alpha, world):
    own = world["alpha"]["client_id"]
    theirs = world["beta"]["incident_id"]

    response = api.patch(
        f"/api/v1/clients/{own}/incidents/{theirs}",
        json={"status": "closed"},
        headers=alpha,
    )

    assert response.status_code == 404, response.text


def test_a_watchlist_item_of_another_client_is_not_reachable_either(api, alpha, world):
    own = world["alpha"]["client_id"]
    theirs = world["beta"]["watchlist_item_id"]

    response = api.get(
        f"/api/v1/clients/{own}/attack-timeline/{theirs}", headers=alpha
    )

    assert response.status_code == 404, response.text


def test_staff_may_cross_because_that_is_their_job(api, staff, world):
    """The rule is ownership for clients, not isolation for everyone."""
    beta = world["beta"]["client_id"]

    assert api.get(f"/api/v1/clients/{beta}/dashboard", headers=staff).status_code == 200


def test_another_clients_data_never_appears_in_an_allowed_response(api, alpha, world):
    """Not just the status code: beta's case must not leak into a list
    alpha is allowed to read."""
    own = world["alpha"]["client_id"]

    body = api.get(f"/api/v1/clients/{own}/incidents", headers=alpha).text

    assert "beta private case" not in body
    assert "alpha private case" in body
