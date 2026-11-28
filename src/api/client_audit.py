"""An append-only record of who read a client's data.

The operational request log next door deliberately records the shape
of a request and not its content, because it ships wherever container
logs ship and "who is being looked into" is the same sensitive
material as the dashboards it protects.

This is the opposite requirement, and it lives in the opposite place.
A political client asking "who at your company read my attack list"
deserves an answer, and that answer has to be inside the database,
under the same access control as the data it describes
(docs/PRODUCT_DIRECTION.md gap C).

Why a middleware
----------------
Every client-data route already funnels through
`_authorize_client_access`, which would be the natural place -- but it
is called from some thirty handlers and does not know the route it is
serving or the status it will return. The middleware sees the matched
route template, the client id as a path parameter, the status, and
the user the auth dependency put on `request.state`. One place, no
call sites to keep in step, and a route added tomorrow is covered
without anybody remembering to cover it.

What it records and does not
----------------------------
The route template, never the filled path or the query: the template
already says what kind of thing was read, and the search terms are
the part worth protecting. No request body, no response, no token.
"""

from __future__ import annotations

import re

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

logger = structlog.get_logger()

#: Only routes scoped to one client. `/api/v1/articles` is the shared
#: corpus and reading it is not a read of anybody's account.
CLIENT_ROUTE = re.compile(r"^/api/v1/clients/\{client_id\}")


def _route_template(request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or request.url.path


class ClientAccessAuditMiddleware(BaseHTTPMiddleware):
    """Write one row per answered request for a client's own data."""

    def __init__(self, app: ASGIApp, session_factory=None):
        super().__init__(app)
        self._session_factory = session_factory

    def _factory(self):
        if self._session_factory is not None:
            return self._session_factory
        # Imported late: the app's session factory is created in the
        # lifespan, after this middleware is constructed.
        from src.api import main

        return main.SessionFactory

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        try:
            self._record(request, response.status_code)
        except Exception as error:  # pragma: no cover - never break a response
            logger.warning("client_audit_write_failed", error=str(error))
        return response

    def _record(self, request, status_code: int) -> None:
        template = _route_template(request)
        if not CLIENT_ROUTE.match(template or ""):
            return
        # A refused request is worth recording -- somebody tried -- but
        # an unauthenticated one has no actor to name and is already in
        # the login throttle.
        actor_id = getattr(request.state, "actor_user_id", None)
        if actor_id is None:
            return
        raw_client_id = (request.path_params or {}).get("client_id")
        try:
            client_id = int(raw_client_id)
        except (TypeError, ValueError):
            return

        factory = self._factory()
        if factory is None:
            return
        from src.models.database import ClientDataAccess

        session = factory()
        try:
            session.add(ClientDataAccess(
                client_id=client_id,
                user_id=actor_id,
                route=str(template)[:300],
                method=request.method,
                status_code=int(status_code),
                actor_role=str(getattr(request.state, "actor_role", "") or "")[:32],
            ))
            session.commit()
        finally:
            session.close()
