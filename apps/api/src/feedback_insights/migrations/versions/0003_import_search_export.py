"""Import jobs, the export log, and what search, filters and de-duplication need.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20

- import_job and export_log: new tables;
- feedback: import_job_id (which import brought the item), content_hash (the
  de-duplication key of items without an external_id), a FULLTEXT index on text,
  an index on product;
- feedback_topic: an index (topic_id, feedback_id) for the topic filter.

The enum CHECKs get their full names, as in 0001 and 0002 (`op` does not apply our
naming convention, and CHECK names are schema-wide in MySQL).

Adding a FULLTEXT index to a table that has none rebuilds the table once (InnoDB
adds a hidden FTS_DOC_ID column). On 4,000 rows that is a moment; on a large live
table it would deserve a maintenance window.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTIONS: dict[str, Any] = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


def _enum(*values: str, table: str, column: str) -> sa.Enum:
    # VARCHAR + CHECK, as in models.str_enum.
    return sa.Enum(
        *values,
        name=op.f(f"ck_{table}_{column}"),
        native_enum=False,
        create_constraint=True,
        length=max(len(v) for v in values),
    )


def upgrade() -> None:
    op.create_table(
        "import_job",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=True),
        sa.Column(
            "source", _enum("api", "cli", table="import_job", column="source"), nullable=False
        ),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            _enum("running", "done", "failed", table="import_job", column="status"),
            nullable=False,
        ),
        sa.Column("rows_total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_new", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_duplicate", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rows_invalid", sa.Integer(), server_default="0", nullable=False),
        sa.Column("errors", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name=op.f("fk_import_job_created_by_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_job")),
        **TABLE_OPTIONS,
    )
    op.create_index(op.f("ix_import_job_created_by"), "import_job", ["created_by"])
    op.create_index(op.f("ix_import_job_created_at"), "import_job", ["created_at"])

    op.create_table(
        "export_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_export_log_user_id_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_export_log")),
        **TABLE_OPTIONS,
    )
    op.create_index(op.f("ix_export_log_user_id"), "export_log", ["user_id"])
    op.create_index(op.f("ix_export_log_created_at"), "export_log", ["created_at"])

    op.add_column("feedback", sa.Column("import_job_id", sa.BigInteger(), nullable=True))
    op.add_column("feedback", sa.Column("content_hash", sa.String(length=64), nullable=True))
    op.create_foreign_key(
        op.f("fk_feedback_import_job_id_import_job"),
        "feedback",
        "import_job",
        ["import_job_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(op.f("ix_feedback_import_job_id"), "feedback", ["import_job_id"])
    op.create_unique_constraint(op.f("uq_feedback_content_hash"), "feedback", ["content_hash"])
    op.create_index(op.f("ix_feedback_product"), "feedback", ["product"])
    op.create_index(op.f("ft_feedback_text"), "feedback", ["text"], mysql_prefix="FULLTEXT")

    op.create_index(
        op.f("ix_feedback_topic_topic_id_feedback_id"),
        "feedback_topic",
        ["topic_id", "feedback_id"],
    )


def downgrade() -> None:
    # When the upgrade created this index, MySQL silently dropped the index it had
    # made itself for the topic_id foreign key, because the new one can serve the
    # key. The key now depends on our index, so it cannot simply be dropped. Drop
    # the key, then the index, then add the key again: MySQL makes its implicit
    # index once more, which is exactly the state 0002 left.
    op.drop_constraint(
        op.f("fk_feedback_topic_topic_id_topic"), "feedback_topic", type_="foreignkey"
    )
    op.drop_index(op.f("ix_feedback_topic_topic_id_feedback_id"), table_name="feedback_topic")
    op.create_foreign_key(
        op.f("fk_feedback_topic_topic_id_topic"), "feedback_topic", "topic", ["topic_id"], ["id"]
    )
    op.drop_index(op.f("ft_feedback_text"), table_name="feedback")
    op.drop_index(op.f("ix_feedback_product"), table_name="feedback")
    op.drop_constraint(op.f("uq_feedback_content_hash"), "feedback", type_="unique")
    # The foreign key first: MySQL refuses to drop the index it still needs.
    op.drop_constraint(op.f("fk_feedback_import_job_id_import_job"), "feedback", type_="foreignkey")
    op.drop_index(op.f("ix_feedback_import_job_id"), table_name="feedback")
    op.drop_column("feedback", "content_hash")
    op.drop_column("feedback", "import_job_id")
    op.drop_table("export_log")
    op.drop_table("import_job")
