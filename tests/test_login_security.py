from types import SimpleNamespace

import pytest

from src.api.main import (
    _clear_login_failures,
    _login_attempt_key,
    _login_retry_after,
    _record_login_failure,
)
from src.models.database import create_all_tables, get_engine, get_session_factory


@pytest.fixture
def db(tmp_path):
    """Throttling state lives in the database, so these helpers need a session."""
    engine = get_engine(f"sqlite:///{tmp_path / 'throttle.db'}")
    create_all_tables(engine)
    session = get_session_factory(engine)()
    try:
        yield session
    finally:
        session.close()


def test_login_attempt_key_separates_email_and_ip():
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))

    assert _login_attempt_key(request, " USER@example.com ") == (
        "127.0.0.1:user@example.com"
    )


def test_failed_login_is_temporarily_throttled(db, monkeypatch):
    key = "test-ip:test-rate-limit@example.com"
    monkeypatch.setattr("src.api.main.settings.login_max_attempts", 2)
    monkeypatch.setattr("src.api.main.settings.login_window_minutes", 15)
    _clear_login_failures(db, key)

    _record_login_failure(db, key)
    assert _login_retry_after(db, key) == 0
    _record_login_failure(db, key)
    assert _login_retry_after(db, key) > 0

    _clear_login_failures(db, key)
    assert _login_retry_after(db, key) == 0


def test_throttling_is_scoped_to_one_key(db, monkeypatch):
    """One attacker must not lock out every other account."""
    monkeypatch.setattr("src.api.main.settings.login_max_attempts", 2)
    monkeypatch.setattr("src.api.main.settings.login_window_minutes", 15)
    for _ in range(3):
        _record_login_failure(db, "attacker:victim@example.com")

    assert _login_retry_after(db, "attacker:victim@example.com") > 0
    assert _login_retry_after(db, "someone-else:other@example.com") == 0
