"""A second factor, and the audit trail, for a product people attack.

docs/PRODUCT_DIRECTION.md gap C: this holds, for a political figure, a
list of everybody attacking them and drafts of what they intend to
say. A password was the only thing between that and whoever phished
it, and nothing recorded who had read what.

The TOTP implementation is the standard library -- about twenty lines
-- rather than a dependency on the one path that decides whether a
stranger can read that material. It is checked against RFC 6238's own
published vectors below, which is the point of not writing it blind.
"""

import base64
import datetime

import pytest
from fastapi.testclient import TestClient

from src.api import main, totp
from src.clock import utc_now
from src.models.database import (
    AuthToken,
    Client,
    ClientType,
    SubscriptionPlan,
    User,
    UserRole,
)

PASSWORD = "Str0ng-Passw0rd!"

#: RFC 6238 appendix B, the SHA-1 rows. The seed is the ASCII string
#: "12345678901234567890" as base32.
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()
RFC_VECTORS = [
    (59, "287082"),
    (1111111109, "081804"),
    (1111111111, "050471"),
    (1234567890, "005924"),
    (2000000000, "279037"),
]


@pytest.fixture(autouse=True)
def _second_factor_on(monkeypatch):
    """The suite runs with the requirement off (see tests/conftest.py).
    This module is the one that tests it on."""
    monkeypatch.setattr(main.settings, "require_second_factor_for_staff", True)
    monkeypatch.setattr(
        main.settings, "require_second_factor_for_plans", "political_defense,campaign",
    )


@pytest.fixture()
def db(tmp_path, monkeypatch):
    from src.models.database import create_all_tables, get_engine, get_session_factory

    engine = get_engine(f"sqlite:///{tmp_path / 'auth.db'}")
    create_all_tables(engine)
    factory = get_session_factory(engine)
    monkeypatch.setattr(main, "SessionFactory", factory)
    session = factory()
    yield session
    session.close()


@pytest.fixture()
def client(db):
    return TestClient(main.app)


def _user(db, role=UserRole.ANALYST, plan=None, email="user@example.com"):
    client_id = None
    if plan is not None:
        account = Client(
            name="Account", email="account@example.com",
            client_type=ClientType.POLITICAL_FIGURE, plan=plan,
            country_code="mk", language="mk",
        )
        db.add(account)
        db.flush()
        client_id = account.id
    user = User(
        email=email, name="Person", role=role, client_id=client_id,
        is_active=True, password_hash=main._hash_password(PASSWORD),
    )
    db.add(user)
    db.commit()
    return user


def _login(client, email="user@example.com", code=None):
    payload = {"email": email, "password": PASSWORD}
    if code is not None:
        payload["totp_code"] = code
    return client.post("/api/v1/auth/login", json=payload)


# --- the algorithm -----------------------------------------------------

@pytest.mark.parametrize("at,expected", RFC_VECTORS)
def test_codes_match_the_rfc_vectors(at, expected):
    """Written rather than imported, so it is checked rather than trusted."""
    assert totp.code_now(RFC_SECRET, at=at) == expected


def test_a_code_from_the_previous_step_is_still_accepted():
    """Phone clocks drift and people type slowly."""
    assert totp.verify(RFC_SECRET, totp.code_now(RFC_SECRET, at=1111111109), at=1111111109 + 30)


def test_a_code_two_steps_old_is_not():
    """Doubling the window doubles how long a shoulder-surfed code
    lives, for very little gain."""
    assert not totp.verify(RFC_SECRET, totp.code_now(RFC_SECRET, at=1111111109), at=1111111109 + 90)


@pytest.mark.parametrize("code", ["", "abcdef", "12345", "1234567", None])
def test_a_malformed_code_is_refused(code):
    """Pins the behaviour, not the guard: the length-and-digits check
    in `verify` is defence in depth, and removing it changes nothing
    observable, because a five-character string cannot equal a
    six-digit one either way."""
    assert totp.verify(RFC_SECRET, code) is False


def test_a_fresh_secret_is_long_enough_and_base32():
    secret = totp.new_secret()
    assert len(base64.b32decode(secret + "=" * (-len(secret) % 8))) == totp.SECRET_BYTES


def test_the_provisioning_uri_carries_what_an_app_needs():
    uri = totp.provisioning_uri("ABCDEFGH", account="a@b.c")
    assert uri.startswith("otpauth://totp/NewsIntel")
    assert "secret=ABCDEFGH" in uri and "period=30" in uri and "digits=6" in uri


# --- who must carry one ------------------------------------------------

def test_staff_must_carry_a_second_factor(db):
    assert main.requires_second_factor(_user(db, role=UserRole.ADMIN, email="a@b.c"))
    assert main.requires_second_factor(_user(db, role=UserRole.ANALYST, email="b@b.c"))


