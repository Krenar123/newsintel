"""Login throttling must hold across workers and restarts, not per process."""

import datetime

import pytest
from fastapi.testclient import TestClient

from config import settings
from src.api import main
from src.models.database import LoginAttempt, User, UserRole

PASSWORD = "Str0ng-Passw0rd!"
EMAIL = "throttle@example.com"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    database_url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'test.db'}"
    original = settings.database_url
    settings.database_url = database_url
    with TestClient(main.app) as test_client:
        session = main.SessionFactory()
        session.add(User(
            email=EMAIL,
            name="Throttle User",
            password_hash=main._hash_password(PASSWORD),
            role=UserRole.ADMIN,
        ))
        session.commit()
        session.close()
        yield test_client
    settings.database_url = original


@pytest.fixture(autouse=True)
def clean_attempts(client):
    session = main.SessionFactory()
    session.query(LoginAttempt).delete()
    session.commit()
    session.close()


def _attempt(client, password):
    return client.post("/api/v1/auth/login", json={"email": EMAIL, "password": password})


def test_failures_are_recorded_in_the_database(client):
    _attempt(client, "wrong")
    session = main.SessionFactory()
    try:
        assert session.query(LoginAttempt).count() == 1
    finally:
        session.close()


def test_repeated_failures_are_throttled(client):
    for _ in range(settings.login_max_attempts):
        assert _attempt(client, "wrong").status_code == 401
    blocked = _attempt(client, "wrong")
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_throttling_survives_a_restart(client):
    """Rows outlive the process, where an in-memory counter would not."""
    session = main.SessionFactory()
    try:
        now = datetime.datetime.utcnow()
        for _ in range(settings.login_max_attempts):
            session.add(LoginAttempt(attempt_key="testclient:" + EMAIL, attempted_at=now))
        session.commit()
    finally:
        session.close()
    assert _attempt(client, PASSWORD).status_code == 429


def test_attempts_outside_the_window_do_not_count(client):
    session = main.SessionFactory()
    try:
        stale = datetime.datetime.utcnow() - datetime.timedelta(
            minutes=settings.login_window_minutes + 5
        )
        for _ in range(settings.login_max_attempts * 2):
            session.add(LoginAttempt(attempt_key="testclient:" + EMAIL, attempted_at=stale))
        session.commit()
    finally:
        session.close()
    assert _attempt(client, PASSWORD).status_code == 200


def test_a_successful_login_clears_the_record(client):
    _attempt(client, "wrong")
    assert _attempt(client, PASSWORD).status_code == 200
    session = main.SessionFactory()
    try:
        assert session.query(LoginAttempt).count() == 0
    finally:
        session.close()


def test_expired_rows_are_pruned_when_a_failure_is_recorded(client):
    session = main.SessionFactory()
    try:
        session.add(LoginAttempt(
            attempt_key="someone-else",
            attempted_at=datetime.datetime.utcnow() - datetime.timedelta(days=2),
        ))
        session.commit()
    finally:
        session.close()
    _attempt(client, "wrong")
    session = main.SessionFactory()
    try:
        keys = {row.attempt_key for row in session.query(LoginAttempt).all()}
        assert "someone-else" not in keys
    finally:
        session.close()
