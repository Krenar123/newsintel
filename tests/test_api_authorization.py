"""Every API route must require authentication unless it is explicitly public."""

import pytest
from fastapi.routing import APIRoute

from src.api.main import (
    _authorize_report_access,
    app,
    get_current_user,
    require_admin,
    require_staff,
)
from src.models.database import Report, User, UserRole


AUTH_DEPENDENCIES = {get_current_user, require_admin, require_staff}

# Routes that are unauthenticated by design. Anything else needs a dependency.
# The schema/docs endpoints are Starlette routes rather than APIRoutes, so they
# never reach this check; they are disabled in production instead.
PUBLIC_ROUTES = {
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/logout"),  # validates the supplied token itself
    ("GET", "/health"),
    # An orchestrator polling readiness has no bearer token. The
    # response says only whether the process can serve, never why not;
    # the reason goes to the log.
    ("GET", "/health/ready"),
    # The free weekly brief. Public on purpose: a newsletter behind a
    # login does not get forwarded, and forwarding is the point
    # (docs/PRODUCT_DIRECTION.md section 5). It serves a stored row and
    # never composes one, so it is not a way for a stranger to spend
    # money on a model call, and it carries no client, no watchlist and
    # no entity that has not been approved -- all three guarded in
    # tests/test_weekly_brief.py.
    ("GET", "/api/v1/briefs/weekly"),
    # The newsletter's four routes, and all four are public for the
    # same reason: they are used by somebody who does not have an
    # account here and never will. A sign-up that needed a login would
    # have no readers, and -- this is the one that matters -- an
    # unsubscribe that needed a login would be an unsubscribe nobody
    # could reach. Leaving a mailing list has to be easier than
    # joining it.
    #
    # What makes that safe is that none of them reveals anything. The
    # sign-up answers the same sentence whatever it found, so it
    # cannot be used to ask whether a named journalist is on a
    # political newsletter's list, and the other three take an
    # unguessable token that stands for exactly one address and can do
    # exactly one thing to it. Guarded in tests/test_brief_email.py.
    ("POST", "/api/v1/briefs/weekly/subscribe"),
    ("GET", "/api/v1/briefs/weekly/confirm"),
    ("GET", "/api/v1/briefs/weekly/unsubscribe"),
    ("POST", "/api/v1/briefs/weekly/unsubscribe"),
    # Onboarding, and for the same reason as the newsletter: the person
    # walking through has no account yet, so requiring one would be
    # requiring the thing they are here to get
    # (docs/PRODUCT_DIRECTION.md section E).
    #
    # What stands in for a login is the invitation token: unguessable,
    # issued by an operator to one address, good once and for a
    # fortnight. The preview reveals nothing an attacker could not
    # already have -- the address the holder was sent the link at -- and
    # a token that is wrong, spent, revoked or expired gets the same
    # sentence, so the route cannot be used to ask which of those it is.
    # Guarded in tests/test_onboarding.py.
    ("GET", "/api/v1/onboarding/{token}"),
    ("POST", "/api/v1/onboarding/{token}"),
}


def _declares_auth(dependant) -> bool:
    """True when an auth dependency appears anywhere in the dependency tree."""
    if dependant.call in AUTH_DEPENDENCIES:
        return True
    return any(_declares_auth(child) for child in dependant.dependencies)


def _api_routes():
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            yield method, route.path, route


def test_every_route_requires_authentication():
    unprotected = [
        f"{method} {path}"
        for method, path, route in _api_routes()
        if (method, path) not in PUBLIC_ROUTES and not _declares_auth(route.dependant)
    ]
    assert not unprotected, (
        "These routes are reachable without a bearer token. Add an auth "
        "dependency, or add them to PUBLIC_ROUTES with a reason:\n  "
        + "\n  ".join(sorted(unprotected))
    )


def test_public_route_allowlist_has_no_stale_entries():
    declared = {(method, path) for method, path, _ in _api_routes()}
    stale = {entry for entry in PUBLIC_ROUTES if entry not in declared}
    assert not stale, f"PUBLIC_ROUTES lists routes that no longer exist: {sorted(stale)}"


def _user(role: UserRole, client_id=None) -> User:
    return User(email="user@example.com", role=role, client_id=client_id)


def _report(client_id=None) -> Report:
    categories_filter = {"client_id": client_id} if client_id is not None else {}
    return Report(title="Briefing", categories_filter=categories_filter)


