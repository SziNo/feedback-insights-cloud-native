"""Processing a received batch against MySQL 9.7: the claim (idempotency), the
write, and what happens to each message."""

from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import Engine, text

from feedback_insights.ai.fake import tag_one
from feedback_insights.ai.schema import ItemIn
from feedback_insights.db import begin_read_committed
from feedback_insights.queue.base import Message
from feedback_insights.vocabulary import Channel
from feedback_insights.worker.dispatch import dispatch
from feedback_insights.worker.process import (
    BatchOutcome,
    ProviderUnavailableError,
    _write_tags,
    process_batch,
)
from tests.memory_queue import RecordingQueue, make_message
from tests.worker_support import (
    NOW,
    Clock,
    CountingProvider,
    add_item,
    add_items,
    add_topic,
    row,
    statuses,
    topics,
)

pytestmark = pytest.mark.mysql

VISIBILITY = 120


def run(
    db: Engine,
    queue: RecordingQueue,
    provider: CountingProvider,
    messages: list[Message],
    clock: Clock | None = None,
) -> BatchOutcome:
    clock = clock or Clock()
    return process_batch(
        db,
        queue,
        provider,
        messages,
        received_at=clock(),
        clock=clock,
        visibility_seconds=VISIBILITY,
        batch_size=10,
        mask=True,
    )


def test_queued_items_are_tagged_and_their_messages_deleted(db: Engine) -> None:
    ids = add_items(db, 3, status="queued", changed=NOW)
    queue = RecordingQueue()
    messages = queue.deliver(*ids)
    provider = CountingProvider()

    outcome = run(db, queue, provider, messages)

    assert (outcome.done, outcome.retry, outcome.skipped, outcome.busy) == (3, 0, 0, 0)
    assert queue.deleted == messages
    assert provider.tagged == [str(i) for i in ids]  # one call for the batch
    item = row(db, ids[0])
    assert item["status"] == "done"
    assert item["sentiment"] == "negative"
    assert isinstance(item["sentiment_score"], Decimal)
    assert item["urgency"] is not None
    assert item["summary"]
    assert (item["model_id"], item["prompt_version"]) == ("fake", "fake-1")
    assert item["processed_at"] == NOW
    assert item["status_changed_at"] == NOW
    assert item["last_error"] is None
    assert ("delivery", "ai") in topics(db, ids[0])


def test_the_provider_gets_masked_text_and_no_rating(db: Engine) -> None:
    item = add_item(db, "Call me on +44 20 7946 0039, the parcel is late.", status="queued")
    queue = RecordingQueue()
    seen: list[str] = []
    provider = CountingProvider()
    original = provider._fake.tag

    def spy(items):  # type: ignore[no-untyped-def]
        seen.extend(i.text for i in items)
        return original(items)

    provider._fake.tag = spy  # type: ignore[method-assign]
    run(db, queue, provider, queue.deliver(item))
    assert seen == ["Call me on [phone], the parcel is late."]
    # The database keeps the original: the team needs it to answer.
    assert "+44" in row(db, item)["text"]


@pytest.mark.parametrize(
    ("status", "reviewed"),
    [("done", False), ("failed", False), ("new", False), ("queued", True), ("done", True)],
)
def test_items_with_nothing_to_do_are_skipped_and_their_message_deleted(
    db: Engine, status: str, reviewed: bool
) -> None:
    item = add_item(
        db,
        status=status,
        changed=NOW - timedelta(hours=1),
        human_reviewed=reviewed,
        sentiment="positive",
        summary="A person's summary.",
    )
    before = row(db, item)
    queue = RecordingQueue()
    messages = queue.deliver(item)
    provider = CountingProvider()

    outcome = run(db, queue, provider, messages)

    assert outcome.skipped == 1
    assert provider.tagged == []
    assert queue.deleted == messages
    assert row(db, item) == before


def test_a_message_for_a_deleted_item_is_deleted(db: Engine) -> None:
    queue = RecordingQueue()
    messages = queue.deliver(999_999)
    outcome = run(db, queue, CountingProvider(), messages)
    assert outcome.skipped == 1
    assert queue.deleted == messages


def test_an_invalid_body_is_deleted(db: Engine) -> None:
    queue = RecordingQueue()
    messages = [make_message("not json"), make_message('{"feedbackId": true}')]
    outcome = run(db, queue, CountingProvider(), messages)
    assert outcome.invalid == 2
    assert queue.deleted == messages


