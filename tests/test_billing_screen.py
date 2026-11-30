# -*- coding: utf-8 -*-
"""Recording what a transfer bought, on a screen instead of in a curl.

Section 2 settled the billing system: "an operator toggling an
entitlement after a transfer arrives is the correct billing system
for the first year." `POST /api/v1/admin/clients/{id}/entitlements`
is that toggle. It shipped on 27 November 2026 with the entitlement
tables and had no screen until 30 November, so every payment
received was a `curl`, and `GET /api/v1/clients/{id}/usage` -- the
call that tells a client what is left -- was declared in
`frontend/src/api.ts` and never invoked by anything.

The hazard the screen exists for is in `test_a_grant_replaces_the_plan`
below, and it is not obvious: a grant does not add to the plan's
bundle, it replaces it. Granting `watchlist_items = 1` to a party on
Basic takes them from ten to one. On a raw form nothing says so; the
client finds out when they are refused.
"""

import datetime
import pathlib
import re

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.billing import entitlements
from src.models.database import (
    Client,
    ClientType,
    SubscriptionPlan,
    User,
    UserRole,
)

PASSWORD = "Str0ng-Passw0rd!"


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'billing.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def accounts(api):
    session = main.SessionFactory()
    try:
        session.add(User(
            email="ops.billing@example.com", name="Ops",
            password_hash=main._hash_password(PASSWORD), role=UserRole.ADMIN,
        ))
        record = Client(
            name="Nova Partija", email="party.billing@example.com",
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.BASIC, country_code="mk", language="mk",
            identity_verified_at=datetime.datetime(2026, 11, 1),
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="party.billing@example.com", name="Office",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=record.id,
        ))
        session.commit()
        return record.id
    finally:
        session.close()


def headers(api, email):
    login = api.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture(scope="module")
def staff(api, accounts):
    return headers(api, "ops.billing@example.com")


@pytest.fixture(scope="module")
def client_own(api, accounts):
    return headers(api, "party.billing@example.com")


# -- What the screen is warning about --------------------------------

def test_a_grant_replaces_the_plan(api, accounts, staff, client_own):
    """The premise of the whole panel, asserted so it cannot drift.

    If `allowance` ever became additive, the warning on the screen
    would be a lie in the other direction, and this is where that
    shows up.
    """
    before = api.get(
        f"/api/v1/clients/{accounts}/entitlements", headers=client_own,
    ).json()["features"]["facebook_pages"]
    assert before["source"] == "plan" and before["limit"] == 2

    api.post(
        f"/api/v1/admin/clients/{accounts}/entitlements", headers=staff,
        json={"feature": "facebook_pages", "quantity": 1, "period": "monthly"},
    )

    after = api.get(
        f"/api/v1/clients/{accounts}/entitlements", headers=client_own,
    ).json()["features"]["facebook_pages"]
    assert after["source"] == "grant"
    assert after["limit"] == 1, (
        "a grant of 1 over a plan of 2 must leave 1, not 3 -- the panel's "
        "before/after line says so and would be wrong otherwise"
    )


def test_the_history_says_who_granted_what(api, accounts, staff, client_own):
    """Rows are additive and never edited, so the list is the billing
    record. It is worth nothing without the operator's name on it."""
    api.post(
        f"/api/v1/admin/clients/{accounts}/entitlements", headers=staff,
        json={
            "feature": "response_draft", "quantity": 5, "period": "monthly",
            "note": "Invoice 2026-114",
        },
    )

    grants = api.get(
        f"/api/v1/clients/{accounts}/entitlements", headers=client_own,
    ).json()["grants"]

    latest = next(row for row in grants if row["feature"] == "response_draft")
    assert latest["granted_by"] == "ops.billing@example.com"
    assert latest["note"] == "Invoice 2026-114"


def test_correcting_a_mistake_leaves_both_rows(api, accounts, staff, client_own):
    """There is no delete on the screen, deliberately. Granting again
    is the correction, and the wrong row stays on the record."""
    before = len(api.get(
        f"/api/v1/clients/{accounts}/entitlements", headers=client_own,
    ).json()["grants"])

    api.post(
        f"/api/v1/admin/clients/{accounts}/entitlements", headers=staff,
        json={"feature": "incidents", "quantity": 0, "period": "once"},
    )
    api.post(
        f"/api/v1/admin/clients/{accounts}/entitlements", headers=staff,
        json={"feature": "incidents", "quantity": 25, "period": "monthly"},
    )

    report = api.get(
        f"/api/v1/clients/{accounts}/entitlements", headers=client_own,
    ).json()
    assert len(report["grants"]) == before + 2
    # Most generous active row wins, so the correction takes effect.
    assert report["features"]["incidents"]["limit"] == 25


# -- The catalogue the picker is built from --------------------------

