"""Human corrections, the reprocessing log, the weekly digests.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-21

- tag_correction: one row per change a person made to an item's tags;
- reprocess_log: every reprocessing an admin started, with its estimate;
- weekly_digest: one row per week, unique on week_start.

New tables only; feedback itself does not change (human_reviewed, model_id and
prompt_version have been there since 0001). The enum CHECK gets its full name, as
in the earlier migrations.
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE_OPTIONS: dict[str, Any] = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


def upgrade() -> None:
    op.create_table(
        "tag_correction",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("feedback_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "field",
            sa.Enum(
                "sentiment",
                "urgency",
                "topic",
                name=op.f("ck_tag_correction_field"),
                native_enum=False,
                create_constraint=True,
                length=9,
            ),
            nullable=False,
        ),
        sa.Column("old_value", sa.String(length=32), nullable=True),
        sa.Column("new_value", sa.String(length=32), nullable=True),
        sa.Column("model_id", sa.String(length=128), nullable=True),
        sa.Column("prompt_version", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["feedback_id"],
            ["feedback.id"],
            name=op.f("fk_tag_correction_feedback_id_feedback"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_tag_correction_user_id_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tag_correction")),
        **TABLE_OPTIONS,
    )
    # This index also serves the feedback_id foreign key (its leftmost column),
    # so MySQL makes no index of its own for it.
    op.create_index(
        op.f("ix_tag_correction_feedback_id_created_at"),
        "tag_correction",
        ["feedback_id", "created_at"],
    )
    op.create_index(
        op.f("ix_tag_correction_field_created_at"), "tag_correction", ["field", "created_at"]
    )
    op.create_index(op.f("ix_tag_correction_user_id"), "tag_correction", ["user_id"])

    op.create_table(
        "reprocess_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=True),
        sa.Column("filters", sa.JSON(), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("estimated_cost_usd", sa.Numeric(precision=10, scale=4), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_reprocess_log_user_id_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reprocess_log")),
        **TABLE_OPTIONS,
    )
    op.create_index(op.f("ix_reprocess_log_user_id"), "reprocess_log", ["user_id"])
    op.create_index(op.f("ix_reprocess_log_created_at"), "reprocess_log", ["created_at"])

    op.create_table(
        "weekly_digest",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("tagged_count", sa.Integer(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_weekly_digest")),
        sa.UniqueConstraint("week_start", name=op.f("uq_weekly_digest_week_start")),
        **TABLE_OPTIONS,
    )


def downgrade() -> None:
    op.drop_table("weekly_digest")
    op.drop_table("reprocess_log")
    op.drop_table("tag_correction")