def test_a_live_claim_of_another_worker_is_left_alone(db: Engine) -> None:
    # A duplicate message arrives while another worker tags the item.
    item = add_item(db, status="processing", changed=NOW - timedelta(seconds=VISIBILITY - 5))
    queue = RecordingQueue()
    provider = CountingProvider()

    outcome = run(db, queue, provider, queue.deliver(item))

    assert outcome.busy == 1
    assert provider.tagged == []
    # Not deleted and not handed back: it returns after the visibility timeout,
    # when the other worker is done, and is then deleted as done.
    assert queue.deleted == []
    assert queue.released == []
    assert statuses(db, [item]) == ["processing"]


@pytest.mark.parametrize(("age", "taken_over"), [(VISIBILITY, True), (VISIBILITY - 1, False)])
def test_a_claim_is_dead_once_the_visibility_timeout_has_passed(
    db: Engine, age: int, taken_over: bool
) -> None:
    # A redelivery comes at least the visibility timeout after the receive, and
    # the claim is stamped with the receive time: exactly that old is dead.
    item = add_item(db, status="processing", changed=NOW - timedelta(seconds=age))
    queue = RecordingQueue()

    outcome = run(db, queue, CountingProvider(), queue.deliver(item, receive_count=2))

    assert (outcome.done, outcome.busy) == ((1, 0) if taken_over else (0, 1))
    assert statuses(db, [item]) == (["done"] if taken_over else ["processing"])


def test_the_claim_is_stamped_with_the_receive_time(db: Engine) -> None:
    item = add_item(db, status="queued")
    queue = RecordingQueue()
    clock = Clock()
    seen: list[object] = []

    def look() -> None:
        seen.append(row(db, item)["status_changed_at"])

    received_at = clock()
    clock.advance(seconds=3)  # the receive's long poll took a while
    process_batch(
        db,
        queue,
        CountingProvider(during=look),
        queue.deliver(item),
        received_at=received_at,
        clock=clock,
        visibility_seconds=VISIBILITY,
        batch_size=10,
        mask=True,
    )
    assert seen == [received_at]


def test_two_workers_writing_different_items_do_not_wait_for_each_other(db: Engine) -> None:
    # The first two-worker run deadlocked: under REPEATABLE READ, deleting an
    # item's (absent) AI topics locked the gap the other worker inserted into.
    first, second = add_items(db, 2, status="processing", changed=NOW)
    tags = tag_one(ItemIn(id="x", text="The parcel was late.", channel=Channel.EMAIL))
    provider = CountingProvider()
    with begin_read_committed(db) as a:
        topic_ids = {
            code: topic_id for code, topic_id in a.execute(text("SELECT code, id FROM topic"))
        }
        assert _write_tags(a, first, tags, NOW, NOW, provider, topic_ids)
        # The first transaction is still open. The second must not wait for it
        # (with a gap lock it would, and fail after 2 seconds).
        with begin_read_committed(db) as b:
            b.execute(text("SET SESSION innodb_lock_wait_timeout = 2"))
            try:
                assert _write_tags(b, second, tags, NOW, NOW, provider, topic_ids)
            finally:
                b.execute(text("SET SESSION innodb_lock_wait_timeout = DEFAULT"))
    assert statuses(db, [first, second]) == ["done", "done"]


def test_a_duplicate_message_after_the_first_is_done_changes_nothing(db: Engine) -> None:
    # The dispatcher crashed after sending and before its commit, so the item was
    # sent twice (see test_worker_dispatch.py). The provider runs once.
    [item] = add_items(db, 1)
    queue = RecordingQueue()
    dispatch(db, queue, now=NOW, stale_minutes=30)
    queue.sent.append(queue.sent[0])
    provider = CountingProvider()

    first = run(db, queue, provider, queue.deliver(item))
    after_first = row(db, item)
    clock = Clock()
    clock.advance(seconds=10)
    second = run(db, queue, provider, queue.deliver(item), clock)

    assert (first.done, second.skipped) == (1, 1)
    assert provider.tagged == [str(item)]
    assert row(db, item) == after_first
    assert len(queue.deleted) == 2


def test_the_same_item_twice_in_one_receive_is_tagged_once(db: Engine) -> None:
    item = add_item(db, status="queued")
    queue = RecordingQueue()
    first, copy = queue.deliver(item, item)
    provider = CountingProvider()

    outcome = run(db, queue, provider, [first, copy])

    assert (outcome.done, outcome.busy) == (1, 1)
    assert provider.tagged == [str(item)]
    assert queue.deleted == [first]