def test_the_feature_picker_has_a_catalogue_to_read(api, staff):
    """The feature name used to be typed. `respones_draft` is a 422
    and a wasted round trip; a list is not."""
    catalogue = api.get("/api/v1/admin/features", headers=staff)

    assert catalogue.status_code == 200, catalogue.text
    rows = catalogue.json()["features"]
    assert {row["name"] for row in rows} == set(entitlements.FEATURES)
    for row in rows:
        assert row["label"] and row["meaning"], row
        assert row["kind"] in ("stock", "flow", "ceiling", "switch")


def test_the_sales_the_panel_offers_are_real_features():
    """The quick buttons carry a feature name each. A typo there is a
    button that 422s, which nobody would notice until a transfer
    arrived."""
    panel = (
        pathlib.Path(__file__).resolve().parents[1]
        / "frontend/src/adminEntitlements.tsx"
    ).read_text(encoding="utf-8")

    named = set(re.findall(r'feature:\s*"([a-z_]+)"', panel))

    assert named, "no sale buttons found at all"
    assert named <= set(entitlements.FEATURES), (
        f"sale buttons naming features that do not exist: "
        f"{named - set(entitlements.FEATURES)}"
    )


# -- What a client is told when an allowance runs out ----------------

def test_a_refusal_carries_the_numbers_and_the_date(api, accounts, staff):
    """Section 2: "a refusal has to be able to say two of your three
    drafts are left, and they come back on the 28th". The server
    sends those as a dict; `allowanceRefusal` in api.ts turns them
    into that sentence."""
    session = main.SessionFactory()
    try:
        client = session.get(Client, accounts)
        entitlements.grant(
            session, client, "press_brief", quantity=1, period="monthly",
            granted_by="test",
        )
        session.commit()
        entitlements.consume(session, client, "press_brief")
        session.commit()

        with pytest.raises(Exception) as raised:
            entitlements.check(session, client, "press_brief")
    finally:
        session.close()

    detail = raised.value.detail
    assert isinstance(detail, dict), "a sentence cannot carry the numbers"
    assert detail["limit"] == 1
    assert detail["used"] == 1
    assert detail["remaining"] == 0
    assert detail["resets_at"], "without this the client is told no date"


# -- The screen is wired to all of it --------------------------------

def test_the_app_has_a_billing_screen_wired_to_the_routes():
    """A wiring check, and it says so: this suite has no renderer.

    Written narrowly on purpose. The same test for the enrolment
    screen first matched strings anywhere under `frontend/src` and
    survived deleting both the import and the branch that rendered
    the component, because the words were still present in a type
    declaration and in dead JSX.
    """
    frontend = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"
    app = (frontend / "App.tsx").read_text(encoding="utf-8")
    client = (frontend / "api.ts").read_text(encoding="utf-8")
    panel = (frontend / "adminEntitlements.tsx").read_text(encoding="utf-8")

    for call in ("clientEntitlements", "grantEntitlement", "sellableFeatures"):
        assert call in client, f"api.ts does not call {call}"
        assert call in panel, f"the panel does not use {call}"
    assert "admin/clients/${clientId}/entitlements" in client

    assert re.search(
        r'import\s*\{[^}]*AdminEntitlements[^}]*\}\s*from\s*"\./adminEntitlements"',
        app,
    ), "App does not import the billing panel"
    assert "<AdminEntitlements" in app, "App never renders the billing panel"

    # And the warning that is the point of it.
    assert "grant-warning" in panel, "the panel has no reduction warning"
    assert "replaces the plan" in panel, (
        "the warning does not explain why a smaller number takes something away"
    )


def test_the_refusal_sentence_is_wired_where_a_client_meets_it():
    frontend = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"
    client = (frontend / "api.ts").read_text(encoding="utf-8")
    app = (frontend / "App.tsx").read_text(encoding="utf-8")

    assert "export function allowanceRefusal" in client
    # The exact read, not the word. `resets_at` appears in api.ts in
    # three unrelated types, so asserting the substring passed with
    # the field deleted from the one type that matters -- and the
    # TypeScript build did not object either, because the value is
    # cast on the way in. There is no runner for this function, so
    # the expression itself is what there is to assert.
    assert re.search(r"error\.allowance\?\.resets_at", client), (
        "allowanceRefusal no longer reads the reset date off the refusal"
    )
    # Inside the allowance type, not anywhere in the file:
    # `resets_at?: string | null` also appears on FeatureAllowance,
    # so the loose version of this passed with the field deleted from
    # the type the refusal actually uses.
    block = re.search(
        r"readonly allowance\?: \{(.*?)\n  \};", client, re.DOTALL,
    )
    assert block, "ApiError no longer declares an allowance at all"
    assert "resets_at" in block.group(1), (
        "the allowance on a refusal no longer carries the reset date"
    )
    # Used where a paid feature is actually refused, not merely defined.
    assert app.count("allowanceRefusal(error)") >= 2, (
        "the refusal sentence is not used on the paths that hit a limit"
    )
