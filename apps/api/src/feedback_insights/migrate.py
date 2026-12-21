"""`feedback-insights migrate`: bring the database schema to the newest version.

On the platform a Kubernetes Job runs this before every deploy, never the app at
start: several api copies starting at once would race to change the schema.
"""

import logging

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

logger = logging.getLogger("migrate")

# If two migrate runs overlap (a retried Job, a developer at the same time), the
# second waits for the first instead of applying the same migration twice.
LOCK_NAME = "feedback_insights_migrate"
LOCK_TIMEOUT_SECONDS = 60


def alembic_config() -> Config:
    # No alembic.ini in the image: the scripts are found inside the package.
    config = Config()
    config.set_main_option("script_location", "feedback_insights:migrations")
    return config


def upgrade(
    engine: Engine, revision: str = "head", lock_timeout: int = LOCK_TIMEOUT_SECONDS
) -> None:
    with engine.connect() as conn:
        got_lock = conn.execute(
            text("SELECT GET_LOCK(:name, :timeout)"),
            {"name": LOCK_NAME, "timeout": lock_timeout},
        ).scalar()
        if got_lock != 1:
            raise RuntimeError(f"another migration still holds the lock after {lock_timeout}s")
        try:
            config = alembic_config()
            config.attributes["connection"] = conn
            command.upgrade(config, revision)
            conn.commit()
        finally:
            conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK_NAME})
    logger.info("database migrated", extra={"revision": revision})


def downgrade(engine: Engine, revision: str) -> None:
    """For the tests and for a developer; the platform never migrates down."""
    with engine.connect() as conn:
        config = alembic_config()
        config.attributes["connection"] = conn
        command.downgrade(config, revision)
        conn.commit()
