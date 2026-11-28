"""Anyone may watch anyone; only a verified account may be someone.

Watching a public figure needs no permission from them: the coverage is
public, and a party's opponent desk is one account watching another on
purpose. Two features cross from watching into *being*. The response pack
writes first-person drafts -- "We have seen the recent claims concerning
X", "Our answer on X is simple" -- and the press brief prepares what X
will stand behind at a podium. Both export to PDF on headed paper.

Before the gate below, an account whose name on file was "Some Stranger"
could put a sitting party leader on its watchlist and get four drafts
speaking for him, plus the PDF, in one request. Nothing anywhere asked
whether the account was his.
"""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.billing import entitlements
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
TARGET = "Христијан Мицкоски"


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'speaking.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        yield test_client
    settings.database_url = original


@pytest.fixture(scope="module")
def accounts(api):
    """One account nobody has verified, and the staff who could."""
    session = main.SessionFactory()
    try:
        stranger = Client(
            name="Some Stranger",
            email="stranger@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.ENTERPRISE,
            country_code="mk",
            language="mk",
        )
        session.add(stranger)
        session.flush()
        session.add(User(
            email="stranger.user@example.com",
            name="Stranger",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT,
            client_id=stranger.id,
        ))
        session.add(User(
            email="operator@example.com",
            name="Operator",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.ADMIN,
        ))
        session.add(User(
            email="analyst@example.com",
            name="Analyst",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.ANALYST,
        ))
        item = ClientWatchlistItem(
            client_id=stranger.id,
            item_type=WatchlistItemType.ENTITY,
            label=TARGET,
            value=TARGET,
        )
        session.add(item)
        session.commit()
        return {"client_id": stranger.id, "watchlist_item_id": item.id}
    finally:
        session.close()


def _token(api, email):
    login = api.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.fixture
def client_headers(api, accounts):
    return _token(api, "stranger.user@example.com")


@pytest.fixture
def operator_headers(api, accounts):
    return _token(api, "operator@example.com")


@pytest.fixture
def analyst_headers(api, accounts):
    return _token(api, "analyst@example.com")


@pytest.fixture(autouse=True)
def unverified(accounts):
    """Every test starts from the state a new account is in."""
    session = main.SessionFactory()
    try:
        record = session.get(Client, accounts["client_id"])
        record.identity_verified_at = None
        record.verified_by = None
        record.verification_note = None
        session.commit()
    finally:
        session.close()


def _verify(api, operator_headers, client_id, note="Mail from the party domain."):
    response = api.post(
        f"/api/v1/admin/clients/{client_id}/identity-verification",
        headers=operator_headers,
        json={"verified": True, "note": note},
    )
    assert response.status_code == 200, response.text
    return response.json()


