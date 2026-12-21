"""A person's correction of an item's tags, against MySQL 9.7: what is written,
what is logged, and that the AI never overwrites it."""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from feedback_insights.feedback.corrections import NewTags, correct_tags
from feedback_insights.vocabulary import Role, Sentiment, TopicCode, Urgency
from feedback_insights.worker.dispatch import dispatch
from feedback_insights.worker.process import process_batch
from tests.conftest import add_user, log_in
from tests.memory_queue import RecordingQueue
from tests.worker_support import NOW, Clock, CountingProvider, add_item, row, topics

pytestmark = pytest.mark.mysql

NewClient = Callable[..., TestClient]


@pytest.fixture
def analyst(db: Engine, new_client: NewClient) -> tuple[TestClient, dict[str, str]]:
    add_user(db, "anna", role=Role.ANALYST)
    client = new_client()
    return client, {"X-CSRF-Token": log_in(client, "anna")}


def tagged_item(db: Engine, **fields: Any) -> int:
    """An item the AI tagged: negative (-0.6), medium, delivery and price."""
    item = add_item(db, status=fields.pop("status", "done"))
    with db.begin() as conn:
        conn.execute(
            text(
                "UPDATE feedback SET sentiment = 'negative', sentiment_score = -0.6,"
                " urgency = 'medium', summary = 'Late parcel.', model_id = 'fake',"
                " prompt_version = 'fake-1' WHERE id = :id"
            ),
            {"id": item},
        )
        for code in ("delivery", "price"):
            conn.execute(
                text(
                    "INSERT INTO feedback_topic (feedback_id, topic_id, source, confidence)"
                    " SELECT :id, id, 'ai', 0.9 FROM topic WHERE code = :code"
                ),
                {"id": item, "code": code},
            )
    return item


def corrections(db: Engine, item_id: int) -> list[tuple[Any, ...]]:
    with db.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT field, old_value, new_value, model_id, prompt_version"
                " FROM tag_correction WHERE feedback_id = :id ORDER BY id"
            ),
            {"id": item_id},
        )
        return [tuple(r) for r in rows]


def confidence(db: Engine, item_id: int, code: str) -> Decimal | None:
    with db.connect() as conn:
        value: Decimal | None = conn.execute(
            text(
                "SELECT ft.confidence FROM feedback_topic ft JOIN topic t ON t.id = ft.topic_id"
                " WHERE ft.feedback_id = :id AND t.code = :code"
            ),
            {"id": item_id, "code": code},
        ).scalar()
        return value


def put_tags(analyst: tuple[TestClient, dict[str, str]], item_id: int, **body: Any) -> Any:
    client, headers = analyst
    payload = {"sentiment": "negative", "urgency": "medium", "topics": ["delivery", "price"]}
    payload.update(body)
    return client.put(f"/api/feedback/{item_id}/tags", json=payload, headers=headers)


# --- access -------------------------------------------------------------------------


def test_a_correction_needs_a_login(db: Engine, new_client: NewClient) -> None:
    item = tagged_item(db)
    response = new_client().put(
        f"/api/feedback/{item}/tags",
        json={"sentiment": "positive", "urgency": "low", "topics": []},
    )
    assert response.status_code == 401


def test_a_correction_needs_the_csrf_token(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    item = tagged_item(db)
    client, _ = analyst
    response = client.put(
        f"/api/feedback/{item}/tags",
        json={"sentiment": "positive", "urgency": "low", "topics": []},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"
    assert row(db, item)["human_reviewed"] == 0


def test_an_unknown_item_is_404(analyst: tuple[TestClient, dict[str, str]], db: Engine) -> None:
    assert put_tags(analyst, 999_999).status_code == 404
    client, _ = analyst
    assert client.get("/api/feedback/999999/corrections").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"topics": ["delivery", "price", "quality", "battery"]},  # more than three
        {"topics": ["delivery", "delivery"]},
        {"topics": ["shipping"]},
        {"sentiment": "angry"},
        {"urgency": None},
        {"summary": "A person's words."},  # not a tag: refused, not ignored
    ],
)
def test_a_bad_body_is_refused_and_changes_nothing(
    analyst: tuple[TestClient, dict[str, str]], db: Engine, body: dict[str, Any]
) -> None:
    item = tagged_item(db)
    assert put_tags(analyst, item, **body).status_code == 422
    assert row(db, item)["human_reviewed"] == 0
    assert corrections(db, item) == []


# --- what is written ----------------------------------------------------------------


