"""The request middleware: request id, request log, metrics, last-resort errors.

It is a plain ASGI middleware, not Starlette's BaseHTTPMiddleware: that one wraps
the response in a second task, which has known problems with streaming responses
and with cancelled requests (a client that disconnects during a graceful shutdown).
"""

import logging
import re
import time
import uuid
from collections.abc import Iterable

from starlette.routing import BaseRoute, Match
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from feedback_insights.client_ip import client_ip
from feedback_insights.errors import error_body
from feedback_insights.metrics import HTTP_REQUEST_DURATION, HTTP_REQUESTS
from feedback_insights.settings import Network

request_logger = logging.getLogger("http.request")
error_logger = logging.getLogger("http.error")

# Probes and scrapes arrive every few seconds; logging them would bury the real
# traffic in Loki. Their metrics are still counted.
_QUIET_PATHS = frozenset({"/healthz", "/metrics"})

# A request id from outside is accepted only if it is short and harmless, so a
# client cannot inject newlines or huge values into our logs.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return bytes(value).decode("latin-1")
    return None


def _route_template(routes: Iterable[BaseRoute], scope: Scope) -> str:
    for route in routes:
        match, _ = route.matches(scope)
        if match == Match.FULL:
            return str(getattr(route, "path", "unmatched"))
    return "unmatched"


class RequestMiddleware:
    def __init__(
        self, app: ASGIApp, *, routes: Iterable[BaseRoute], trusted_proxies: tuple[Network, ...]
    ) -> None:
        self.app = app
        self.routes = routes
        self.trusted_proxies = trusted_proxies

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming_id = _header(scope, b"x-request-id")
        request_id = (
            incoming_id
            if incoming_id and _VALID_REQUEST_ID.match(incoming_id)
            else uuid.uuid4().hex
        )
        # Shared with the route handlers and the exception handlers through
        # request.state, so error bodies can carry the same id.
        # The client IP is worked out once, here: the request log and the per-IP
        # login limit must agree on who the client is.
        peer = scope.get("client")
        ip = client_ip(
            peer[0] if peer else None, _header(scope, b"x-forwarded-for"), self.trusted_proxies
        )
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        state["client_ip"] = ip

        status = 500
        response_started = False
        start = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            # Last resort: anything the exception handlers did not turn into a
            # response. The stack trace goes to the log, never to the client.
            error_logger.exception("unhandled error", extra={"requestId": request_id})
            if response_started:
                raise
            status = 500
            body = error_body("internal_error", "Internal server error.", request_id)
            await send(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                        (b"x-request-id", request_id.encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})
        finally:
            duration = time.perf_counter() - start
            method = scope["method"]
            path = scope["path"]
            route = _route_template(self.routes, scope)
            HTTP_REQUESTS.labels(method, route, str(status)).inc()
            HTTP_REQUEST_DURATION.labels(method, route).observe(duration)
            if path not in _QUIET_PATHS:
                request_logger.info(
                    "request",
                    extra={
                        "method": method,
                        "path": path,
                        "status": status,
                        "durationMs": round(duration * 1000, 1),
                        "ip": ip,
                        "requestId": request_id,
                    },
                )
