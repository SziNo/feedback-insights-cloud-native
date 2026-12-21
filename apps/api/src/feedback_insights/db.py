"""The database engine.

Each process opens its own small pool. Connections are checked before use
(pool_pre_ping), because RDS and NAT gateways silently drop idle connections, and
recycled after 30 minutes for the same reason.
"""

import ssl
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, text

from feedback_insights.settings import Settings

# An unreachable host (no TCP connection) counts as down after this many seconds.
# A server that accepts the connection but then hangs is caught later, by the read
# timeout (PyMySQL reads the MySQL handshake with it), after 10 seconds: still
# within the 20-second shutdown window, so a hanging probe never blocks a shutdown.
CONNECT_TIMEOUT_SECONDS = 2


def _ssl_context(settings: Settings) -> ssl.SSLContext:
    context = ssl.create_default_context(
        cafile=str(settings.db_tls_ca_path) if settings.db_tls_ca_path else None
    )
    # Verify the certificate and the host name: TLS without verification would
    # not stop a man in the middle.
    context.check_hostname = True
    context.verify_mode = ssl.CERT_REQUIRED
    return context


def create_db_engine(settings: Settings) -> Engine:
    connect_args: dict[str, Any] = {
        "connect_timeout": CONNECT_TIMEOUT_SECONDS,
        "read_timeout": CONNECT_TIMEOUT_SECONDS * 5,
        "write_timeout": CONNECT_TIMEOUT_SECONDS * 5,
        # DATETIME columns hold no time zone: every session works in UTC, so
        # NOW() and the values the code writes mean the same instant everywhere.
        "init_command": "SET time_zone = '+00:00'",
    }
    if settings.db_tls:
        connect_args["ssl"] = _ssl_context(settings)
    return create_engine(
        settings.database_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        pool_recycle=1800,
        pool_size=5,
        max_overflow=5,
    )


def ping(engine: Engine) -> None:
    """Raise if the database does not answer."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def begin_read_committed(engine: Engine) -> AbstractContextManager[Connection]:
    """A transaction in READ COMMITTED, for the worker.

    MySQL's default (REPEATABLE READ) also locks the gaps next to the rows a
    statement searches, even when it finds none. Two workers writing different
    items then lock each other's gaps in feedback_topic and deadlock (seen in the
    first two-worker run). READ COMMITTED locks only the rows themselves; every
    worker write is a single-row check-and-set, so it needs nothing more.
    """
    return engine.execution_options(isolation_level="READ COMMITTED").begin()


def utc_now() -> datetime:
    """Now, in UTC, without tzinfo: the form MySQL DATETIME columns hold (see models.py)."""
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)