def test_a_correction_writes_the_differences_and_locks_the_item(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    item = tagged_item(db)

    response = put_tags(
        analyst, item, sentiment="positive", urgency="medium", topics=["delivery", "battery"]
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["humanReviewed"] is True
    assert body["sentiment"] == "positive"
    # The AI's score belonged to the AI's sentiment.
    assert body["sentimentScore"] is None
    assert [(t["code"], t["source"], t["confidence"]) for t in body["topics"]] == [
        ("delivery", "ai", 0.9),  # kept: still the AI's, with its confidence
        ("battery", "human", None),  # added by the person
    ]
    assert topics(db, item) == {("delivery", "ai"), ("battery", "human")}
    # One row per change, with the version whose tag was replaced.
    assert corrections(db, item) == [
        ("sentiment", "negative", "positive", "fake", "fake-1"),
        ("topic", "price", None, "fake", "fake-1"),
        ("topic", None, "battery", "fake", "fake-1"),
    ]
    stored = row(db, item)
    assert stored["human_reviewed"] == 1
    # The AI's provenance stays: it says which version tagged the item first.
    assert (stored["model_id"], stored["prompt_version"]) == ("fake", "fake-1")


def test_an_unchanged_sentiment_keeps_its_score(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    item = tagged_item(db)
    put_tags(analyst, item, urgency="high")
    assert row(db, item)["sentiment_score"] == Decimal("-0.600")
    assert corrections(db, item) == [("urgency", "medium", "high", "fake", "fake-1")]


def test_a_confirmation_without_changes_locks_the_item_and_logs_nothing(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    item = tagged_item(db)
    response = put_tags(analyst, item)
    assert response.status_code == 200
    assert row(db, item)["human_reviewed"] == 1
    assert corrections(db, item) == []
    assert confidence(db, item, "price") == Decimal("0.900")


def test_the_same_correction_twice_is_logged_once(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    item = tagged_item(db)
    put_tags(analyst, item, sentiment="neutral")
    put_tags(analyst, item, sentiment="neutral")
    assert len(corrections(db, item)) == 1


def test_all_topics_can_be_removed(analyst: tuple[TestClient, dict[str, str]], db: Engine) -> None:
    item = tagged_item(db)
    assert put_tags(analyst, item, topics=[]).status_code == 200
    assert topics(db, item) == set()


def test_a_failed_item_tagged_by_hand_becomes_done(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    # A6: an item the dead-letter queue gave up on keeps its complaint out of the
    # reports until a person tags it.
    item = add_item(db, status="failed")
    with db.begin() as conn:
        conn.execute(
            text("UPDATE feedback SET last_error = 'gave up' WHERE id = :id"), {"id": item}
        )

    response = put_tags(analyst, item, sentiment="negative", urgency="high", topics=["payment"])

    assert response.status_code == 200
    stored = row(db, item)
    assert (stored["status"], stored["last_error"], stored["human_reviewed"]) == ("done", None, 1)
    assert stored["status_changed_at"] is not None
    assert corrections(db, item) == [
        ("sentiment", None, "negative", None, None),
        ("urgency", None, "high", None, None),
        ("topic", None, "payment", None, None),
    ]


def test_a_new_item_tagged_by_hand_is_never_sent_to_the_queue(
    analyst: tuple[TestClient, dict[str, str]], db: Engine
) -> None:
    item = add_item(db, status="new")
    put_tags(analyst, item, topics=["delivery"])
    queue = RecordingQueue()
    assert dispatch(db, queue, now=NOW, stale_minutes=30).new == 0
    assert queue.sent == []


def test_the_history_lists_the_changes_newest_first(
    analyst: tuple[TestClient, dict[str, str]], db: Engine, clock: Any
) -> None:
    item = tagged_item(db)
    put_tags(analyst, item, sentiment="neutral")
    clock.advance(minutes=5)
    put_tags(analyst, item, sentiment="neutral", urgency="low")

    client, _ = analyst
    history = client.get(f"/api/feedback/{item}/corrections").json()

    assert [(h["field"], h["oldValue"], h["newValue"]) for h in history] == [
        ("urgency", "medium", "low"),
        ("sentiment", "negative", "neutral"),
    ]
    assert {h["username"] for h in history} == {"anna"}
    assert history[0]["createdAt"] == "2026-12-01T09:05:00Z"
    assert set(history[0]) == {
        "id",
        "field",
        "oldValue",
        "newValue",
        "modelId",
        "promptVersion",
        "username",
        "createdAt",
    }


# --- the worker never overwrites it -------------------------------------------------


def _correct(db: Engine, item_id: int, user_id: int) -> None:
    correct_tags(
        db,
        item_id,
        NewTags(Sentiment.POSITIVE, Urgency.LOW, frozenset({TopicCode.WARRANTY})),
        user_id=user_id,
        now=NOW,
    )


def _work(db: Engine, queue: RecordingQueue, provider: CountingProvider, item_id: int) -> Any:
    clock = Clock()
    return process_batch(
        db,
        queue,
        provider,
        queue.deliver(item_id),
        received_at=clock(),
        clock=clock,
        visibility_seconds=120,
        batch_size=10,
        mask=True,
    )


def test_a_message_after_the_correction_changes_nothing(db: Engine) -> None:
    user = add_user(db, "anna")
    item = add_item(db, status="queued")
    _correct(db, item, user)

    queue = RecordingQueue()
    provider = CountingProvider()
    outcome = _work(db, queue, provider, item)

    assert outcome.skipped == 1
    assert provider.tagged == []
    assert topics(db, item) == {("warranty", "human")}
    assert row(db, item)["sentiment"] == "positive"


def test_a_correction_during_the_provider_call_wins(db: Engine) -> None:
    user = add_user(db, "anna")
    item = add_item(db, status="queued")
    queue = RecordingQueue()

    outcome = _work(db, queue, CountingProvider(during=lambda: _correct(db, item, user)), item)

    assert outcome.skipped == 1
    stored = row(db, item)
    assert (stored["sentiment"], stored["urgency"], stored["status"]) == ("positive", "low", "done")
    assert stored["model_id"] is None
    assert topics(db, item) == {("warranty", "human")}


def test_a_correction_after_the_worker_logs_the_ai_tags_it_replaced(db: Engine) -> None:
    user = add_user(db, "anna")
    item = add_item(db, status="queued")
    _work(db, RecordingQueue(), CountingProvider(), item)
    ai = row(db, item)
    ai_topics = sorted(code for code, _ in topics(db, item))

    _correct(db, item, user)

    logged = corrections(db, item)
    assert logged[0] == ("sentiment", ai["sentiment"], "positive", "fake", "fake-1")
    removed = sorted(old for field, old, new, _, _ in logged if field == "topic" and new is None)
    assert removed == ai_topics