class TestTheGate:
    """What an account nobody has verified cannot do."""

    def test_a_new_account_is_not_verified(self, api, accounts, client_headers):
        """Nothing grants this by default."""
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}", headers=client_headers
        )
        assert response.status_code == 200, response.text
        assert response.json()["identity_verified"] is False
        assert response.json()["identity_verified_at"] is None

    def test_an_account_created_today_arrives_unverified(
        self, api, operator_headers
    ):
        """Through the real route, with nothing reset underneath it.

        The test above resets the column before it looks, so a column
        default of `now()` would slip past it. This one creates an
        account the way an operator does and reads back what the product
        gave it.
        """
        created = api.post(
            "/api/v1/clients",
            headers=operator_headers,
            json={
                "name": "Brand New Account",
                "email": "brand.new@example.com",
                "client_type": "political_figure",
                "plan": "basic",
                "country_code": "mk",
                "language": "mk",
            },
        )
        assert created.status_code == 200, created.text
        assert created.json()["identity_verified"] is False
        assert created.json()["identity_verified_at"] is None

        # Leave the module's database as it was found: the checklist
        # tests below count every active account in the country.
        session = main.SessionFactory()
        try:
            session.delete(session.get(Client, created.json()["id"]))
            session.commit()
        finally:
            session.close()

    def test_the_migration_verifies_nobody(self, tmp_path, monkeypatch):
        """A deploy must not hand the gate to every account already there.

        Backfilling would have written "verified" against rows on the
        strength of nothing but their existing -- into the column that
        decides who may publish a statement in a politician's name.
        """
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import create_engine, text

        root = __import__("pathlib").Path(__file__).resolve().parents[1]
        url = f"sqlite:///{tmp_path / 'deploy.db'}"
        monkeypatch.setattr(settings, "database_url", url)
        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "migrations"))

        # A client that predates the column, as a real deploy has.
        command.upgrade(config, "93364f9f4d01")
        engine = create_engine(url)
        with engine.begin() as connection:
            connection.execute(text(
                "INSERT INTO clients (name, client_type, plan, country_code, "
                "language, risk_tolerance, is_active, created_at, updated_at) "
                "VALUES ('Existing Party', 'POLITICAL_PARTY', 'BASIC', 'mk', "
                "'mk', 'balanced', 1, '2026-01-01', '2026-01-01')"
            ))
        command.upgrade(config, "head")
        with engine.begin() as connection:
            rows = connection.execute(text(
                "SELECT name, identity_verified_at FROM clients"
            )).fetchall()
        assert rows, "the row did not survive the migration"
        for name, verified_at in rows:
            assert verified_at is None, f"{name} was backfilled as verified"

    def test_the_response_pack_is_refused(self, api, accounts, client_headers):
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}",
            headers=client_headers,
        )
        assert response.status_code == 403, response.text
        detail = response.json()["detail"]
        assert detail["reason"] == "identity_not_verified"
        assert detail["feature"] == "response_draft"

    def test_no_draft_text_comes_back_with_the_refusal(
        self, api, accounts, client_headers
    ):
        """A 403 that still carried the drafts would be a 403 in name."""
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}",
            headers=client_headers,
        )
        assert TARGET not in response.text
        assert "draft_responses" not in response.text

    def test_the_pdf_export_is_refused_too(self, api, accounts, client_headers):
        """The export is the same document; gating only the JSON is no gate."""
        response = api.post(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}/report",
            headers=client_headers,
        )
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["reason"] == "identity_not_verified"

    def test_the_press_brief_is_refused(self, api, accounts, client_headers):
        response = api.post(
            f"/api/v1/clients/{accounts['client_id']}/party-briefing",
            headers=client_headers,
            json={"topic": TARGET},
        )
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["feature"] == "press_brief"

    def test_the_press_brief_pdf_is_refused(self, api, accounts, client_headers):
        response = api.post(
            f"/api/v1/clients/{accounts['client_id']}/party-briefing/report",
            headers=client_headers,
            json={"topic": TARGET},
        )
        assert response.status_code == 403, response.text

    def test_an_analyst_asking_on_the_account_s_behalf_is_refused(
        self, api, accounts, analyst_headers
    ):
        """The gate is on the client, not on who typed the request.

        An analyst generating the draft produces exactly the same
        document, in exactly the same name. Checking the caller's role
        instead would leave the whole thing open to everyone on this
        side of it.
        """
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}",
            headers=analyst_headers,
        )
        assert response.status_code == 403, response.text
        assert response.json()["detail"]["reason"] == "identity_not_verified"

    def test_the_refusal_names_the_account_and_says_what_is_unaffected(
        self, api, accounts, client_headers
    ):
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}",
            headers=client_headers,
        )
        message = response.json()["detail"]["message"]
        assert "Some Stranger" in message
        assert "Monitoring" in message


class TestWatchingIsStillAllowed:
    """The thing this must not break."""

    def test_the_dashboard_still_opens(self, api, accounts, client_headers):
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}/dashboard",
            headers=client_headers,
        )
        assert response.status_code == 200, response.text

    def test_the_daily_brief_pdf_still_generates(
        self, api, accounts, client_headers
    ):
        """Coverage of a public figure is public. An opponent desk is this."""
        response = api.post(
            f"/api/v1/clients/{accounts['client_id']}/briefs/daily/report",
            headers=client_headers,
        )
        assert response.status_code == 200, response.text

    def test_the_attack_timeline_still_opens(self, api, accounts, client_headers):
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/attack-timeline/{accounts['watchlist_item_id']}",
            headers=client_headers,
        )
        assert response.status_code == 200, response.text

    def test_a_watchlist_item_can_still_be_added(
        self, api, accounts, operator_headers
    ):
        """Adding one is already staff-only; it must not also need this."""
        response = api.post(
            f"/api/v1/clients/{accounts['client_id']}/watchlist",
            headers=operator_headers,
            json={"item_type": "topic", "label": "Energy", "value": "energy"},
        )
        assert response.status_code in (200, 201), response.text


class TestTheRefusalCostsNothing:
    def test_a_refused_draft_is_not_spent(self, api, accounts, client_headers):
        """Refusing before the meter, not after.

        `check` is called before the work and `consume` after it. If the
        identity gate sat below either of them, an account that may not
        speak would still burn one of its three free drafts every time
        it was told so.
        """
        session = main.SessionFactory()
        try:
            record = session.get(Client, accounts["client_id"])
            before = entitlements.usage_of(session, record, "response_draft")
        finally:
            session.close()

        for _ in range(3):
            api.get(
                f"/api/v1/clients/{accounts['client_id']}"
                f"/response-pack/{accounts['watchlist_item_id']}",
                headers=client_headers,
            )

        session = main.SessionFactory()
        try:
            record = session.get(Client, accounts["client_id"])
            after = entitlements.usage_of(session, record, "response_draft")
        finally:
            session.close()
        assert after == before


