"""Telling a working API apart from a process that is merely running.

/health returned {"status": "ok"} without ever touching the database,
and the container healthcheck polled exactly that. With Postgres
unreachable or the pool exhausted the API still answered 200, the
orchestrator saw a healthy container, and every real request failed.
The one signal operations had was wired to an endpoint that could not
fail.
"""

import pytest


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'ready.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


def test_liveness_says_what_it_does_not_check(api):
    """It must keep answering while a dependency is down: restarting the
    API does not repair a database."""
    body = api.get("/health").json()

    assert body["status"] == "ok"
    assert body["checks"] == "none"


def test_readiness_passes_against_a_working_database(api):
    response = api.get("/health/ready")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"]["database"]["ok"] is True
    assert body["checks"]["schema"]["ok"] is True


def test_readiness_fails_when_the_database_is_unreachable(api, monkeypatch):
    """The case the old check could not see."""
    from src.api import main

    class DeadSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("connection refused to db:5432 as user newsintel")

    main.app.dependency_overrides[main.get_db] = lambda: DeadSession()
    try:
        response = api.get("/health/ready")
    finally:
        main.app.dependency_overrides.pop(main.get_db, None)

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"
    assert response.json()["checks"]["database"]["ok"] is False


def test_an_unreachable_database_does_not_leak_why(api):
    """Readiness is unauthenticated because an orchestrator has no
    token, and a driver error can carry the host, the user and the
    connection string."""
    from src.api import main

    class DeadSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("connection refused to db:5432 as user newsintel")

    main.app.dependency_overrides[main.get_db] = lambda: DeadSession()
    try:
        body = api.get("/health/ready").text
    finally:
        main.app.dependency_overrides.pop(main.get_db, None)

    assert "db:5432" not in body
    assert "newsintel" not in body
    assert "Database is not reachable." in body


def test_readiness_fails_when_the_schema_is_missing(api, tmp_path):
    """A container pointed at an empty database is running, not ready."""
    import sqlalchemy

    from src.api import main

    empty = tmp_path / "empty.db"
    engine = sqlalchemy.create_engine(f"sqlite:///{empty}")
    session = sqlalchemy.orm.sessionmaker(bind=engine)()

    main.app.dependency_overrides[main.get_db] = lambda: session
    try:
        response = api.get("/health/ready")
    finally:
        main.app.dependency_overrides.pop(main.get_db, None)
        session.close()

    assert response.status_code == 503
    assert response.json()["checks"]["schema"]["ok"] is False
    assert "Run migrations" in response.json()["checks"]["schema"]["detail"]


def test_liveness_still_answers_while_readiness_fails(api):
    """The distinction that stops a restart loop against a down
    database."""
    from src.api import main

    class DeadSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("down")

    main.app.dependency_overrides[main.get_db] = lambda: DeadSession()
    try:
        assert api.get("/health").status_code == 200
        assert api.get("/health/ready").status_code == 503
    finally:
        main.app.dependency_overrides.pop(main.get_db, None)


def test_readiness_needs_no_token(api):
    """An orchestrator has none."""
    assert api.get("/health/ready").status_code in (200, 503)
