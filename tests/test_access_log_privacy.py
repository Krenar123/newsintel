"""The request log must not record who was searched for.

Uvicorn's access line carries the raw query string, so every search in
a reputation-defence product wrote a named private individual and an
allegation into a file that ships wherever container logs ship:

    "GET /api/v1/articles?q=Hristijan+Mickoski+corruption" 200 OK

The rest of the product is careful about who may see what. This was
not covered by any of it.
"""

import json

import pytest
import structlog


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    from fastapi.testclient import TestClient
    from config import settings
    from src.api import main

    url = f"sqlite:///{tmp_path_factory.mktemp('db') / 'access.db'}"
    original = settings.database_url
    settings.database_url = url
    with TestClient(main.app) as client:
        yield client
    settings.database_url = original


@pytest.fixture
def captured():
    """Everything the access logger emits during one test."""
    capture = structlog.testing.LogCapture()
    structlog.configure(
        processors=[structlog.contextvars.merge_contextvars, capture],
        wrapper_class=structlog.make_filtering_bound_logger(0),
        context_class=dict,
        cache_logger_on_first_use=False,
    )
    yield capture.entries
    from config import settings
    from src.logging_config import configure_logging

    configure_logging(settings.log_level)


def request_lines(entries):
    return [item for item in entries if item.get("event") == "request"]


SENSITIVE = "Hristijan Mickoski corruption"


def test_a_search_term_never_reaches_the_log(api, captured):
    api.get("/api/v1/articles", params={"q": SENSITIVE})

    blob = json.dumps(captured, default=str)
    assert "Mickoski" not in blob, blob
    assert "corruption" not in blob


def test_the_parameter_name_is_kept_because_it_is_not_the_secret(api, captured):
    api.get("/api/v1/articles", params={"q": SENSITIVE, "limit": 5})

    line = request_lines(captured)[-1]
    assert line["query_params"] == ["limit", "q"]


def test_the_route_template_is_logged_not_the_filled_path(api, captured):
    """An id in the path is harmless, but the template also guarantees a
    search term can never arrive through the path."""
    api.get("/api/v1/clients/42/dashboard")

    line = request_lines(captured)[-1]
    assert line["route"] == "/api/v1/clients/{client_id}/dashboard"
    assert "42" not in line["route"]


def test_the_log_keeps_what_operations_actually_needs(api, captured):
    api.get("/health")

    line = request_lines(captured)[-1]
    assert line["method"] == "GET"
    assert line["status"] == 200
    assert isinstance(line["duration_ms"], float)
    assert line["slow"] is False


def test_a_request_id_is_issued_and_returned(api, captured):
    response = api.get("/health")

    assert response.headers["x-request-id"]
    assert request_lines(captured)[-1]["request_id"] == response.headers["x-request-id"]


def test_a_supplied_request_id_is_honoured(api, captured):
    """So a log line can be tied to a trace that started upstream."""
    response = api.get("/health", headers={"x-request-id": "abc123"})

    assert response.headers["x-request-id"] == "abc123"
    assert request_lines(captured)[-1]["request_id"] == "abc123"


def test_a_failing_request_is_still_logged(api, captured):
    api.get("/api/v1/clients/999999/dashboard")

    line = request_lines(captured)[-1]
    assert line["status"] in (401, 403, 404)


def test_an_unmatched_path_falls_back_without_crashing(api, captured):
    api.get("/api/v1/does-not-exist")

    line = request_lines(captured)[-1]
    assert line["route"] == "/api/v1/does-not-exist"
    assert line["status"] == 404


def test_no_authorization_header_is_recorded(api, captured):
    api.get("/api/v1/articles", headers={"Authorization": "Bearer super-secret-token"})

    assert "super-secret-token" not in json.dumps(captured, default=str)


def test_a_posted_body_is_not_recorded(api, captured):
    api.post("/api/v1/auth/login", json={
        "email": "someone@example.com", "password": "hunter2",
    })

    blob = json.dumps(captured, default=str)
    assert "hunter2" not in blob
    assert "someone@example.com" not in blob


def test_a_client_id_in_the_path_is_not_logged_either(api, captured):
    """The template drops path parameters, so the line does not name
    which client was being read.

    Asserted on the route field rather than the whole blob: a random
    request id or a duration will contain any two digits you look for.
    """
    api.get("/api/v1/clients/4242/dashboard")

    line = request_lines(captured)[-1]
    assert "4242" not in line["route"]
    assert line["route"] == "/api/v1/clients/{client_id}/dashboard"


class TestUnhandledErrors:
    """A failure the caller cannot quote back is a failure nobody can
    trace. Starlette's default 500 is a bare string with none of our
    headers: the log had a request id and the person reporting the
    problem had nothing."""

    @pytest.fixture
    def failing(self, api):
        """Make one route raise, without touching production code.

        A separate client because TestClient re-raises server exceptions
        by default; here the whole point is the response the caller
        actually receives.
        """
        from fastapi.testclient import TestClient
        from src.api import main

        def boom():
            raise RuntimeError("connection to db:5432 failed for user newsintel")

        main.app.dependency_overrides[main.get_db] = boom
        try:
            with TestClient(main.app, raise_server_exceptions=False) as client:
                yield client
        finally:
            main.app.dependency_overrides.pop(main.get_db, None)

    def test_the_response_carries_an_id_that_is_in_the_log(self, failing, captured):
        response = failing.get("/api/v1/entities", params={"limit": 5})

        assert response.status_code == 500
        request_id = response.json()["request_id"]
        assert response.headers["x-request-id"] == request_id
        assert any(item.get("request_id") == request_id for item in captured)

    def test_the_body_does_not_explain_the_failure(self, failing):
        """The exception text can carry a query, a row or a connection
        string."""
        body = failing.get("/api/v1/entities", params={"limit": 5}).text

        assert "db:5432" not in body
        assert "newsintel" not in body
        assert body_detail(body) == "Internal server error."

    def test_the_failure_is_logged_with_its_reason(self, failing, captured):
        failing.get("/api/v1/entities", params={"limit": 5})

        events = [item["event"] for item in captured]
        assert "unhandled_exception" in events

    def test_a_search_term_still_does_not_reach_the_log_on_failure(self, failing, captured):
        failing.get("/api/v1/articles", params={"q": SENSITIVE})

        assert "Mickoski" not in json.dumps(captured, default=str)


def body_detail(body: str) -> str:
    return json.loads(body)["detail"]