def test_a_failed_item_goes_back_to_queued_and_its_message_stays(db: Engine) -> None:
    good, bad = add_items(db, 2, status="queued")
    queue = RecordingQueue()
    good_msg, bad_msg = queue.deliver(good, bad)

    outcome = run(db, queue, CountingProvider(fail_ids={str(bad)}), [good_msg, bad_msg])

    assert (outcome.done, outcome.retry) == (1, 1)
    # Only the good one is deleted; SQS delivers the bad one again, and after the
    # last delivery moves it to the dead-letter queue.
    assert queue.deleted == [good_msg]
    failed = row(db, bad)
    assert failed["status"] == "queued"
    assert failed["last_error"] == "invalid_enum: sentiment"
    assert failed["sentiment"] is None


def test_a_failed_provider_call_retries_the_whole_batch(db: Engine) -> None:
    ids = add_items(db, 3, status="queued")
    queue = RecordingQueue()

    outcome = run(db, queue, CountingProvider(raise_error=True), queue.deliver(*ids))

    assert outcome.retry == 3
    assert queue.deleted == []
    assert statuses(db, ids) == ["queued"] * 3
    assert row(db, ids[0])["last_error"] == "batch_failed: throttled"


def test_a_refusing_provider_puts_the_items_back_and_stops_the_round(db: Engine) -> None:
    # Access denied: no retry helps. The items go back to queued with the
    # reason, their messages stay, and the loop is told to back off.
    ids = add_items(db, 3, status="queued")
    queue = RecordingQueue()
    skipped = add_item(db, status="done")
    messages = queue.deliver(*ids, skipped)

    with pytest.raises(ProviderUnavailableError, match="AccessDeniedException"):
        run(db, queue, CountingProvider(raise_error=True, retryable=False), messages)

    assert statuses(db, ids) == ["queued"] * 3
    assert row(db, ids[0])["last_error"] == "batch_failed: bedrock: AccessDeniedException"
    # The message of the item with nothing to do is still deleted.
    assert queue.deleted == [messages[3]]


def test_a_retry_succeeds_later(db: Engine) -> None:
    item = add_item(db, status="queued")
    queue = RecordingQueue()
    run(db, queue, CountingProvider(raise_error=True), queue.deliver(item))
    clock = Clock()
    clock.advance(seconds=VISIBILITY)

    outcome = run(db, queue, CountingProvider(), queue.deliver(item, receive_count=2), clock)

    assert outcome.done == 1
    assert row(db, item)["last_error"] is None


def test_a_review_by_a_person_during_the_call_wins(db: Engine) -> None:
    item = add_item(db, status="queued")
    queue = RecordingQueue()

    def person_corrects() -> None:
        with db.begin() as conn:
            conn.execute(
                text(
                    "UPDATE feedback SET human_reviewed = true, sentiment = 'positive',"
                    " summary = 'Checked by a person.' WHERE id = :id"
                ),
                {"id": item},
            )

    messages = queue.deliver(item)
    outcome = run(db, queue, CountingProvider(during=person_corrects), messages)

    assert outcome.skipped == 1
    corrected = row(db, item)
    assert (corrected["sentiment"], corrected["summary"]) == ("positive", "Checked by a person.")
    assert corrected["model_id"] is None
    assert topics(db, item) == set()
    assert queue.deleted == messages


def test_a_lost_claim_writes_nothing(db: Engine) -> None:
    # Another worker took the item over meanwhile (a new claim time).
    item = add_item(db, status="queued")
    queue = RecordingQueue()

    def taken_over() -> None:
        with db.begin() as conn:
            conn.execute(
                text("UPDATE feedback SET status_changed_at = :t WHERE id = :id"),
                {"t": NOW + timedelta(minutes=3), "id": item},
            )

    outcome = run(db, queue, CountingProvider(during=taken_over), queue.deliver(item))

    assert outcome.skipped == 1
    assert row(db, item)["sentiment"] is None


def test_ai_topics_are_replaced_and_human_topics_kept(db: Engine) -> None:
    item = add_item(db, "The parcel was late and the battery died.", status="queued")
    add_topic(db, item, "price", "ai")  # an old AI tag: replaced
    add_topic(db, item, "warranty", "human")  # a person's tag: kept
    add_topic(db, item, "battery", "human")  # the AI finds it too: not added twice
    queue = RecordingQueue()

    run(db, queue, CountingProvider(), queue.deliver(item))

    assert topics(db, item) == {("delivery", "ai"), ("warranty", "human"), ("battery", "human")}
