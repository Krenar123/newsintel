# -*- coding: utf-8 -*-
"""Becoming a client, start to finish.

`docs/PRODUCT_DIRECTION.md` section E: sign up, say what you are, pick
what to watch, and see a first brief immediately. Walked on 29
November 2026 against a corpus holding twelve articles about a watched
politician, it stopped at every step but the last two:

* no sign-up route of any kind, and `POST /api/v1/clients` answered an
  unauthenticated caller `401 Missing bearer token`;
* the client type was a card on the login screen; entitlements came
  from the plan and nothing else, so "say what you are" granted
  nothing;
* the client's own token could not put a single name on their own
  watchlist -- `403 Staff role required`;
* nowhere to ask for a name the registry does not hold;
* and the first brief, on an account minutes old, read "no new
  watchlist movement in this brief window" while the dashboard beside
  it showed twelve matched articles. It was answering "what changed
  since yesterday?" for somebody who had never had a yesterday here.

These are the guards for each of those.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.billing import entitlements
from src.clock import utc_now
from src.models.database import (
    Article,
    Client,
    ClientInvitation,
    ClientType,
    ClientWatchlistItem,
    Entity,
    EntityMention,
    EntityRequest,
    EntityRequestStatus,
    EntityStatus,
    EntityType,
    InvitationStatus,
    Source,
    SubscriptionPlan,
    User,
    UserRole,
)
from src.onboarding import first_brief, invitations
from src.processing.entity_registry import canonicalize
from src.search.normalization import search_blob

STAFF_PASSWORD = "Str0ng-Passw0rd!"
CHOSEN_PASSWORD = "a-long-enough-one"


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'onboarding.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def corpus(api):
    """One approved politician and twelve articles about him, spread
    over the previous twelve days -- the history section E says makes
    day one credible."""
    session = main.SessionFactory()
    try:
        source = Source(
            name="Telma", url="https://telma-onboarding.test",
            country_code="mk", language="mk", source_type="news",
            reliability_score=0.8,
        )
        session.add(source)
        session.flush()
        subject = Entity(
            name="Христијан Мицкоски",
            canonical_name=canonicalize("Христијан Мицкоски"),
            entity_type=EntityType.PERSON,
            status=EntityStatus.APPROVED,
            search_text=search_blob("Христијан Мицкоски"),
        )
        session.add(subject)
        session.flush()
        for index in range(12):
            body = "Мицкоски изјави дека владата ќе продолжи со реформите. " * 10
            article = Article(
                source_id=source.id,
                url=f"https://telma-onboarding.test/{index}",
                title=f"Мицкоски за реформите {index}",
                content=body,
                search_text=search_blob(f"Мицкоски реформи {index}", body),
                published_at=utc_now() - datetime.timedelta(days=index + 1),
                content_hash=f"onboarding-{index}",
                language="mk",
            )
            session.add(article)
            session.flush()
            session.add(EntityMention(
                article_id=article.id, entity_id=subject.id, mention_count=3,
            ))
        session.add(User(
            email="ops.onboarding@example.com",
            name="Ops",
            password_hash=main._hash_password(STAFF_PASSWORD),
            role=UserRole.ADMIN,
        ))
        session.commit()
        return subject.id
    finally:
        session.close()


@pytest.fixture(scope="module")
def staff(api, corpus):
    login = api.post("/api/v1/auth/login", json={
        "email": "ops.onboarding@example.com", "password": STAFF_PASSWORD,
    })
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def invite(api, staff, email, **extra):
    response = api.post(
        "/api/v1/admin/onboarding/invitations",
        headers=staff,
        json={"email": email, **extra},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return body, body["accept_path"].rsplit("/", 1)[-1]


def accept(api, token, **extra):
    payload = {
        "name": "Nova Partija",
        "client_type": "political_party",
        "password": CHOSEN_PASSWORD,
    }
    payload.update(extra)
    return api.post(f"/api/v1/onboarding/{token}", json=payload)


# -- 1. Signing up ----------------------------------------------------

def test_somebody_with_an_invitation_opens_their_own_account(api, staff):
    """The step that did not exist. No operator touches it after the link."""
    _, token = invite(api, staff, "first@nova.test", organisation_name="Nova")

    result = accept(api, token)

    assert result.status_code == 200, result.text
    body = result.json()
    assert body["client"]["email"] == "first@nova.test"
    assert body["access_token"], "signing up signs you in"
    # And the token works, with nothing else supplied.
    me = api.get("/api/v1/auth/me", headers={
        "Authorization": f"Bearer {body['access_token']}",
    })
    assert me.status_code == 200, me.text


def test_the_door_only_opens_once(api, staff):
    _, token = invite(api, staff, "twice@nova.test")
    assert accept(api, token).status_code == 200

    again = accept(api, token, name="Nova Partija Two")

    assert again.status_code == 404


def test_an_expired_link_opens_nothing(api, staff):
    _, token = invite(api, staff, "stale@nova.test", expires_in_days=1)
    session = main.SessionFactory()
    try:
        row = (
            session.query(ClientInvitation)
            .filter(ClientInvitation.email == "stale@nova.test").one()
        )
        row.expires_at = utc_now() - datetime.timedelta(minutes=1)
        session.commit()
    finally:
        session.close()

    assert api.get(f"/api/v1/onboarding/{token}").status_code == 404
    assert accept(api, token).status_code == 404


def test_a_revoked_link_opens_nothing(api, staff):
    issued, token = invite(api, staff, "revoked@nova.test")
    revoke = api.post(
        f"/api/v1/admin/onboarding/invitations/{issued['id']}/revoke",
        headers=staff,
    )
    assert revoke.status_code == 200, revoke.text

    assert accept(api, token).status_code == 404


def test_a_guessed_token_is_told_the_same_thing_as_an_expired_one(api, staff):
    """Four ways to hold a bad link, one sentence. Telling them apart
    is a favour only to the person guessing."""
    _, expired = invite(api, staff, "quiet@nova.test")
    session = main.SessionFactory()
    try:
        row = (
            session.query(ClientInvitation)
            .filter(ClientInvitation.email == "quiet@nova.test").one()
        )
        row.expires_at = utc_now() - datetime.timedelta(minutes=1)
        session.commit()
    finally:
        session.close()

    guessed = api.get("/api/v1/onboarding/not-a-real-token")
    stale = api.get(f"/api/v1/onboarding/{expired}")

    assert guessed.status_code == stale.status_code == 404
    assert guessed.json()["detail"] == stale.json()["detail"]


def test_the_token_is_not_stored_and_cannot_be_read_back(api, staff):
    issued, token = invite(api, staff, "secret@nova.test")

    listed = api.get("/api/v1/admin/onboarding/invitations", headers=staff)
    rows = [row for row in listed.json() if row["id"] == issued["id"]]

    assert rows, "the invitation is listed"
    assert "accept_path" not in rows[0]
    assert token not in listed.text
    session = main.SessionFactory()
    try:
        stored = session.get(ClientInvitation, issued["id"])
        assert stored.token_hash != token
        assert stored.token_hash == invitations.hash_token(token)
    finally:
        session.close()


def test_a_short_password_is_refused(api, staff):
    _, token = invite(api, staff, "short@nova.test")

    refused = accept(api, token, password="short")

    assert refused.status_code == 422
    assert str(main.MIN_PASSWORD_LENGTH) in refused.json()["detail"]


def test_a_refused_sign_up_leaves_no_account_behind(api, staff):
    """A 422 halfway through must not leave a client with no user on it."""
    _, token = invite(api, staff, "partial@nova.test")

    assert accept(api, token, password="short").status_code == 422

    session = main.SessionFactory()
    try:
        assert session.query(Client).filter(
            Client.email == "partial@nova.test"
        ).count() == 0
        invitation = (
            session.query(ClientInvitation)
            .filter(ClientInvitation.email == "partial@nova.test").one()
        )
        assert invitation.status is InvitationStatus.PENDING
    finally:
        session.close()
    # And the link still works afterwards.
    assert accept(api, token).status_code == 200


def test_nobody_signs_themselves_up_as_an_administrator(api, staff):
    _, token = invite(api, staff, "sneaky@nova.test")

    refused = accept(api, token, client_type="admin")

    assert refused.status_code == 422


# -- 2. Saying what you are ------------------------------------------

def test_what_you_say_you_are_grants_the_trial_that_goes_with_it(api, staff):
    _, token = invite(api, staff, "figure@nova.test")

    body = accept(
        api, token, name="Ilir Besnik", client_type="political_figure",
    ).json()

    assert "response_draft" in body["applied_defaults"]
    session = main.SessionFactory()
    try:
        client = session.get(Client, body["client"]["id"])
        allowance = entitlements.allowance(session, client, "response_draft")
        assert allowance.quantity == 3
        assert allowance.period == "once", "a trial that refilled would be a plan"
    finally:
        session.close()


def test_a_newsroom_gets_no_tools_for_speaking_in_somebody_s_name(api, staff):
    """The same split that already refuses a journalist defence advice.

    On a plan that *includes* them, which is the only version of this
    worth asserting. Written first against a journalist on Basic, it
    passed with the withholding deleted: Basic grants none of these to
    anybody, so the test was checking the plan bundle and calling it a
    guard.
    """
    _, token = invite(api, staff, "desk@nova.test", plan="political_defense")
    bundled = entitlements.plan_bundle(SubscriptionPlan.POLITICAL_DEFENSE)
    speaking = ("response_assistant", "response_draft", "press_brief")
    assert all(bundled[feature] > 0 for feature in speaking), (
        "this plan has to include them for the test to mean anything"
    )

    body = accept(
        api, token, name="Nova Desk", client_type="journalist",
    ).json()

    session = main.SessionFactory()
    try:
        client = session.get(Client, body["client"]["id"])
        assert client.plan is SubscriptionPlan.POLITICAL_DEFENSE
        for feature in speaking:
            assert entitlements.allowance(
                session, client, feature
            ).quantity == 0, feature
    finally:
        session.close()


def test_a_reader_starts_on_the_free_tier(api, staff):
    _, token = invite(api, staff, "reader@nova.test")

    body = accept(
        api, token, name="Skopje Reader", client_type="diaspora",
    ).json()

    assert body["client"]["plan"] == "free"


def test_what_the_operator_sold_beats_what_the_type_would_default_to(api, staff):
    _, token = invite(api, staff, "sold@nova.test", plan="political_defense")

    body = accept(api, token, name="Bought Party").json()

    assert body["client"]["plan"] == "political_defense"


def test_the_trial_never_takes_away_what_the_plan_already_includes(api, staff):
    """Grants replace the plan bundle rather than adding to it, so a
    three-draft trial written over a Defence plan that includes five
    would have *removed two*."""
    _, token = invite(api, staff, "defence@nova.test", plan="political_defense")

    body = accept(
        api, token, name="Defended Figure", client_type="political_figure",
    ).json()

    session = main.SessionFactory()
    try:
        client = session.get(Client, body["client"]["id"])
        bundled = entitlements.plan_bundle(SubscriptionPlan.POLITICAL_DEFENSE)
        assert entitlements.allowance(
            session, client, "response_draft"
        ).quantity == bundled["response_draft"] == 5
    finally:
        session.close()


def test_signing_up_as_a_figure_does_not_verify_the_figure(api, staff):
    """Saying you are the party is not evidence that you are."""
    _, token = invite(api, staff, "unverified@nova.test")

    body = accept(api, token).json()

    assert body["identity_verification_needed"] is True
    assert body["client"]["identity_verified"] is False
    session = main.SessionFactory()
    try:
        assert session.get(Client, body["client"]["id"]).identity_verified_at is None
    finally:
        session.close()


# -- 3. Picking what to watch ----------------------------------------

@pytest.fixture(scope="module")
def signed_up(api, staff, corpus):
    """One account that completed onboarding, with its own headers."""
    _, token = invite(api, staff, "watcher@nova.test")
    body = accept(api, token, name="Watching Party").json()
    return (
        body["client"]["id"],
        {"Authorization": f"Bearer {body['access_token']}"},
    )


def test_a_client_puts_a_name_on_their_own_watchlist(api, signed_up, corpus):
    client_id, headers = signed_up
    found = api.get("/api/v1/entities?q=Мицкоски", headers=headers)
    assert found.status_code == 200, found.text
    entity = found.json()[0]

    added = api.post(
        f"/api/v1/clients/{client_id}/watchlist",
        headers=headers,
        json={
            "item_type": "entity", "label": entity["name"],
            "value": entity["name"], "entity_id": entity["id"], "priority": 1,
        },
    )

    assert added.status_code == 200, added.text
    assert added.json()["entity_id"] == entity["id"]


def test_a_client_still_cannot_touch_another_client_s_watchlist(api, signed_up, staff):
    """Opening this to clients must not open it to *other* clients."""
    _, headers = signed_up
    _, token = invite(api, staff, "neighbour@nova.test")
    other = accept(api, token, name="Neighbour Party").json()["client"]["id"]

    intruded = api.post(
        f"/api/v1/clients/{other}/watchlist",
        headers=headers,
        json={"item_type": "keyword", "label": "Spy", "value": "Spy"},
    )

    assert intruded.status_code == 403


def test_the_plan_limit_still_holds_when_the_client_is_the_one_adding(api, staff):
    _, token = invite(api, staff, "capped@nova.test")
    body = accept(api, token, name="Capped Party", client_type="diaspora").json()
    client_id = body["client"]["id"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    allowed = entitlements.plan_bundle(SubscriptionPlan.FREE)["watchlist_items"]

    codes = []
    for index in range(allowed + 1):
        codes.append(api.post(
            f"/api/v1/clients/{client_id}/watchlist",
            headers=headers,
            json={
                "item_type": "keyword",
                "label": f"Тема {index}", "value": f"Тема {index}",
            },
        ).status_code)

    assert codes[:allowed] == [200] * allowed
    assert codes[allowed] != 200, "the cap stopped applying to self-service"


def test_a_requested_name_is_watched_as_text_while_it_waits(api, signed_up):
    client_id, headers = signed_up

    asked = api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Арбен Таравари", "entity_type": "person"},
    )

    assert asked.status_code == 200, asked.text
    body = asked.json()
    assert body["status"] == "pending"
    assert body["watchlist_item_id"], (
        "a client should not wait on a curation decision to see coverage"
    )


def test_a_name_the_registry_already_holds_is_not_a_request(api, signed_up, corpus):
    client_id, headers = signed_up

    refused = api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Христијан Мицкоски", "entity_type": "person"},
    )

    assert refused.status_code == 409
    assert "already holds" in refused.json()["detail"]


def test_the_request_reaches_an_operator_s_own_list(api, signed_up, staff):
    client_id, headers = signed_up
    api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Бујар Османи", "entity_type": "person"},
    )

    queue = api.get("/api/v1/admin/entity-requests", headers=staff)

    assert queue.status_code == 200, queue.text
    assert "Бујар Османи" in {row["name"] for row in queue.json()}


def test_approving_a_request_needs_the_registry_row_it_means(api, signed_up, staff):
    """A client typing a name does not make a registry entry."""
    client_id, headers = signed_up
    asked = api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Талат Џафери", "entity_type": "person"},
    ).json()

    refused = api.post(
        f"/api/v1/admin/entity-requests/{asked['id']}/decision",
        headers=staff,
        json={"decision": "approved"},
    )

    assert refused.status_code == 422
    assert "registry row" in refused.json()["detail"]


def test_approving_points_the_client_s_item_at_the_entity(api, signed_up, staff):
    client_id, headers = signed_up
    asked = api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Фатмир Битиќи", "entity_type": "person"},
    ).json()
    session = main.SessionFactory()
    try:
        entity = Entity(
            name="Фатмир Битиќи", canonical_name=canonicalize("Фатмир Битиќи"),
            entity_type=EntityType.PERSON, status=EntityStatus.APPROVED,
            search_text=search_blob("Фатмир Битиќи"),
        )
        session.add(entity)
        session.commit()
        entity_id = entity.id
    finally:
        session.close()

    decided = api.post(
        f"/api/v1/admin/entity-requests/{asked['id']}/decision",
        headers=staff,
        json={"decision": "approved", "entity_id": entity_id},
    )

    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    session = main.SessionFactory()
    try:
        item = session.get(ClientWatchlistItem, asked["watchlist_item_id"])
        assert item.entity_id == entity_id
        assert item.item_type.value == "entity"
    finally:
        session.close()


def test_one_request_is_answered_once(api, signed_up, staff):
    client_id, headers = signed_up
    asked = api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Радмила Шекеринска", "entity_type": "person"},
    ).json()
    first = api.post(
        f"/api/v1/admin/entity-requests/{asked['id']}/decision",
        headers=staff, json={"decision": "declined", "note": "Not covered."},
    )
    assert first.status_code == 200, first.text

    second = api.post(
        f"/api/v1/admin/entity-requests/{asked['id']}/decision",
        headers=staff, json={"decision": "approved", "entity_id": 1},
    )

    assert second.status_code == 409


def test_a_client_cannot_decide_their_own_request(api, signed_up):
    client_id, headers = signed_up
    asked = api.post(
        f"/api/v1/clients/{client_id}/entity-requests",
        headers=headers,
        json={"name": "Никола Груевски", "entity_type": "person"},
    ).json()

    decided = api.post(
        f"/api/v1/admin/entity-requests/{asked['id']}/decision",
        headers=headers,
        json={"decision": "approved", "entity_id": 1},
    )

    assert decided.status_code == 403


# -- 5. The first brief ----------------------------------------------

def test_the_first_brief_covers_the_history_and_not_a_day(api, staff, corpus):
    """The measured defect: an account minutes old was told nothing had
    changed, beside a dashboard showing twelve matched articles."""
    _, token = invite(api, staff, "firstbrief@nova.test")
    body = accept(api, token, name="Fresh Party").json()
    client_id = body["client"]["id"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    api.post(
        f"/api/v1/clients/{client_id}/watchlist",
        headers=headers,
        json={
            "item_type": "entity", "label": "Христијан Мицкоски",
            "value": "Христијан Мицкоски", "entity_id": corpus, "priority": 1,
        },
    )

    brief = api.get(f"/api/v1/clients/{client_id}/briefs/daily", headers=headers)

    assert brief.status_code == 200, brief.text
    answer = brief.json()
    assert answer["period_days"] > 1
    assert answer["matched_articles"], "the corpus already held the history"
    assert "no new watchlist movement" not in answer["headline"]


def test_the_brief_says_which_window_it_used(api, staff, corpus):
    """A fortnight rendered as a day would be this codebase's oldest
    defect -- one field saying two things."""
    _, token = invite(api, staff, "window@nova.test")
    body = accept(api, token, name="Window Party").json()
    client_id = body["client"]["id"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    answer = api.get(
        f"/api/v1/clients/{client_id}/briefs/daily", headers=headers
    ).json()

    assert answer["period_days"] == first_brief.FIRST_BRIEF_CAP_DAYS
    assert str(answer["period_days"]) in answer["summary"]


def test_asking_for_a_window_still_gets_that_window(api, staff, corpus):
    _, token = invite(api, staff, "narrow@nova.test")
    body = accept(api, token, name="Narrow Party").json()
    client_id = body["client"]["id"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    answer = api.get(
        f"/api/v1/clients/{client_id}/briefs/daily?days=1", headers=headers
    ).json()

    assert answer["period_days"] == 1


def test_the_catch_up_is_over_by_the_second_day(api, staff, corpus):
    """Only the first brief. A daily brief that quietly stayed a
    fortnight long would repeat the same stories every morning."""
    _, token = invite(api, staff, "settled@nova.test")
    body = accept(api, token, name="Settled Party").json()
    client_id = body["client"]["id"]
    headers = {"Authorization": f"Bearer {body['access_token']}"}
    session = main.SessionFactory()
    try:
        client = session.get(Client, client_id)
        client.created_at = utc_now() - datetime.timedelta(days=2)
        session.commit()
    finally:
        session.close()

    answer = api.get(
        f"/api/v1/clients/{client_id}/briefs/daily", headers=headers
    ).json()

    assert answer["period_days"] == 1


def test_a_reader_s_catch_up_stays_inside_the_history_their_plan_allows(api, staff):
    """Free history is seven days; the catch-up must not hand out more."""
    _, token = invite(api, staff, "freewindow@nova.test")
    body = accept(
        api, token, name="Free Reader", client_type="diaspora",
    ).json()
    session = main.SessionFactory()
    try:
        client = session.get(Client, body["client"]["id"])
        allowed = entitlements.plan_bundle(SubscriptionPlan.FREE)["history_days"]

        assert first_brief.window_days(session, client) == allowed
        assert allowed < first_brief.FIRST_BRIEF_CAP_DAYS
    finally:
        session.close()
