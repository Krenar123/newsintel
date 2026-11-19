"""An alert the client cannot see is worse than an alert that does not exist.

The ownership rule beside `_alert_belongs_to_user` is careful about this:

    an operator could set up watchlist alerts for an account, see them in
    their own list, and the client would open Alerts and find nothing --
    monitored, and not told.

The same outcome arrives through a different door. One row whose stored
enum value does not parse takes the whole listing down, and what the client
sees is an empty Alerts screen that reads exactly like having none
configured. It was found by hand-writing a demo row with `alert_type` set
to "keyword" instead of "KEYWORD".
"""

import pytest
from sqlalchemy import text


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'alerts.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app, raise_server_exceptions=False) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def account(api):
    """A client account with two readable alerts of its own."""
    from config import settings
    from src.api import main
    from src.models.database import (
        Client, ClientType, SubscriptionPlan, User, UserRole,
        get_engine, get_session_factory,
    )
    from src.processing.alerts import Alert, AlertType, AlertChannel

    session = get_session_factory(get_engine(settings.database_url))()
    try:
        record = Client(
            name="Watched account",
            email="watched@example.com",
            client_type=ClientType.POLITICAL_FIGURE,
            plan=SubscriptionPlan.PRO,
            country_code="mk",
        )
        session.add(record)
        session.flush()
        session.add(User(
            email="watched.user@example.com",
            name="Watched",
            password_hash=main._hash_password("Str0ng-Passw0rd!"),
            role=UserRole.CLIENT,
            client_id=record.id,
        ))
        for name in ("Attack on the principal", "Resignation language"):
            session.add(Alert(
                name=name,
                user_email="watched.user@example.com",
                alert_type=AlertType.KEYWORD,
                channel=AlertChannel.IN_APP,
                criteria={"keywords": ["оставка"]},
                country_code="mk",
            ))
        session.commit()
        return record.id
    finally:
        session.close()


def _list_alerts(api):
    login = api.post("/api/v1/auth/login", json={
        "email": "watched.user@example.com", "password": "Str0ng-Passw0rd!",
    })
    assert login.status_code == 200, login.text
    return api.get(
        "/api/v1/alerts",
        headers={"Authorization": f"Bearer {login.json()['access_token']}"},
    )


def _break_one_row(api):
    """Write a row the ORM cannot read back, the way a hand-edit would."""
    from config import settings
    from src.models.database import get_engine

    engine = get_engine(settings.database_url)
    with engine.begin() as connection:
        connection.execute(text(
            "insert into alerts (name, user_email, alert_type, channel,"
            " criteria, channel_config, is_active, country_code,"
            " cooldown_minutes, total_triggers, created_at)"
            " values ('Unreadable', 'watched.user@example.com', 'keyword',"
            " 'in_app', '{}', '{}', 1, 'mk', 60, 0, datetime('now'))"
        ))


def test_the_client_sees_their_alerts(api, account):
    response = _list_alerts(api)
    assert response.status_code == 200, response.text
    assert {alert["name"] for alert in response.json()} == {
        "Attack on the principal", "Resignation language",
    }


def test_one_unreadable_row_does_not_empty_the_list(api, account):
    """The defect. Two good rows must survive one bad one.

    Returning an empty list here is the worst available answer: it is
    indistinguishable from having no alerts configured, so the client is
    told nothing is being watched while it is.
    """
    _break_one_row(api)
    response = _list_alerts(api)

    assert response.status_code == 200, response.text
    names = {alert["name"] for alert in response.json()}
    assert "Attack on the principal" in names
    assert "Resignation language" in names


# --------------------------------------------------------------------------
# The other half, in the browser
#
# The API returning 500 is only how the failure starts. What made it silent
# is that the Alerts view had two states where it needed three: it rendered
# `alerts.data ?? []`, so a request that failed looked exactly like an
# account with nothing configured. The 500 arrived without CORS headers, the
# fetch failed outright, and the screen said "No alerts configured yet."
# --------------------------------------------------------------------------

import pathlib
import re

APP = pathlib.Path(__file__).resolve().parents[1] / "frontend" / "src" / "App.tsx"


def _alerts_view() -> str:
    source = APP.read_text(encoding="utf-8")
    start = source.index('title="Alert Rules"')
    return source[start:start + 2000]


def test_a_failed_load_is_not_rendered_as_an_empty_account():
    """Checked on the list body alone.

    The pill above it also reads `alerts.isError`, so a check over the whole
    view passes even with the failure branch deleted from the list -- which
    is exactly the mutation this is here to catch.
    """
    view = _alerts_view()
    body = view[view.index("alert-list"):]
    assert "alerts.isError" in body, (
        "the alert list must distinguish a failed request from an empty one"
    )
    assert body.index("alerts.isError") < body.index("No alerts configured yet"), (
        "the failure branch has to come first, or the empty state swallows it"
    )


def test_the_active_count_does_not_report_zero_when_nothing_loaded():
    """Counting a failure as zero tells the same lie in miniature."""
    view = _alerts_view()
    pill = view[:view.index("alert-list")]
    assert "alerts.isError" in pill, (
        "the active-alerts pill must not render a count from data that failed to load"
    )


def test_the_endpoint_reads_rows_one_at_a_time():
    """The fix has to survive someone 'simplifying' it back to query.all()."""
    main = (pathlib.Path(__file__).resolve().parents[1]
            / "src" / "api" / "main.py").read_text(encoding="utf-8")
    start = main.index("def _readable_alerts")
    body = main[start:start + 1600]
    assert "db.get(Alert, alert_id)" in body
    assert "unreadable.append" in body
    listing = main[main.index('@app.get("/api/v1/alerts")'):][:1200]
    assert "_readable_alerts(db)" in listing
    assert not re.search(r"\bquery\.all\(\)", listing), (
        "loading every alert in one go is what one bad row takes down"
    )
