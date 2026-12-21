"""The worker's small HTTP server: /healthz, /readyz, /metrics on port 8080.

The standard library's threaded server in a daemon thread: three fixed routes do
not need a web framework, and the loop keeps the main thread.

- /healthz: the loop started a round recently. A loop stuck for good (a hung call)
  gets the pod restarted; a database outage does not, because the loop keeps
  going round (with backoff) while the database is down.
- /readyz: the database answers, and the provider has not refused several
  batches in a row (a wrong model id or a missing permission). Not ready does not
  restart the pod, which would not help; it makes the problem visible.
- /metrics: Prometheus, from the same registry as the api's.
"""

import logging
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from feedback_insights.db import ping

logger = logging.getLogger("health")


class HealthServer:
    def __init__(
        self,
        port: int,
        engine: Engine,
        beat_age: Callable[[], float],
        max_beat_age: float,
        provider_ready: Callable[[], bool] = lambda: True,
    ) -> None:
        self.engine = engine
        self.provider_ready = provider_ready
        self.beat_age = beat_age
        self.max_beat_age = max_beat_age
        self._server = ThreadingHTTPServer(("0.0.0.0", port), self._handler())  # noqa: S104  # in a container: the kubelet must reach it
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _answer(self, path: str) -> tuple[int, str, bytes]:
        if path == "/healthz":
            if self.beat_age() <= self.max_beat_age:
                return 200, "application/json", b'{"status":"ok"}'
            logger.warning("loop stuck", extra={"beatAgeSeconds": round(self.beat_age())})
            return 503, "application/json", b'{"status":"stuck"}'
        if path == "/readyz":
            try:
                ping(self.engine)
            except SQLAlchemyError as exc:
                logger.warning("database not ready", extra={"error": type(exc).__name__})
                return 503, "application/json", b'{"status":"unavailable"}'
            if not self.provider_ready():
                return 503, "application/json", b'{"status":"provider unavailable"}'
            return 200, "application/json", b'{"status":"ok"}'
        if path == "/metrics":
            return 200, CONTENT_TYPE_LATEST, generate_latest()
        return 404, "application/json", b'{"status":"not found"}'

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        answer = self._answer

        class Handler(BaseHTTPRequestHandler):
            # No "Server: BaseHTTP/... Python/..." version banner.
            server_version = "worker"
            sys_version = ""

            def do_GET(self) -> None:  # the name http.server calls
                status, content_type, body = answer(self.path.split("?", 1)[0])
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                # Probes every few seconds would flood the log; errors are
                # logged where they happen.
                return

        return Handler
