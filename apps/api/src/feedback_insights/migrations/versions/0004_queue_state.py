"""The queue state of an item: when its status last changed, and why it failed.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20

- feedback.status_changed_at: set on every status change. The worker uses it to
  tell a dead claim from a live one, and the dispatcher to find items whose
  message can no longer arrive;
- feedback.last_error: a short reason (field names, never the text) for the last
  failed attempt.

No new index. The index on status serves both dispatcher queries: InnoDB appends
the primary key to it, so it is really (status, id), and `WHERE status = 'new'
ORDER BY id LIMIT n FOR UPDATE SKIP LOCKED` reads, and locks, only n rows. The
stuck-items query reads the `queued` and `processing` range, which holds only the
items in flight. (A first version replaced the index with (status,
status_changed_at); MySQL then sorted all new rows and locked every one of them,
so a second worker found nothing to send. A test caught it.)
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("feedback", sa.Column("status_changed_at", sa.DateTime(), nullable=True))
    op.add_column("feedback", sa.Column("last_error", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("feedback", "last_error")
    op.drop_column("feedback", "status_changed_at")
