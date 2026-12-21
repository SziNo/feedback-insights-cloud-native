"""The dead-letter drain: items whose message SQS gave up on become `failed`.

SQS moves a message to the dead-letter queue after its last delivery
(maxReceiveCount). The drain marks the item `failed` with a reason, so the list
shows it and a reprocessing (A7) can pick it, then deletes the message.

Only `queued` and `processing` items that no person reviewed are marked. An item
finished another way meanwhile (`done` after a later message, or corrected by a
person) must not be spoiled by an old message.
"""

import logging
from datetime import datetime

from sqlalchemy import Engine, text

from feedback_insights.db import begin_read_committed
from feedback_insights.metrics import WORKER_ITEMS
from feedback_insights.queue.base import MAX_BATCH, Queue
from feedback_insights.worker import message

logger = logging.getLogger("dlq")

# Rounds per call: the drain must not keep the loop from its main queue when the
# dead-letter queue is long; what is left is drained in the next call.
MAX_ROUNDS = 10

_MARK_FAILED = text(
    "UPDATE feedback SET status = 'failed', status_changed_at = :now, last_error = :error"
    " WHERE id = :id AND status IN ('queued', 'processing') AND human_reviewed = false"
)


def drain(engine: Engine, dlq: Queue, *, now: datetime, visibility_seconds: int) -> int:
    """Returns the number of items marked failed."""
    failed = 0
    for _ in range(MAX_ROUNDS):
        messages = dlq.receive(MAX_BATCH, wait_seconds=0, visibility_seconds=visibility_seconds)
        if not messages:
            break
        with begin_read_committed(engine) as conn:
            for msg in messages:
                item_id = message.decode(msg.body)
                if item_id is None:
                    logger.warning("message with an invalid body", extra={"queue": dlq.name})
                    continue
                # The receive count of the dead-letter copy is not the main
                # queue's, so the reason does not quote a number.
                failed += conn.execute(
                    _MARK_FAILED,
                    {"id": item_id, "now": now, "error": "gave up: every delivery failed"},
                ).rowcount
        # After the commit: a crash before it leaves the messages for next time.
        dlq.delete(messages)
    if failed:
        WORKER_ITEMS.labels("failed").inc(failed)
        logger.warning("items failed", extra={"count": failed})
    return failed
