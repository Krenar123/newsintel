# -*- coding: utf-8 -*-
"""The second factor can be enrolled without a terminal.

The control itself shipped on 28 November 2026 and is guarded in
tests/test_two_factor.py: who must carry one, what a locked session
can reach, that a wrong code does not confirm. All of that was true
and none of it was reachable.

Walked on 30 November with the product's own defaults
(`REQUIRE_SECOND_FACTOR_FOR_STAFF=true`,
`REQUIRE_SECOND_FACTOR_FOR_PLANS=political_defense,campaign`), an
administrator and a Defence client's press officer met the same
thing: sign in, `second_factor_setup_required: true`, and 403 on
every page. `docs/OWNER_ACTIONS.md` 6e gave a `curl` to run, which is
a reasonable instruction for whoever deployed the product and not for
a politician's press officer on the first morning.

What was missing was a page, and three things it needs: a square to
scan, the flag that says to show it, and a code box at sign-in
afterwards. These guard those.
"""

import datetime
import re

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main, totp
from src.api.qrcode_svg import QUIET_ZONE, svg
from src.models.database import (
    Client,
    ClientType,
    SubscriptionPlan,
    User,
    UserRole,
)

PASSWORD = "Str0ng-Passw0rd!"
URI = "otpauth://totp/NewsIntel:press@example.test?secret=JBSWY3DPEHPK3PXP&issuer=NewsIntel"


@pytest.fixture
def api(tmp_path, monkeypatch):
    """The product's own defaults, not the suite's.

    conftest turns the second factor off for the whole run, because
    sixty-odd tests log in as staff and would otherwise be tests about
    TOTP. This file is about what happens when it is on.
    """
    monkeypatch.setattr(main.settings, "require_second_factor_for_staff", True)
    monkeypatch.setattr(
        main.settings, "require_second_factor_for_plans",
        "political_defense,campaign",
    )
    url = f"sqlite:///{tmp_path / 'enrol.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture
def press_officer(api):
    """A Defence client's user: the person this screen is for."""
    session = main.SessionFactory()
    try:
        record = Client(
            name="Defended Party", email="party@enrol.test",
            client_type=ClientType.POLITICAL_PARTY,
            plan=SubscriptionPlan.POLITICAL_DEFENSE,
            country_code="mk", language="mk",
            identity_verified_at=datetime.datetime(2026, 11, 1),
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="press@enrol.test", name="Press Officer",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.CLIENT, client_id=record.id,
        ))
        session.commit()
        return record.id
    finally:
        session.close()


def sign_in(api, email="press@enrol.test", code=None):
    payload = {"email": email, "password": PASSWORD}
    if code:
        payload["totp_code"] = code
    return api.post("/api/v1/auth/login", json=payload)


# -- The flag the screen is switched on by ----------------------------

def test_the_login_answer_says_a_factor_is_owed(api, press_officer):
    """The server has always sent this. Nothing read it, so the
    account walked into a product that refused every page."""
    answer = sign_in(api).json()

    assert answer["second_factor_setup_required"] is True


def test_it_stops_being_owed_once_enrolled(api, press_officer):
    token = sign_in(api).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    secret = api.post("/api/v1/auth/2fa/setup", headers=headers).json()["secret"]
    api.post(
        "/api/v1/auth/2fa/confirm", headers=headers,
        json={"code": totp.code_now(secret)},
    )

    answer = sign_in(api, code=totp.code_now(secret)).json()

    assert answer["second_factor_setup_required"] is False


# -- The square ------------------------------------------------------

