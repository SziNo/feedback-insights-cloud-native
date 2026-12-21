"""Helpers shared by the worker tests: items in given states, and test providers."""

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine, RowMapping, text

from feedback_insights.ai.fake import FakeProvider
from feedback_insights.ai.provider import ProviderError
from feedback_insights.ai.schema import BatchResult, ItemIn

# Whole seconds, like utc_now(): MySQL DATETIME holds no fractions, and the
# worker compares its claim time with the stored one.
NOW = datetime(2026, 12, 20, 12, 0, 0)


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


def add_item(
    engine: Engine,
    text_: str = "The parcel arrived late and the box was damaged.",
    *,
    status: str = "new",
    changed: datetime | None = None,
    human_reviewed: bool = False,
    **fields: Any,
) -> int:
    with engine.begin() as conn:
        result = conn.execute(
            text(
                "INSERT INTO feedback (channel, text, received_at, status, status_changed_at,"
                " human_reviewed, sentiment, summary)"
                " VALUES ('email', :text, :received, :status, :changed, :reviewed,"
                " :sentiment, :summary)"
            ),
            {
                "text": text_,
                "received": datetime(2026, 3, 2, 10, 0),
                "status": status,
                "changed": changed,
                "reviewed": human_reviewed,
                "sentiment": fields.get("sentiment"),
                "summary": fields.get("summary"),
            },
        )
        item_id = result.lastrowid
    assert isinstance(item_id, int)
    return item_id


def add_items(engine: Engine, n: int, **kwargs: Any) -> list[int]:
    return [add_item(engine, f"Item {i}: the delivery was late.", **kwargs) for i in range(n)]


def row(engine: Engine, item_id: int) -> RowMapping:
    with engine.connect() as conn:
        return (
            conn.execute(text("SELECT * FROM feedback WHERE id = :id"), {"id": item_id})
            .mappings()
            .one()
        )


def statuses(engine: Engine, ids: Sequence[int]) -> list[str]:
    return [row(engine, i)["status"] for i in ids]


def topics(engine: Engine, item_id: int) -> set[tuple[str, str]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT t.code, ft.source FROM feedback_topic ft JOIN topic t ON t.id = ft.topic_id"
                " WHERE ft.feedback_id = :id"
            ),
            {"id": item_id},
        )
        return {(code, source) for code, source in rows}


def add_topic(engine: Engine, item_id: int, code: str, source: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO feedback_topic (feedback_id, topic_id, source, confidence)"
                " SELECT :id, id, :source, NULL FROM topic WHERE code = :code"
            ),
            {"id": item_id, "code": code, "source": source},
        )


class CountingProvider:
    """The fake provider, counting the items it was asked to tag, with optional
    failures: some keys answered with an error, or the whole call failing, or a
    hook that runs during the call (to change the database meanwhile)."""

    def __init__(
        self,
        *,
        fail_ids: set[str] | None = None,
        raise_error: bool = False,
        retryable: bool = True,
        during: Callable[[], None] | None = None,
    ) -> None:
        self._fake = FakeProvider()
        self.model_id = self._fake.model_id
        self.prompt_version = self._fake.prompt_version
        self.tagged: list[str] = []
        self.fail_ids = fail_ids or set()
        self.raise_error = raise_error
        self.retryable = retryable
        self.during = during

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        self.tagged.extend(item.id for item in items)
        if self.during is not None:
            self.during()
        if self.raise_error:
            raise ProviderError(
                "throttled" if self.retryable else "bedrock: AccessDeniedException",
                retryable=self.retryable,
            )
        result = self._fake.tag([i for i in items if i.id not in self.fail_ids])
        result.errors.update(
            {i.id: "invalid_enum: sentiment" for i in items if i.id in self.fail_ids}
        )
        return result