class TestRecordingIt:
    def test_verifying_opens_the_response_pack(
        self, api, accounts, operator_headers, client_headers
    ):
        _verify(api, operator_headers, accounts["client_id"])
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}",
            headers=client_headers,
        )
        assert response.status_code == 200, response.text
        assert response.json()["draft_responses"]

    def test_the_record_says_who_and_how(self, api, accounts, operator_headers):
        body = _verify(
            api, operator_headers, accounts["client_id"],
            note="Phoned the chief of staff on the party switchboard.",
        )
        assert body["identity_verified"] is True
        assert body["verified_by"] == "operator@example.com"
        assert "switchboard" in body["verification_note"]
        assert body["identity_verified_at"]

    def test_verifying_without_saying_how_is_refused(
        self, api, accounts, operator_headers
    ):
        """A record that does not say what was seen is not a record."""
        response = api.post(
            f"/api/v1/admin/clients/{accounts['client_id']}/identity-verification",
            headers=operator_headers,
            json={"verified": True},
        )
        assert response.status_code == 422, response.text

    def test_a_client_cannot_verify_themselves(
        self, api, accounts, client_headers
    ):
        response = api.post(
            f"/api/v1/admin/clients/{accounts['client_id']}/identity-verification",
            headers=client_headers,
            json={"verified": True, "note": "It is me, honestly."},
        )
        assert response.status_code == 403, response.text

    def test_withdrawing_closes_it_again(
        self, api, accounts, operator_headers, client_headers
    ):
        _verify(api, operator_headers, accounts["client_id"])
        revoked = api.post(
            f"/api/v1/admin/clients/{accounts['client_id']}/identity-verification",
            headers=operator_headers,
            json={"verified": False},
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["identity_verified"] is False
        response = api.get(
            f"/api/v1/clients/{accounts['client_id']}"
            f"/response-pack/{accounts['watchlist_item_id']}",
            headers=client_headers,
        )
        assert response.status_code == 403

    def test_withdrawing_keeps_why_it_was_granted(
        self, api, accounts, operator_headers
    ):
        """Revoking should not erase the reasoning that led to the grant."""
        _verify(api, operator_headers, accounts["client_id"],
                note="Letter on Assembly paper, seen 12 November.")
        revoked = api.post(
            f"/api/v1/admin/clients/{accounts['client_id']}/identity-verification",
            headers=operator_headers,
            json={"verified": False},
        )
        assert "Assembly paper" in (revoked.json()["verification_note"] or "")


class TestWhatTheClientIsToldAboutIt:
    def test_the_client_payload_does_not_carry_the_operator_or_the_note(
        self, api, accounts, operator_headers, client_headers
    ):
        """The note names third parties and the verifier is staff.

        A client reading their own account should learn whether they are
        verified, not whose phone call settled it.
        """
        _verify(api, operator_headers, accounts["client_id"],
                note="Spoke to Marija Miteva, chief of staff.")
        body = api.get(
            f"/api/v1/clients/{accounts['client_id']}", headers=client_headers
        ).json()
        assert body["identity_verified"] is True
        assert "verified_by" not in body
        assert "verification_note" not in body
        assert "Miteva" not in str(body)


class TestTheChecklistSaysSo:
    def test_it_counts_who_may_speak(self, api, accounts, operator_headers):
        """An operator should learn this before a demo, not during one.

        The gate refuses one request at a time, which an operator finds
        out about when a client rings to say a button stopped working.
        """
        response = api.get(
            "/api/v1/admin/launch-checklist", headers=operator_headers
        )
        assert response.status_code == 200, response.text
        checks = {check["key"]: check for check in response.json()["checks"]}
        assert "identities_verified" in checks
        check = checks["identities_verified"]
        assert check["status"] == "warn"
        assert "Some Stranger" in check["detail"]

    def test_it_passes_once_everyone_is_verified(
        self, api, accounts, operator_headers
    ):
        _verify(api, operator_headers, accounts["client_id"])
        response = api.get(
            "/api/v1/admin/launch-checklist", headers=operator_headers
        )
        checks = {check["key"]: check for check in response.json()["checks"]}
        assert checks["identities_verified"]["status"] == "pass"