def test_a_defence_client_must_carry_one(db):
    user = _user(db, role=UserRole.CLIENT, plan=SubscriptionPlan.POLITICAL_DEFENSE)
    db.refresh(user)
    assert main.requires_second_factor(user)


def test_an_ordinary_client_need_not(db):
    user = _user(db, role=UserRole.CLIENT, plan=SubscriptionPlan.BASIC)
    db.refresh(user)
    assert main.requires_second_factor(user) is False


def test_a_privileged_session_is_shorter(db):
    staff = _user(db, role=UserRole.ANALYST, email="s@b.c")
    ordinary = _user(db, role=UserRole.CLIENT, plan=SubscriptionPlan.BASIC, email="c@b.c")
    db.refresh(ordinary)

    assert main.session_lifetime(staff) < main.session_lifetime(ordinary)


# --- the gate ----------------------------------------------------------

def test_an_unenrolled_staff_session_can_reach_nothing_but_enrolment(db, client):
    """Refusing everything including the enrolment page would make the
    requirement unenforceable rather than enforced."""
    _user(db)
    body = _login(client).json()
    assert body["second_factor_setup_required"] is True
    headers = {"Authorization": f"Bearer {body['access_token']}"}

    assert client.get("/api/v1/entities?limit=1", headers=headers).status_code == 403
    assert client.post("/api/v1/auth/2fa/setup", json={}, headers=headers).status_code == 200


def test_enrolling_unlocks_the_session_that_enrolled(db, client):
    _user(db)
    headers = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    secret = client.post("/api/v1/auth/2fa/setup", json={}, headers=headers).json()["secret"]

    confirmed = client.post(
        "/api/v1/auth/2fa/confirm", json={"code": totp.code_now(secret)}, headers=headers,
    )

    assert confirmed.status_code == 200
    assert client.get("/api/v1/entities?limit=1", headers=headers).status_code == 200


def test_a_wrong_code_does_not_confirm(db, client):
    _user(db)
    headers = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    client.post("/api/v1/auth/2fa/setup", json={}, headers=headers)

    assert client.post(
        "/api/v1/auth/2fa/confirm", json={"code": "000000"}, headers=headers,
    ).status_code == 401
    assert client.get("/api/v1/entities?limit=1", headers=headers).status_code == 403


# --- logging in afterwards ---------------------------------------------

def _enrol(db, client) -> str:
    headers = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    secret = client.post("/api/v1/auth/2fa/setup", json={}, headers=headers).json()["secret"]
    client.post("/api/v1/auth/2fa/confirm", json={"code": totp.code_now(secret)}, headers=headers)
    return secret


def test_a_password_alone_stops_working(db, client):
    _user(db)
    _enrol(db, client)

    response = _login(client)

    assert response.status_code == 401
    assert "Two-factor code required" in response.json()["detail"]


def test_a_correct_code_logs_in(db, client):
    _user(db)
    secret = _enrol(db, client)

    response = _login(client, code=totp.code_now(secret))

    assert response.status_code == 200
    assert response.json()["second_factor_setup_required"] is False


def test_a_wrong_code_counts_toward_the_login_throttle(db, client, monkeypatch):
    """A six-digit code has a million values. Unthrottled, that is an
    afternoon -- and asking for the code without counting the attempt
    is also a free oracle for whether the password was right."""
    _user(db)
    _enrol(db, client)
    monkeypatch.setattr(main.settings, "login_max_attempts", 2)

    first = _login(client, code="000000")
    second = _login(client, code="000000")
    third = _login(client, code="000000")

    assert first.status_code == 401
    assert second.status_code == 401
    assert third.status_code == 429


def test_the_secret_is_never_handed_out_again(db, client):
    """It is shown once. Reissuing one to whoever holds the session
    would make the second factor a formality."""
    _user(db)
    _enrol(db, client)
    headers = {"Authorization": f"Bearer {_login(client, code=totp.code_now(_secret(db))).json()['access_token']}"}

    response = client.post("/api/v1/auth/2fa/setup", json={}, headers=headers)

    assert response.status_code == 409


def _secret(db) -> str:
    return db.query(User).filter(User.totp_secret.isnot(None)).first().totp_secret


def test_turning_it_off_needs_a_current_code_not_just_a_session(db, client):
    """Somebody who stole a session could otherwise disable the second
    factor and keep the account."""
    _user(db)
    secret = _enrol(db, client)
    headers = {"Authorization": f"Bearer {_login(client, code=totp.code_now(secret)).json()['access_token']}"}

    refused = client.post("/api/v1/auth/2fa/disable", json={"code": "000000"}, headers=headers)
    accepted = client.post(
        "/api/v1/auth/2fa/disable", json={"code": totp.code_now(secret)}, headers=headers,
    )

    assert refused.status_code == 401
    assert accepted.status_code == 200