def test_the_setup_answer_carries_a_square_to_scan(api, press_officer):
    token = sign_in(api).json()["access_token"]

    setup = api.post(
        "/api/v1/auth/2fa/setup",
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    assert setup["qr_svg"].startswith("<svg")
    assert setup["provisioning_uri"].startswith("otpauth://totp/")
    assert setup["secret"] in setup["provisioning_uri"]


def test_the_square_is_an_svg_a_browser_will_draw():
    drawn = svg(URI)

    assert drawn.startswith("<svg") and drawn.endswith("</svg>")
    assert 'xmlns="http://www.w3.org/2000/svg"' in drawn
    assert "viewBox=" in drawn
    # One path, not one rect per module: reportlab's own renderer
    # emits the latter and costs 60 KB for a string this long.
    assert drawn.count("<path") == 1
    assert len(drawn) < 20_000, len(drawn)


def test_the_square_has_the_quiet_zone_a_scanner_needs():
    """Four modules of white, per the spec. A scanner held over a page
    with less is unreliable, and the failure looks like a bad camera.

    Four, written out. Comparing against `QUIET_ZONE` made the
    assertion `>= 0` the moment the constant was set to zero, so the
    guard agreed with whatever the code happened to say -- which is
    the one thing a guard must not do.
    """
    drawn = svg(URI)
    side = int(re.search(r'viewBox="0 0 (\d+)', drawn).group(1))
    bare = svg(URI, quiet_zone=0)
    modules = int(re.search(r'viewBox="0 0 (\d+)', bare).group(1))

    starts = [int(x) for x in re.findall(r"M(\d+) \d+", drawn)]
    assert starts, "no modules drawn at all"
    assert min(starts) >= 4, "nothing may be drawn inside the margin"
    assert side == modules + 8, (
        f"the margin is {(side - modules) / 2} modules, not 4"
    )
    assert QUIET_ZONE == 4, "the default margin stopped being the spec's"


def test_two_secrets_do_not_draw_the_same_square():
    """A constant square would scan, enrol the wrong secret, and fail
    at the first code -- with nothing on screen to say why."""
    one = svg(URI)
    other = svg(URI.replace("JBSWY3DPEHPK3PXP", "KRSXG5BAMZXXEIDB"))

    assert one != other


def test_the_square_is_the_same_for_the_same_secret():
    assert svg(URI) == svg(URI)


# -- Signing in afterwards -------------------------------------------

def test_the_server_asks_for_the_code_in_words_the_screen_can_match(
    api, press_officer,
):
    """The login screen shows its code box when it sees this sentence.
    If the wording changes, the box stops appearing and the account
    cannot sign in at all -- so the wording is the contract."""
    token = sign_in(api).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    secret = api.post("/api/v1/auth/2fa/setup", headers=headers).json()["secret"]
    api.post(
        "/api/v1/auth/2fa/confirm", headers=headers,
        json={"code": totp.code_now(secret)},
    )

    refused = sign_in(api)

    assert refused.status_code == 401
    assert "two-factor code required" in refused.json()["detail"].lower()


def test_the_refusal_a_locked_session_gets_is_the_one_the_app_matches(
    api, press_officer,
):
    """`request` in frontend/src/api.ts routes a reload mid-enrolment
    back to the enrolment screen by matching this phrase on a 403."""
    token = sign_in(api).json()["access_token"]

    refused = api.get(
        f"/api/v1/clients/{press_officer}/dashboard",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert refused.status_code == 403
    assert "needs a second factor" in refused.json()["detail"]


# -- The screen is actually wired to all of it ------------------------

def test_the_app_has_a_screen_that_calls_the_enrolment_routes():
    """The gap this file exists for. Every assertion above passed on
    30 November with no page in the product calling any of it.

    A wiring check, and it says so: it reads the source rather than
    driving a browser, because this suite has no renderer. The
    behaviour -- sign in, scan, confirm, land on the dashboard -- is
    `frontend/tests/e2e/second-factor.spec.ts`, which needs a running
    API and is not part of `pytest`.

    The assertions are deliberately narrow. A first version asked
    only whether certain strings appeared anywhere under
    `frontend/src`, and survived deleting the screen's import and
    the branch that shows it: the words were still there, in the type
    declaration and in the JSX of a component nothing rendered.
    """
    import pathlib

    frontend = pathlib.Path(__file__).resolve().parents[1] / "frontend/src"
    sources = {path.name: path.read_text(encoding="utf-8")
               for path in frontend.rglob("*.ts*")}
    app = sources.get("App.tsx", "")
    client = sources.get("api.ts", "")
    screen = sources.get("secondFactor.tsx", "")

    assert screen, "there is no enrolment screen"
    for call in ("startSecondFactor", "confirmSecondFactor"):
        assert call in client, f"api.ts does not call {call}"
        assert call in screen, f"the screen does not use {call}"
    for route in ("auth/2fa/setup", "auth/2fa/confirm"):
        assert route in client, f"nothing in the app calls {route}"
    assert "qr_svg" in screen, "the screen never draws the square"

    # Imported, so the component is really in this bundle...
    assert re.search(
        r'import\s*\{[^}]*SecondFactorSetup[^}]*\}\s*from\s*"\./secondFactor"', app,
    ), "App does not import the enrolment screen"
    # ...rendered...
    assert "<SecondFactorSetup" in app, "App never renders the enrolment screen"
    # ...and reached by reading the flag, not by some other route.
    assert re.search(
        r"if\s*\(\s*result\.second_factor_setup_required\s*\)", app,
    ), "App never branches on second_factor_setup_required"
