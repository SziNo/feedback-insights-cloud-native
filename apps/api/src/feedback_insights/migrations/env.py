"""Alembic's environment: how a migration run gets its database connection.

Two callers:
- `feedback-insights migrate` (and the tests) open the connection themselves and
  pass it in `config.attributes["connection"]`;
- a developer's `uv run alembic ...` passes nothing, and the engine is built from
  the DB_* environment variables, the same way the app builds it.
Either way the URL never comes from alembic.ini, so no password sits in a file.
"""

from alembic import context
from sqlalchemy import Connection

from feedback_insights.models import Base


def run(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        # MySQL runs DDL outside transactions anyway; one transaction per
        # migration at least records each finished step in alembic_version.
        transaction_per_migration=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def main() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:
        run(connection)
        return

    # Imported here: a run with a given connection must not need the settings.
    from feedback_insights.cli import load_settings
    from feedback_insights.db import create_db_engine
    from feedback_insights.settings import Settings

    engine = create_db_engine(load_settings(Settings))
    try:
        with engine.connect() as conn:
            run(conn)
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise SystemExit("offline (SQL script) mode is not supported; run against a database")
main()