# --- the audit trail ---------------------------------------------------

from src.models.database import ClientDataAccess  # noqa: E402


def _client_account(db, plan=SubscriptionPlan.BASIC):
    account = Client(
        name="Figure", email="figure@example.com",
        client_type=ClientType.POLITICAL_FIGURE, plan=plan,
        country_code="mk", language="mk",
    )
    db.add(account)
    db.flush()
    user = User(
        email="owner@example.com", name="Owner", role=UserRole.CLIENT,
        client_id=account.id, is_active=True,
        password_hash=main._hash_password(PASSWORD),
    )
    db.add(user)
    db.commit()
    return account, user


def test_a_read_of_a_client_page_is_recorded(db, client):
    account, _ = _client_account(db)
    headers = {
        "Authorization":
            f"Bearer {_login(client, email='owner@example.com').json()['access_token']}"
    }

    client.get(f"/api/v1/clients/{account.id}/dashboard?days=7", headers=headers)

    row = db.query(ClientDataAccess).one()
    assert row.client_id == account.id
    assert row.route == "/api/v1/clients/{client_id}/dashboard"
    assert row.actor_role == "client"
    # The template, never the filled path or the query: the search
    # terms are the part worth protecting, and the template already
    # says what kind of thing was read. Asserted on the placeholder
    # rather than on the absence of the id -- "/api/v1/" contains a
    # "1", which is how the first version of this passed for the
    # wrong reason.
    assert "{client_id}" in row.route
    assert "?" not in row.route
    assert f"/clients/{account.id}/" not in row.route


def test_the_shared_corpus_is_not_a_read_of_anybodys_account(db, client):
    _client_account(db)
    headers = {
        "Authorization":
            f"Bearer {_login(client, email='owner@example.com').json()['access_token']}"
    }

    client.get("/api/v1/articles?limit=1", headers=headers)

    assert db.query(ClientDataAccess).count() == 0


def test_a_refused_attempt_is_recorded_against_the_account_it_was_aimed_at(db, client):
    """A political figure seeing "another account asked for your
    dashboard and was refused" is the whole value of the record."""
    target, _ = _client_account(db)
    other = Client(
        name="Other", email="other@example.com",
        client_type=ClientType.JOURNALIST, plan=SubscriptionPlan.BASIC,
        country_code="mk", language="mk",
    )
    db.add(other)
    db.flush()
    db.add(User(
        email="intruder@example.com", name="Intruder", role=UserRole.CLIENT,
        client_id=other.id, is_active=True,
        password_hash=main._hash_password(PASSWORD),
    ))
    db.commit()
    headers = {
        "Authorization":
            f"Bearer {_login(client, email='intruder@example.com').json()['access_token']}"
    }

    response = client.get(f"/api/v1/clients/{target.id}/dashboard?days=7", headers=headers)

    assert response.status_code == 403
    row = db.query(ClientDataAccess).one()
    assert row.client_id == target.id
    assert row.status_code == 403


def test_an_unauthenticated_request_records_nothing(db, client):
    """There is no actor to name, and the attempt is already in the
    login throttle."""
    account, _ = _client_account(db)

    client.get(f"/api/v1/clients/{account.id}/dashboard")

    assert db.query(ClientDataAccess).count() == 0


def test_the_client_can_read_their_own_record(db, client):
    account, _ = _client_account(db)
    headers = {
        "Authorization":
            f"Bearer {_login(client, email='owner@example.com').json()['access_token']}"
    }
    client.get(f"/api/v1/clients/{account.id}/dashboard?days=7", headers=headers)

    body = client.get(f"/api/v1/clients/{account.id}/access-log", headers=headers).json()

    assert body["total"] >= 1
    assert body["entries"][0]["actor_name"] == "Owner"


def test_one_client_cannot_read_anothers_record(db, client):
    account, _ = _client_account(db)
    other = Client(
        name="Other", email="other@example.com",
        client_type=ClientType.JOURNALIST, plan=SubscriptionPlan.BASIC,
        country_code="mk", language="mk",
    )
    db.add(other)
    db.flush()
    db.add(User(
        email="intruder@example.com", name="Intruder", role=UserRole.CLIENT,
        client_id=other.id, is_active=True,
        password_hash=main._hash_password(PASSWORD),
    ))
    db.commit()
    headers = {
        "Authorization":
            f"Bearer {_login(client, email='intruder@example.com').json()['access_token']}"
    }

    response = client.get(f"/api/v1/clients/{account.id}/access-log", headers=headers)

    assert response.status_code == 403
