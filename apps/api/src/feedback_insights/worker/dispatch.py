"""The dispatcher: a queue message for every new item.

The `new` status is the outbox. An import only writes rows; the dispatcher, which
runs in the worker, picks new items, sends their messages and marks them `queued`
in one transaction:

- `FOR UPDATE SKIP LOCKED`: several workers never pick the same item, and none
  waits for another;
- a crash between the send and the commit leaves the items `new`, so they are sent
  again: a duplicate message, which the worker's claim handles. A message is never
  lost, because an item is marked only after its message was accepted.

It also re-sends items stuck in `queued` or `processing` for longer than
QUEUE_STALE_MINUTES. The settings make that threshold longer than a message can
be delivered (visibility x max receives), so a stuck item's message is surely
gone: deleted by mistake, or in the dead-letter queue.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Connection, Engine, bindparam, text

from feedback_insights.db import begin_read_committed
from feedback_insights.metrics import DISPATCHED_ITEMS, QUEUE_ERRORS
from feedback_insights.queue.base import MAX_BATCH, Queue, QueueError
from feedback_insights.worker import message

logger = logging.getLogger("dispatcher")

# Items per round. Small enough that one round's locks are short-lived, large
# enough to keep the queue fed (an import of 4,000 items takes 8 rounds).
DISPATCH_LIMIT = 500

# Both queries use the index on status, which InnoDB keeps as (status, id): the
# new-items query reads and locks only the rows it returns, the stuck-items query
# only the items in flight. ORDER BY id: the oldest items go first. (Checked with
# EXPLAIN on 4,000 rows; see migration 0004.)
_PICK_STALE = text(
    "SELECT id FROM feedback"
    " WHERE status IN ('queued', 'processing') AND status_changed_at < :stale_before"
    " AND human_reviewed = false"
    " ORDER BY id LIMIT :limit FOR UPDATE SKIP LOCKED"
)
_PICK_NEW = text(
    "SELECT id FROM feedback WHERE status = 'new' ORDER BY id LIMIT :limit FOR UPDATE SKIP LOCKED"
)
_MARK_QUEUED = text(
    "UPDATE feedback SET status = 'queued', status_changed_at = :now WHERE id IN :ids"
).bindparams(bindparam("ids", expanding=True))


@dataclass
class DispatchResult:
    new: int = 0
    stale: int = 0
    # Picked but not sent (the queue refused or failed); picked up next round.
    unsent: int = 0


def _pick(
    conn: Connection, now: datetime, stale_minutes: int, limit: int
) -> tuple[list[int], set[int]]:
    stale_before = now - timedelta(minutes=stale_minutes)
    stale = list(
        conn.execute(_PICK_STALE, {"stale_before": stale_before, "limit": limit}).scalars()
    )
    new: list[int] = []
    if len(stale) < limit:
        new = list(conn.execute(_PICK_NEW, {"limit": limit - len(stale)}).scalars())
    return stale + new, set(stale)


def dispatch(
    engine: Engine,
    queue: Queue,
    *,
    now: datetime,
    stale_minutes: int,
    limit: int = DISPATCH_LIMIT,
) -> DispatchResult:
    result = DispatchResult()
    # READ COMMITTED: no gap locks, so an import inserting new rows is never
    # blocked by a dispatcher holding the end of the "new" range.
    with begin_read_committed(engine) as conn:
        ids, stale = _pick(conn, now, stale_minutes, limit)
        sent: list[int] = []
        for start in range(0, len(ids), MAX_BATCH):
            chunk = ids[start : start + MAX_BATCH]
            try:
                accepted = queue.send_batch({str(i): message.encode(i) for i in chunk})
            except QueueError as exc:
                # Stop at the first failing call: the rows stay locked while we
                # send, so a struggling queue must not hold them any longer.
                # What was sent is marked; the rest stays for the next round.
                QUEUE_ERRORS.labels(exc.operation).inc()
                logger.warning("send failed", extra={"queue": queue.name, "error": str(exc)})
                break
            sent.extend(i for i in chunk if str(i) in accepted)
        if sent:
            conn.execute(_MARK_QUEUED, {"now": now, "ids": sent})
    result.stale = sum(1 for i in sent if i in stale)
    result.new = len(sent) - result.stale
    result.unsent = len(ids) - len(sent)
    DISPATCHED_ITEMS.labels("new").inc(result.new)
    DISPATCHED_ITEMS.labels("stale").inc(result.stale)
    if ids:
        logger.info(
            "dispatched",
            extra={"new": result.new, "stale": result.stale, "unsent": result.unsent},
        )
    return result
