"""Processing one received batch: claim the items, tag them, write the tags.

SQS delivers a message at least once, so the same item can arrive twice, even at
two workers at the same time. The item's row decides what happens, never the
message:

- `queued` -> claimed (`processing`), tagged, written (`done`);
- `processing` with a claim at least the visibility timeout old -> the worker
  that held it died (its message became visible again), so it is claimed anew;
- `processing` with a fresh claim -> another worker is on it right now: the message
  is left alone and comes back after the visibility timeout, by then as `done`;
- `done`, `failed`, `new`, reviewed by a person, or deleted -> nothing to do, the
  message is deleted.

No transaction is open while the provider runs: the claim commits first, and the
write checks that the claim is still ours (same status, same claim time) before it
changes anything. A person's correction made meanwhile (human_reviewed) wins.
"""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Connection, Engine, RowMapping, bindparam, text

from feedback_insights.ai.provider import Provider, tag_items
from feedback_insights.ai.schema import BatchResult, ItemIn, Tags, count_error_kinds
from feedback_insights.db import begin_read_committed
from feedback_insights.metrics import (
    PROVIDER_CALL_DURATION,
    PROVIDER_TOKENS,
    WORKER_BATCH_DURATION,
    WORKER_ITEMS,
)
from feedback_insights.queue.base import Message, Queue
from feedback_insights.worker import message as message_body

logger = logging.getLogger("worker")

# The last_error column is VARCHAR(255).
ERROR_MAX_CHARS = 255

_LOCK_ITEMS = text(
    "SELECT id, status, status_changed_at, human_reviewed, text, channel, product"
    " FROM feedback WHERE id IN :ids FOR UPDATE"
).bindparams(bindparam("ids", expanding=True))
_CLAIM = text(
    "UPDATE feedback SET status = 'processing', status_changed_at = :now WHERE id IN :ids"
).bindparams(bindparam("ids", expanding=True))
# Both writes apply only while the claim is ours: same status, same claim time,
# and no person reviewed the item meanwhile.
_WRITE_DONE = text(
    "UPDATE feedback SET status = 'done', status_changed_at = :now, sentiment = :sentiment,"
    " sentiment_score = :score, urgency = :urgency, summary = :summary, processed_at = :now,"
    " model_id = :model_id, prompt_version = :prompt_version, last_error = NULL"
    " WHERE id = :id AND status = 'processing' AND status_changed_at = :claimed"
    " AND human_reviewed = false"
)
_WRITE_RETRY = text(
    "UPDATE feedback SET status = 'queued', status_changed_at = :now, last_error = :error"
    " WHERE id = :id AND status = 'processing' AND status_changed_at = :claimed"
    " AND human_reviewed = false"
)
_DELETE_AI_TOPICS = text("DELETE FROM feedback_topic WHERE feedback_id = :id AND source = 'ai'")
_HUMAN_TOPICS = text(
    "SELECT topic_id FROM feedback_topic WHERE feedback_id = :id AND source = 'human'"
)
_INSERT_TOPIC = text(
    "INSERT INTO feedback_topic (feedback_id, topic_id, source, confidence)"
    " VALUES (:id, :topic_id, 'ai', :confidence)"
)
_TOPIC_IDS = text("SELECT code, id FROM topic")


class ProviderUnavailableError(Exception):
    """The provider refused in a way no retry fixes (access denied, an unknown
    model). Raised after the batch's items went back to `queued`, so the loop
    backs off instead of receiving message after message only to fail each one,
    which would move the whole queue to the dead-letter queue within minutes."""


@dataclass
class BatchOutcome:
    done: int = 0
    retry: int = 0
    skipped: int = 0
    busy: int = 0
    # Messages whose body is not an item id; deleted, they can never succeed.
    invalid: int = 0
    # Messages to delete: done, skipped and invalid ones.
    finished: list[Message] = field(default_factory=list)
    # Whether the provider was called at all (something was claimed).
    provider_called: bool = False
    # Items that failed, by error kind (schema.ERROR_KINDS), for the log.
    error_kinds: dict[str, int] = field(default_factory=dict)


class TimedProvider:
    """A provider wrapper that measures every call: one batch, one observation."""

    def __init__(self, provider: Provider) -> None:
        self._provider = provider

    @property
    def model_id(self) -> str:
        return self._provider.model_id

    @property
    def prompt_version(self) -> str:
        return self._provider.prompt_version

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        start = time.perf_counter()
        try:
            result = self._provider.tag(items)
        finally:
            PROVIDER_CALL_DURATION.labels(self._provider.model_id).observe(
                time.perf_counter() - start
            )
        PROVIDER_TOKENS.labels(self._provider.model_id, "input").inc(result.usage.input_tokens)
        PROVIDER_TOKENS.labels(self._provider.model_id, "output").inc(result.usage.output_tokens)
        return result


def _claimable(row: RowMapping, dead_before: datetime) -> bool:
    if row["human_reviewed"]:
        return False
    if row["status"] == "queued":
        return True
    if row["status"] == "processing":
        changed: datetime | None = row["status_changed_at"]
        return changed is None or changed <= dead_before
    return False


