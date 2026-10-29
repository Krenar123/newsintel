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
