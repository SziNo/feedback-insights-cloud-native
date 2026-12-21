"""The migrations against a real MySQL 9.7: from an empty database, back down, and
that the result is exactly what the models describe."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect, text

from feedback_insights import migrate
from feedback_insights.models import Base
from feedback_insights.vocabulary import TOPIC_LABELS

pytestmark = pytest.mark.mysql

CORE_TABLES = {
    "topic",
    "feedback",
    "feedback_topic",
    "app_user",
    "user_session",
    "login_failure",
    "import_job",
    "export_log",
    "tag_correction",
    "reprocess_log",
    "weekly_digest",
}


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def test_upgrade_from_empty_matches_the_models(mysql_engine: Engine) -> None:
    migrate.downgrade(mysql_engine, "base")
    assert _tables(mysql_engine) & CORE_TABLES == set()

    migrate.upgrade(mysql_engine)

    assert _tables(mysql_engine) >= CORE_TABLES
    with mysql_engine.connect() as conn:
        # No difference between the migrated schema and the models: a model
        # change without a migration (or the other way round) fails here.
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_downgrade_removes_everything_and_upgrade_works_again(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    migrate.downgrade(mysql_engine, "base")
    assert _tables(mysql_engine) & CORE_TABLES == set()
    migrate.upgrade(mysql_engine)
    assert _tables(mysql_engine) >= CORE_TABLES


def test_upgrade_twice_changes_nothing(mysql_engine: Engine) -> None:
    # A retried Kubernetes Job runs migrate again on an up-to-date database.
    migrate.upgrade(mysql_engine)
    migrate.upgrade(mysql_engine)
    with mysql_engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0005"


def test_topic_rows_equal_the_vocabulary(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    with mysql_engine.connect() as conn:
        rows = conn.execute(text("SELECT id, code, label FROM topic ORDER BY id")).all()
    expected = [(i, code.value, label) for i, (code, label) in enumerate(TOPIC_LABELS.items(), 1)]
    assert [tuple(r) for r in rows] == expected


def test_check_constraints_have_their_fixed_names(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    with mysql_engine.connect() as conn:
        names = set(
            conn.execute(
                text(
                    "SELECT CONSTRAINT_NAME FROM information_schema.CHECK_CONSTRAINTS"
                    " WHERE CONSTRAINT_SCHEMA = DATABASE()"
                )
            ).scalars()
        )
    assert names == {
        "ck_feedback_channel",
        "ck_feedback_status",
        "ck_feedback_sentiment",
        "ck_feedback_urgency",
        "ck_feedback_rating_range",
        "ck_feedback_sentiment_score_range",
        "ck_feedback_topic_source",
        "ck_feedback_topic_confidence_range",
        "ck_app_user_role",
        "ck_app_user_failed_logins_not_negative",
        "ck_import_job_source",
        "ck_import_job_status",
        "ck_tag_correction_field",
    }


def test_tables_use_utf8mb4(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    with mysql_engine.connect() as conn:
        collations = set(
            conn.execute(
                text(
                    "SELECT TABLE_COLLATION FROM information_schema.TABLES"
                    " WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN :names"
                ),
                {"names": tuple(CORE_TABLES)},
            ).scalars()
        )
    assert collations == {"utf8mb4_0900_ai_ci"}


def test_downgrade_to_0001_keeps_the_feedback_tables(mysql_engine: Engine) -> None:
    # Each migration can be undone on its own (the generated 0002 downgrade could
    # not: it dropped an index a foreign key still needed).
    migrate.upgrade(mysql_engine)
    migrate.downgrade(mysql_engine, "0001")
    tables = _tables(mysql_engine)
    assert {"topic", "feedback", "feedback_topic"} <= tables
    assert not tables & {"app_user", "user_session", "login_failure"}
    migrate.upgrade(mysql_engine)


def test_a_second_migrate_waits_for_the_lock(mysql_engine: Engine) -> None:
    with mysql_engine.connect() as holder:
        holder.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": migrate.LOCK_NAME})
        with pytest.raises(RuntimeError, match="holds the lock"):
            migrate.upgrade(mysql_engine, lock_timeout=1)
        holder.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": migrate.LOCK_NAME})


def test_downgrade_to_0002_keeps_users_and_feedback(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    migrate.downgrade(mysql_engine, "0002")
    tables = _tables(mysql_engine)
    assert {"feedback", "app_user"} <= tables
    assert not tables & {"import_job", "export_log"}
    columns = {c["name"] for c in inspect(mysql_engine).get_columns("feedback")}
    assert not columns & {"import_job_id", "content_hash"}
    # MySQL's own index for the topic foreign key is back, as 0002 left it (the
    # upgrade's new index had replaced it, see the 0003 downgrade).
    link_indexes = {i["name"] for i in inspect(mysql_engine).get_indexes("feedback_topic")}
    assert link_indexes == {"fk_feedback_topic_topic_id_topic"}
    migrate.upgrade(mysql_engine)


def test_feedback_text_has_a_fulltext_index(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    with mysql_engine.connect() as conn:
        kind = conn.execute(
            text(
                "SELECT DISTINCT INDEX_TYPE FROM information_schema.STATISTICS"
                " WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'feedback'"
                " AND INDEX_NAME = 'ft_feedback_text'"
            )
        ).scalar()
    assert kind == "FULLTEXT"


def test_downgrade_to_0003_removes_the_queue_state(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    migrate.downgrade(mysql_engine, "0003")
    columns = {c["name"] for c in inspect(mysql_engine).get_columns("feedback")}
    assert not columns & {"status_changed_at", "last_error"}
    migrate.upgrade(mysql_engine)


def test_downgrade_to_0004_removes_the_a7_tables(mysql_engine: Engine) -> None:
    migrate.upgrade(mysql_engine)
    migrate.downgrade(mysql_engine, "0004")
    tables = _tables(mysql_engine)
    assert "feedback" in tables
    assert not tables & {"tag_correction", "reprocess_log", "weekly_digest"}
    migrate.upgrade(mysql_engine)