def _claim(
    engine: Engine,
    by_id: dict[int, Message],
    now: datetime,
    visibility_seconds: int,
    outcome: BatchOutcome,
) -> list[ItemIn]:
    """Lock the rows, decide item by item, claim the claimable ones. Commits."""
    dead_before = now - timedelta(seconds=visibility_seconds)
    with begin_read_committed(engine) as conn:
        rows = {r["id"]: r for r in conn.execute(_LOCK_ITEMS, {"ids": list(by_id)}).mappings()}
        claimed: list[ItemIn] = []
        for item_id, msg in by_id.items():
            row = rows.get(item_id)
            if row is not None and _claimable(row, dead_before):
                claimed.append(
                    ItemIn(
                        id=str(item_id),
                        text=row["text"],
                        channel=row["channel"],
                        product=row["product"],
                    )
                )
            elif row is not None and row["status"] == "processing" and not row["human_reviewed"]:
                # Another worker holds a live claim: leave the message, it comes back.
                outcome.busy += 1
            else:
                outcome.skipped += 1
                outcome.finished.append(msg)
        if claimed:
            conn.execute(_CLAIM, {"now": now, "ids": [int(i.id) for i in claimed]})
    return claimed


def _write_tags(
    conn: Connection,
    item_id: int,
    tags: Tags,
    claimed: datetime,
    now: datetime,
    provider: Provider,
    topic_ids: dict[str, int],
) -> bool:
    changed = conn.execute(
        _WRITE_DONE,
        {
            "id": item_id,
            "claimed": claimed,
            "now": now,
            "sentiment": tags.sentiment.value,
            # The column is DECIMAL(4,3): round here, not by the server's rules.
            "score": Decimal(str(round(tags.sentiment_score, 3))),
            "urgency": tags.urgency.value,
            "summary": tags.summary,
            "model_id": provider.model_id,
            "prompt_version": provider.prompt_version,
        },
    ).rowcount
    if not changed:
        return False
    # The AI's earlier topics are replaced; a person's topics are never touched,
    # and a topic a person already set is not added again by the AI.
    conn.execute(_DELETE_AI_TOPICS, {"id": item_id})
    human = set(conn.execute(_HUMAN_TOPICS, {"id": item_id}).scalars())
    for topic in tags.topics:
        topic_id = topic_ids[topic.code.value]
        if topic_id not in human:
            conn.execute(
                _INSERT_TOPIC,
                {
                    "id": item_id,
                    "topic_id": topic_id,
                    "confidence": Decimal(str(round(topic.confidence, 3))),
                },
            )
    return True


def process_batch(
    engine: Engine,
    queue: Queue,
    provider: Provider,
    messages: Sequence[Message],
    *,
    received_at: datetime,
    clock: Callable[[], datetime],
    visibility_seconds: int,
    batch_size: int,
    mask: bool,
) -> BatchOutcome:
    start = time.perf_counter()
    outcome = BatchOutcome()

    by_id: dict[int, Message] = {}
    for msg in messages:
        item_id = message_body.decode(msg.body)
        if item_id is None:
            outcome.invalid += 1
            outcome.finished.append(msg)
        elif item_id in by_id:
            # The same item twice in one receive (a duplicate message): handle it
            # once; the copy comes back later and is deleted as done.
            outcome.busy += 1
        else:
            by_id[item_id] = msg
    if outcome.invalid:
        logger.warning("messages with an invalid body", extra={"count": outcome.invalid})

    # The claim records when the messages were received, not when the claim ran:
    # a redelivery comes at least the visibility timeout after the receive, so it
    # always finds the claim dead (`<=`, in whole seconds). Stamped a moment
    # later, the claim looked a fraction of a second too young at the first
    # redelivery, and one delivery of five was wasted (seen in a compose run).
    claimed_at = received_at
    claimed = _claim(engine, by_id, claimed_at, visibility_seconds, outcome) if by_id else []

    unavailable: str | None = None
    if claimed:
        outcome.provider_called = True
        result = tag_items(TimedProvider(provider), claimed, batch_size=batch_size, mask=mask)
        now = clock()
        with begin_read_committed(engine) as conn:
            topic_ids = {code: topic_id for code, topic_id in conn.execute(_TOPIC_IDS)}
            for item in claimed:
                item_id = int(item.id)
                tags = result.tags.get(item.id)
                if tags is not None:
                    if _write_tags(conn, item_id, tags, claimed_at, now, provider, topic_ids):
                        outcome.done += 1
                    else:
                        # The claim was lost meanwhile (a person reviewed it, or a
                        # second worker took over): nothing of ours is written.
                        outcome.skipped += 1
                    outcome.finished.append(by_id[item_id])
                    continue
                # An error for this item: back to queued with the reason; the
                # message is not deleted, so SQS delivers it again, and after the
                # last delivery moves it to the dead-letter queue.
                error = result.errors.get(item.id, "missing_item")[:ERROR_MAX_CHARS]
                conn.execute(
                    _WRITE_RETRY, {"id": item_id, "claimed": claimed_at, "now": now, "error": error}
                )
                outcome.retry += 1
        unavailable = result.unavailable
        outcome.error_kinds = count_error_kinds(result.errors)

    if outcome.finished:
        queue.delete(outcome.finished)

    for name in ("done", "retry", "skipped", "busy"):
        WORKER_ITEMS.labels(name).inc(getattr(outcome, name))
    duration = time.perf_counter() - start
    WORKER_BATCH_DURATION.observe(duration)
    logger.info(
        "batch processed",
        extra={
            "size": len(messages),
            "done": outcome.done,
            "retried": outcome.retry,
            "skipped": outcome.skipped,
            "busy": outcome.busy,
            "invalid": outcome.invalid,
            "errorKinds": outcome.error_kinds,
            "durationMs": round(duration * 1000),
        },
    )
    if unavailable is not None:
        raise ProviderUnavailableError(unavailable)
    return outcome
