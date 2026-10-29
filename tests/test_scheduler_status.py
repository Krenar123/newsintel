"""The API shares a data volume with the scheduler but not its pid namespace."""

import datetime
import json
import socket

import pytest

from config import settings
from src.clock import utc_now
from src.api import main


OTHER_HOST = "scheduler-container"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Point the scheduler's pid and heartbeat files at a temporary volume."""
    monkeypatch.setattr(settings, "base_dir", tmp_path)
    directory = tmp_path / "data"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _write_heartbeat(data_dir, host, minutes_ago=0, interval=None):
    seen = utc_now() - datetime.timedelta(minutes=minutes_ago)
    payload = {"status": "idle", "updated_at": seen.isoformat(), "pid": 4242}
    if host is not None:
        payload["host"] = host
    if interval is not None:
        payload["interval_minutes"] = interval
    (data_dir / "scheduler_heartbeat.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_a_pid_from_another_host_is_not_treated_as_ours(data_dir):
    _write_heartbeat(data_dir, OTHER_HOST)
    assert main._scheduler_runs_here(main._read_scheduler_heartbeat()) is False


def test_our_own_host_is_manageable(data_dir):
    _write_heartbeat(data_dir, socket.gethostname())
    assert main._scheduler_runs_here(main._read_scheduler_heartbeat()) is True


def test_a_heartbeat_without_a_host_is_assumed_local(data_dir):
    """Heartbeats written before the host was recorded still work locally."""
    _write_heartbeat(data_dir, None)
    assert main._scheduler_runs_here(main._read_scheduler_heartbeat()) is True


def test_a_foreign_pid_is_never_reported_as_running(data_dir, monkeypatch):
    """os.kill would check this pid in our own namespace, where it is someone else."""
    _write_heartbeat(data_dir, OTHER_HOST)
    (data_dir / "scheduler.pid").write_text("1", encoding="utf-8")
    monkeypatch.setattr(main, "_process_running", lambda pid: True)
    status = main._scheduler_process_status()
    assert status["running"] is False
    assert status["managed_here"] is False
    assert status["host"] == OTHER_HOST


def test_a_foreign_pid_file_is_left_alone(data_dir, monkeypatch):
    """Deleting it would discard the other host's own record."""
    _write_heartbeat(data_dir, OTHER_HOST)
    pid_file = data_dir / "scheduler.pid"
    pid_file.write_text("1", encoding="utf-8")
    monkeypatch.setattr(main, "_process_running", lambda pid: False)
    main._scheduler_process_status()
    assert pid_file.exists()


def test_a_local_pid_is_reported_normally(data_dir, monkeypatch):
    _write_heartbeat(data_dir, socket.gethostname())
    (data_dir / "scheduler.pid").write_text("4242", encoding="utf-8")
    monkeypatch.setattr(main, "_process_running", lambda pid: True)
    status = main._scheduler_process_status()
    assert status["running"] is True
    assert status["managed_here"] is True


def test_control_is_refused_in_production(data_dir, monkeypatch):
    """A dedicated scheduler service owns the lifecycle there."""
    _write_heartbeat(data_dir, socket.gethostname())
    monkeypatch.setattr(main, "_IS_PRODUCTION", True)
    assert "container manager" in (main._scheduler_control_error() or "")


def test_control_is_refused_for_another_host(data_dir, monkeypatch):
    _write_heartbeat(data_dir, OTHER_HOST)
    monkeypatch.setattr(main, "_IS_PRODUCTION", False)
    assert OTHER_HOST in (main._scheduler_control_error() or "")


def test_control_is_allowed_locally_outside_production(data_dir, monkeypatch):
    _write_heartbeat(data_dir, socket.gethostname())
    monkeypatch.setattr(main, "_IS_PRODUCTION", False)
    assert main._scheduler_control_error() is None


def test_staleness_uses_the_interval_the_scheduler_reported(data_dir):
    """This process may not share the scheduler's INGESTION_INTERVAL_MINUTES."""
    _write_heartbeat(data_dir, socket.gethostname(), minutes_ago=50, interval=60)
    assert main._scheduler_heartbeat_status()["healthy"] is True


def test_a_genuinely_stale_heartbeat_is_unhealthy(data_dir):
    _write_heartbeat(data_dir, socket.gethostname(), minutes_ago=200, interval=60)
    assert main._scheduler_heartbeat_status()["healthy"] is False
