"""A refusal is a fact about the request, not a hiccup.

The dashboard asks role-scoped endpoints that answer 400 for a client
they do not apply to -- the agency triage desk, the journalist's
verification desk. Those were being retried, so every refusal cost two
calls and logged two console errors, and a 401 was special-cased by
class while every other permanent failure was not.

Errors carry their status now, and only server faults and dropped
connections are worth asking twice.
"""

import pathlib
import re

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src"
API = SRC / "api.ts"
MAIN = SRC / "main.tsx"


@pytest.fixture(scope="module")
def api_source() -> str:
    return API.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def main_source() -> str:
    return MAIN.read_text(encoding="utf-8")


def test_a_refused_response_carries_its_status(api_source):
    assert re.search(r"export class ApiError extends Error \{", api_source)
    assert re.search(r"readonly status: number;", api_source)


def test_the_session_error_is_still_an_api_error(api_source):
    """Existing `instanceof UnauthorizedError` checks must keep working,
    and the retry rule has to see a status on it too."""
    assert "export class UnauthorizedError extends ApiError" in api_source


def test_request_throws_nothing_the_retry_rule_cannot_read(api_source):
    """A bare Error here has no status, so it would be retried as though
    the server had faulted."""
    body = api_source[api_source.index("async function request<T>("):]
    body = body[: body.index("\nasync function post<T>(")]

    throws = re.findall(r"throw new (\w+)", body)

    assert throws, "the request helper stopped throwing; this guard has gone blind"
    assert set(throws) <= {"ApiError", "UnauthorizedError"}, throws


def test_only_server_faults_are_retried(main_source):
    rule = re.search(r"\n\s*retry:(.*?)\n\s*staleTime", main_source, re.S)

    assert rule, "the retry rule moved or lost its neighbour; check it still refuses 4xx"
    assert "ApiError" in rule.group(1)
    assert "status < 500" in rule.group(1)


@pytest.mark.parametrize("status,retried", [
    (400, False), (401, False), (403, False), (404, False),
    (500, True), (503, True),
])
def test_the_rule_as_written_splits_the_statuses(status, retried):
    """The predicate from main.tsx, in Python, against each status a
    role-scoped endpoint can answer with."""
    def retry(failure_count: int, status: int | None) -> bool:
        is_client_error = status is not None and status < 500
        return not is_client_error and failure_count < 1

    assert retry(0, status) is retried


def test_a_dropped_connection_is_still_worth_one_more_try():
    def retry(failure_count: int, status: int | None) -> bool:
        is_client_error = status is not None and status < 500
        return not is_client_error and failure_count < 1

    assert retry(0, None) is True
    assert retry(1, None) is False
