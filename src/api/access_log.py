"""A request log that does not record who was searched for.

Uvicorn's access line carries the raw path and query string, so a
reputation-defence product was writing this on every search:

    "GET /api/v1/articles?q=Hristijan+Mickoski+corruption" 200 OK

That is a named private individual, paired with an allegation, in a
file that ships wherever container logs ship, is retained by whatever
collects them, and is covered by none of the care the rest of the
product takes over permissions and grounding. The product is built for
people whose reputations are the asset; a log of who is being looked
into is the same sensitive material as the dashboards it protects.

Dropping access logs entirely would cost the operational visibility
the deployment actually needs, so this records the shape of a request
instead of its content: the matched route template rather than the
filled path, the names of the query parameters rather than their
values, status, and duration. A request id ties a log line to the
error that followed it.

Nothing here records a query value, a request body, a token or an
email address, and the template drops path parameters too, so a line
says /api/v1/clients/{client_id}/dashboard rather than naming the
client. That costs the ability to see which client a slow request
belonged to; the request id is the thread to pull instead, and it is
the cheaper trade in a product where the identifier is the sensitive
part.
"""

import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

logger = structlog.get_logger("access")

# Echoed back so a caller can tie a response to its log line.
SAFE_HEADER = "x-request-id"


def _route_template(request) -> str:
    """The matched route, so ids and search terms never reach the log.

    Falls back to the literal path only when nothing matched, which is
    a 404 for a path that reached no handler.
    """
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    if template:
        return template
    return request.url.path


class AccessLogMiddleware(BaseHTTPMiddleware):
    """Structured request logging with the sensitive parts left out."""

    def __init__(self, app: ASGIApp, slow_request_ms: int = 3000):
        super().__init__(app)
        self.slow_request_ms = slow_request_ms

    async def dispatch(self, request, call_next):
        request_id = request.headers.get(SAFE_HEADER) or uuid.uuid4().hex[:12]
        # Put it on the request so the exception handler can return it;
        # a failure the caller cannot quote back is a failure nobody can
        # trace.
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers[SAFE_HEADER] = request_id
            return response
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            logger.info(
                "request",
                method=request.method,
                # The template, never the filled path.
                route=_route_template(request),
                status=status,
                duration_ms=duration_ms,
                # Names only. A value here would be the search term.
                query_params=sorted(request.query_params.keys()),
                slow=duration_ms >= self.slow_request_ms,
            )
            structlog.contextvars.unbind_contextvars("request_id")
