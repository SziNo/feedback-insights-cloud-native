"""The dead-letter drain against MySQL 9.7."""

from datetime import timedelta

import pytest
from sqlalchemy import Engine

from feedback_insights.worker.drain import drain
from tests.memory_queue import RecordingQueue, make_message
from tests.worker_support import NOW, add_item, row, statuses

pytestmark = pytest.mark.mysql

EARLIER = NOW - timedelta(minutes=10)


def test_queued_and_processing_items_become_failed(db: Engine) -> None:
    queued = add_item(db, status="queued", changed=EARLIER)
    processing = add_item(db, status="processing", changed=EARLIER)
    dlq = RecordingQueue()
    messages = dlq.deliver(queued, processing)

    assert drain(db, dlq, now=NOW, visibility_seconds=120) == 2

    assert statuses(db, [queued, processing]) == ["failed", "failed"]
    failed = row(db, queued)
    assert failed["last_error"] == "gave up: every delivery failed"
    assert failed["status_changed_at"] == NOW
    assert dlq.deleted == messages


@pytest.mark.parametrize(
    ("status", "reviewed"), [("done", False), ("done", True), ("queued", True), ("new", False)]
)
def test_an_item_finished_another_way_is_not_spoiled(
    db: Engine, status: str, reviewed: bool
) -> None:
    # Szino's addition: an old dead-letter message must not turn an item that is
    # done, or that a person reviewed, into a failed one.
    item = add_item(
        db, status=status, changed=EARLIER, human_reviewed=reviewed, sentiment="neutral"
    )
    before = row(db, item)
    dlq = RecordingQueue()
    messages = dlq.deliver(item)

    assert drain(db, dlq, now=NOW, visibility_seconds=120) == 0

    assert row(db, item) == before
    assert dlq.deleted == messages


def test_invalid_bodies_are_deleted(db: Engine) -> None:
    dlq = RecordingQueue()
    messages = [make_message("{}")]
    dlq.to_receive.extend(messages)
    assert drain(db, dlq, now=NOW, visibility_seconds=120) == 0
    assert dlq.deleted == messages


def test_a_long_dead_letter_queue_is_drained_in_rounds(db: Engine) -> None:
    ids = [add_item(db, f"Item {i}", status="queued", changed=EARLIER) for i in range(25)]
    dlq = RecordingQueue()
    dlq.deliver(*ids)
    assert drain(db, dlq, now=NOW, visibility_seconds=120) == 25
    assert len(dlq.deleted) == 25