@pytest.mark.parametrize("role", [UserRole.ADMIN, UserRole.ANALYST])
def test_staff_can_download_any_report(role):
    _authorize_report_access(_user(role), _report(client_id=7))


def test_client_can_download_own_report():
    _authorize_report_access(_user(UserRole.CLIENT, client_id=7), _report(client_id=7))


def test_client_cannot_download_another_clients_report():
    with pytest.raises(Exception) as excinfo:
        _authorize_report_access(
            _user(UserRole.CLIENT, client_id=7), _report(client_id=8)
        )
    assert excinfo.value.status_code == 403


def test_client_cannot_download_unscoped_report():
    with pytest.raises(Exception) as excinfo:
        _authorize_report_access(_user(UserRole.CLIENT, client_id=7), _report())
    assert excinfo.value.status_code == 403


def test_client_without_a_client_id_cannot_download_unscoped_report():
    with pytest.raises(Exception) as excinfo:
        _authorize_report_access(_user(UserRole.CLIENT), _report())
    assert excinfo.value.status_code == 403


# -- Client isolation ---------------------------------------------------
#
# Authentication is guarded above: every route needs a token. That says
# nothing about *whose* data the token reaches. A client-scoped route
# authenticates fine and still hands one client another client's
# watchlist if it forgets to check ownership, and in a product holding
# political intelligence about real people that is the worst failure
# available.
#
# The property held when it was last audited by hand. These keep it.

import ast
import pathlib
import re

API_SOURCE = pathlib.Path(__file__).resolve().parent.parent / "src" / "api" / "main.py"

# Helpers that establish the caller may act for this client.
CLIENT_GUARDS = ("_authorize_client_access",)

# Staff-only routes are guarded by role instead: a client never reaches
# them at all, so there is no client to scope to.
STAFF_GUARDS = ("require_admin", "require_staff")

# Helpers that look a sub-resource up *within* a client, so finding one
# of these is the ownership check.
SCOPED_LOOKUPS = (
    "_get_incident_or_404",
    "_get_chat_conversation_or_404",
    "_get_saved_briefing_or_404",
)


def _client_route_functions():
    """Every route function whose path is scoped to one client."""
    source = API_SOURCE.read_text(encoding="utf-8")
    lines = source.splitlines()
    for node in ast.parse(source).body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        paths = [
            decorator.args[0].value
            for decorator in node.decorator_list
            if isinstance(decorator, ast.Call)
            and decorator.args
            and isinstance(decorator.args[0], ast.Constant)
        ]
        scoped = [path for path in paths if "clients/{client_id}" in path]
        if scoped:
            body = "\n".join(lines[node.lineno - 1 : node.end_lineno])
            yield node.name, scoped[0], body


def test_the_audit_still_finds_the_client_routes():
    """If the routes move or are renamed this guard must fail loudly
    rather than pass by finding nothing to check."""
    found = list(_client_route_functions())

    assert len(found) >= 30, f"only found {len(found)} client routes; the guard has gone blind"


def test_every_client_scoped_route_checks_who_is_asking():
    unguarded = [
        f"{name}  {path}"
        for name, path, body in _client_route_functions()
        if not any(guard in body for guard in CLIENT_GUARDS)
        and not any(guard in body for guard in STAFF_GUARDS)
    ]

    assert not unguarded, (
        "These routes take a client_id and never check the caller may act for "
        "that client. Call _authorize_client_access, or make the route "
        "staff-only:\n  " + "\n  ".join(sorted(unguarded))
    )


def test_every_client_sub_resource_is_looked_up_within_its_client():
    """The subtler hole, and the one a route-level audit cannot see: the
    route authorizes client_id, then loads a record by its own id. Client
    A passes their own client_id with client B's incident_id and reads
    it."""
    unscoped = []
    for name, path, body in _client_route_functions():
        sub_params = [
            param for param in re.findall(r"\{(\w+)\}", path) if param != "client_id"
        ]
        if not sub_params:
            continue
        scoped_helper = any(helper in body for helper in SCOPED_LOOKUPS)
        filters_on_client = bool(re.search(r"client_id\s*==\s*client_id", body))
        # A route that delegates wholly to another client-scoped handler
        # inherits its scoping.
        delegates = bool(re.search(r"=\s*\w+\(\s*client_id\s*,", body))
        if not (scoped_helper or filters_on_client or delegates):
            unscoped.append(f"{name}  {path}")

    assert not unscoped, (
        "These routes accept a second id and never tie it to client_id, so one "
        "client can read another's record by id:\n  " + "\n  ".join(sorted(unscoped))
    )
