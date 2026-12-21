"""The dispatcher against MySQL 9.7: the outbox, the stale sweep, the locks."""

import threading
from datetime import timedelta

import pytest
from sqlalchemy import Engine

from feedback_insights.worker.dispatch import dispatch
from tests.memory_queue import RecordingQueue
from tests.worker_support import NOW, add_item, add_items, row, statuses

pytestmark = pytest.mark.mysql

STALE = 30


def test_new_items_are_sent_once_and_marked_queued(db: Engine) -> None:
    ids = add_items(db, 25)
    queue = RecordingQueue()

    result = dispatch(db, queue, now=NOW, stale_minutes=STALE)

    assert (result.new, result.stale, result.unsent) == (25, 0, 0)
    assert queue.sent_ids() == ids  # oldest first, each once
    assert queue.send_calls == 3  # batches of at most 10
    assert statuses(db, ids) == ["queued"] * 25
    assert row(db, ids[0])["status_changed_at"] == NOW

    # The next round finds nothing to send.
    assert dispatch(db, queue, now=NOW, stale_minutes=STALE).new == 0
    assert len(queue.sent) == 25


def test_only_new_and_stale_items_are_sent(db: Engine) -> None:
    old = NOW - timedelta(minutes=STALE + 1)
    fresh = NOW - timedelta(minutes=STALE - 1)
    stale_queued = add_item(db, status="queued", changed=old)
    stale_processing = add_item(db, status="processing", changed=old)
    fresh_queued = add_item(db, status="queued", changed=fresh)
    fresh_processing = add_item(db, status="processing", changed=fresh)
    done = add_item(db, status="done", changed=old)
    failed = add_item(db, status="failed", changed=old)
    reviewed = add_item(db, status="queued", changed=old, human_reviewed=True)
    new = add_item(db)
    queue = RecordingQueue()

    result = dispatch(db, queue, now=NOW, stale_minutes=STALE)

    assert sorted(queue.sent_ids()) == sorted([stale_queued, stale_processing, new])
    assert (result.new, result.stale) == (1, 2)
    assert statuses(db, [stale_queued, stale_processing, new]) == ["queued"] * 3
    assert row(db, stale_processing)["status_changed_at"] == NOW
    # Untouched: a live message may still arrive, or there is nothing to do.
    assert statuses(db, [fresh_queued, fresh_processing, done, failed, reviewed]) == [
        "queued",
        "processing",
        "done",
        "failed",
        "queued",
    ]


def test_a_failing_send_stops_the_round_and_marks_only_what_was_sent(db: Engine) -> None:
    ids = add_items(db, 30)
    queue = RecordingQueue(fail_send_call=2)

    result = dispatch(db, queue, now=NOW, stale_minutes=STALE)

    # The third call is never made: the rows are locked while we send.
    assert queue.send_calls == 2
    assert (result.new, result.unsent) == (10, 20)
    assert statuses(db, ids) == ["queued"] * 10 + ["new"] * 20

    queue.fail_send_call = None
    dispatch(db, queue, now=NOW, stale_minutes=STALE)
    assert sorted(queue.sent_ids()) == ids


def test_items_the_queue_refuses_stay_new(db: Engine) -> None:
    ids = add_items(db, 3)
    queue = RecordingQueue(refuse={str(ids[1])})

    result = dispatch(db, queue, now=NOW, stale_minutes=STALE)

    assert (result.new, result.unsent) == (2, 1)
    assert statuses(db, ids) == ["queued", "new", "queued"]


def test_a_crash_after_the_send_leaves_the_items_new(db: Engine) -> None:
    # The message went out, the commit did not happen: the item is sent again
    # next round. A duplicate message, never a lost one (the claim handles the
    # duplicate, see test_worker_process.py).
    [item] = add_items(db, 1)
    queue = RecordingQueue()

    def crash_after_send() -> None:
        queue.on_send = None
        queue.sent.append(f'{{"feedbackId": {item}}}')
        raise RuntimeError("killed")

    queue.on_send = crash_after_send
    with pytest.raises(RuntimeError):
        dispatch(db, queue, now=NOW, stale_minutes=STALE)
    assert statuses(db, [item]) == ["new"]

    dispatch(db, queue, now=NOW, stale_minutes=STALE)
    assert queue.sent_ids() == [item, item]
    assert statuses(db, [item]) == ["queued"]


def test_two_dispatchers_never_pick_the_same_item(db: Engine) -> None:
    ids = add_items(db, 20)
    inside_send = threading.Event()
    go_on = threading.Event()
    first = RecordingQueue()

    def hold() -> None:
        # The first dispatcher holds its rows locked while "sending".
        first.on_send = None
        inside_send.set()
        assert go_on.wait(10)

    first.on_send = hold
    thread = threading.Thread(
        target=dispatch, args=(db, first), kwargs={"now": NOW, "stale_minutes": STALE, "limit": 10}
    )
    thread.start()
    assert inside_send.wait(10)

    second = RecordingQueue()
    # SKIP LOCKED: it neither waits for nor takes the first one's rows.
    dispatch(db, second, now=NOW, stale_minutes=STALE, limit=10)
    go_on.set()
    thread.join(10)

    assert set(first.sent_ids()).isdisjoint(second.sent_ids())
    assert sorted(first.sent_ids() + second.sent_ids()) == ids
    assert statuses(db, ids) == ["queued"] * 20


def test_a_dispatcher_does_not_block_an_insert(db: Engine) -> None:
    # An import must be able to add rows while a dispatcher is sending. (This
    # passes under REPEATABLE READ too: the LIMIT ends the locked range before
    # the new row's place. READ COMMITTED makes sure of it, see dispatch.py.)
    add_items(db, 3)
    inside_send = threading.Event()
    go_on = threading.Event()
    queue = RecordingQueue()

    def hold() -> None:
        queue.on_send = None
        inside_send.set()
        assert go_on.wait(10)

    queue.on_send = hold
    thread = threading.Thread(
        target=dispatch, args=(db, queue), kwargs={"now": NOW, "stale_minutes": STALE}
    )
    thread.start()
    assert inside_send.wait(10)
    try:
        # A lock wait would block here until innodb_lock_wait_timeout (50 s).
        added = add_item(db, "Inserted while the dispatcher sends.")
    finally:
        go_on.set()
        thread.join(10)
    assert statuses(db, [added]) == ["new"]
