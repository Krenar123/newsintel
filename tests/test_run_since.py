"""Starting a cycle from the dashboard used to end the conversation.

The endpoint spawns a detached process and returns immediately, so the
operator was told "started" and then told nothing at all -- not that it
finished, not that it failed, not how much it brought in. They had to
reload and guess. This is the other half of the answer.
"""

import datetime

import pytest

from src.clock import utc_now
from src.models.database import (
    IngestionRun,
    User,
    UserRole,
    create_all_tables,
    get_engine,
    get_session_factory,
)


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'run_since.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture(scope="module")
def token(api):
    from src.api import main

    session = main.SessionFactory()
    try:
        session.add(User(
            email="ops@example.com",
            name="Ops",
            password_hash=main._hash_password("Str0ng-Passw0rd!"),
            role=UserRole.ADMIN,
        ))
        session.commit()
    finally:
        session.close()
    login = api.post("/api/v1/auth/login", json={
        "email": "ops@example.com", "password": "Str0ng-Passw0rd!",
    })
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


@pytest.fixture
def runs():
    from src.api import main

    session = main.SessionFactory()
    try:
        session.query(IngestionRun).delete()
        session.commit()
        yield session
    finally:
        session.query(IngestionRun).delete()
        session.commit()
        session.close()


def add_run(session, started_at, **fields):
    run = IngestionRun(
        country_code="mk",
        run_type=fields.pop("run_type", "scheduled_ingest"),
        status=fields.pop("status", "running"),
        started_at=started_at,
        **fields,
    )
    session.add(run)
    session.commit()
    return run


def get(api, token, since):
    return api.get(
        f"/api/v1/admin/ingestion/run-since?country_code=mk&since={since.isoformat()}",
        headers={"Authorization": f"Bearer {token}"},
    )


def test_nothing_has_started_yet_is_not_an_error(api, token, runs):
    """The process takes a moment to reach its first write. That is the
    normal first answer, not a failure."""
    response = get(api, token, utc_now())

    assert response.status_code == 200
    assert response.json()["state"] == "pending"
    assert response.json()["run"] is None


def test_a_run_from_before_the_click_is_not_mine(api, token, runs):
    """Reporting the previous cycle as the one just started is worse than
    saying nothing: it invents a result."""
    since = utc_now()
    add_run(runs, since - datetime.timedelta(minutes=5), status="completed", total_new=9)

    assert get(api, token, since).json()["state"] == "pending"


def test_a_run_in_flight_is_reported_as_running(api, token, runs):
    since = utc_now()
    add_run(runs, since + datetime.timedelta(seconds=2), status="running")

    body = get(api, token, since).json()

    assert body["state"] == "running"
    assert body["run"]["status"] == "running"


def test_a_finished_run_carries_what_it_brought_in(api, token, runs):
    since = utc_now()
    started = since + datetime.timedelta(seconds=1)
    add_run(
        runs, started,
        status="completed",
        finished_at=started + datetime.timedelta(seconds=95),
        total_sources=29, total_raw=400, total_new=14,
        total_duplicate=200, total_duplicate_fuzzy=3, total_error=1,
    )

    body = get(api, token, since).json()

    assert body["state"] == "finished"
    assert body["run"]["total_new"] == 14
    # Exact and fuzzy duplicates are one number to an operator.
    assert body["run"]["total_duplicate"] == 203
    assert body["run"]["total_error"] == 1
    assert body["run"]["elapsed_seconds"] == 95


def test_a_failed_run_is_finished_too(api, token, runs):
    """"Finished" means stop waiting, not "went well". The caller reads
    status to know which it was."""
    since = utc_now()
    started = since + datetime.timedelta(seconds=1)
    add_run(runs, started, status="failed", finished_at=started, notes="scraper crashed")

    body = get(api, token, since).json()

    assert body["state"] == "finished"
    assert body["run"]["status"] == "failed"
    assert body["run"]["notes"] == "scraper crashed"


def test_the_earliest_run_after_the_click_wins(api, token, runs):
    """Two runs can land in the window. The first one is the one the
    click produced; the later one is the next cycle."""
    since = utc_now()
    first = add_run(runs, since + datetime.timedelta(seconds=1), status="completed",
                    finished_at=since + datetime.timedelta(seconds=30))
    add_run(runs, since + datetime.timedelta(minutes=15), status="running")

    assert get(api, token, since).json()["run"]["id"] == first.id


def test_a_still_running_run_reports_elapsed_time_so_far(api, token, runs):
    since = utc_now() - datetime.timedelta(seconds=40)
    add_run(runs, since + datetime.timedelta(seconds=1), status="running")

    assert get(api, token, since).json()["run"]["elapsed_seconds"] >= 35


def test_another_country_is_not_my_run(api, token, runs):
    since = utc_now()
    run = add_run(runs, since + datetime.timedelta(seconds=1), status="completed")
    run.country_code = "al"
    runs.commit()

    assert get(api, token, since).json()["state"] == "pending"


def test_the_endpoint_needs_an_admin(api, runs):
    assert api.get(
        f"/api/v1/admin/ingestion/run-since?since={utc_now().isoformat()}"
    ).status_code in (401, 403)
