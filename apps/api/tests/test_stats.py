"""The dashboard's numbers (GET /api/stats), against MySQL 9.7."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from feedback_insights.vocabulary import (
    Channel,
    Role,
    Sentiment,
    Status,
    TopicCode,
    TopicSource,
    Urgency,
)
from tests.conftest import add_user, log_in
from tests.test_feedback import add_item

pytestmark = pytest.mark.mysql

NewClient = Callable[..., TestClient]
AI = TopicSource.AI


@pytest.fixture
def analyst(db: Engine, new_client: NewClient) -> TestClient:
    add_user(db, "anna", role=Role.ANALYST)
    client = new_client()
    log_in(client, "anna")
    return client


def stats(client: TestClient, **params: Any) -> dict[str, Any]:
    response = client.get("/api/stats", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def tagged(
    engine: Engine,
    when: datetime,
    sentiment: Sentiment,
    text_: str = "Some feedback",
    **fields: Any,
) -> int:
    values: dict[str, Any] = {
        "received_at": when,
        "status": Status.DONE,
        "sentiment": sentiment,
        "urgency": Urgency.LOW,
    }
    values.update(fields)
    return add_item(engine, text_, **values)


# --- access -------------------------------------------------------------------------


def test_the_stats_need_a_login(db: Engine, new_client: NewClient) -> None:
    assert new_client().get("/api/stats").status_code == 401


def test_a_temporary_password_must_be_changed_first(db: Engine, new_client: NewClient) -> None:
    add_user(db, "new", role=Role.ANALYST, must_change_password=True)
    client = new_client()
    log_in(client, "new")
    response = client.get("/api/stats")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "password_change_required"


# --- the numbers --------------------------------------------------------------------


def test_no_items_give_zeros_and_no_points(analyst: TestClient) -> None:
    body = stats(analyst)
    assert body["kpis"] == {
        "total": 0,
        "tagged": 0,
        "negative": 0,
        "highUrgency": 0,
        "mismatch": 0,
        "humanReviewed": 0,
    }
    assert body["sentimentOverTime"] == []
    assert body["topics"] == []
    assert body["bucket"] == "day"


def test_the_tiles_count_the_items(analyst: TestClient, db: Engine) -> None:
    day = datetime(2026, 3, 2, 10, 0)
    tagged(db, day, Sentiment.NEGATIVE, urgency=Urgency.HIGH, rating=5)  # a mismatch
    tagged(db, day, Sentiment.POSITIVE, rating=5, human_reviewed=True)
    tagged(db, day, Sentiment.NEUTRAL)
    add_item(db, received_at=day)  # new, not tagged
    assert stats(analyst)["kpis"] == {
        "total": 4,
        "tagged": 3,
        "negative": 1,
        "highUrgency": 1,
        "mismatch": 1,
        "humanReviewed": 1,
    }


def test_empty_days_inside_the_range_are_zeros(analyst: TestClient, db: Engine) -> None:
    tagged(db, datetime(2026, 3, 2, 9, 0), Sentiment.NEGATIVE)
    tagged(db, datetime(2026, 3, 2, 23, 59, 59), Sentiment.POSITIVE)
    add_item(db, received_at=datetime(2026, 3, 4, 0, 0))
    body = stats(analyst, **{"from": "2026-03-01T00:00:00Z", "to": "2026-03-06T00:00:00Z"})
    assert body["bucket"] == "day"
    points = {p["start"]: p for p in body["sentimentOverTime"]}
    # From the filter's first day to its last (the "to" midnight is excluded).
    assert list(points) == [
        "2026-03-01",
        "2026-03-02",
        "2026-03-03",
        "2026-03-04",
        "2026-03-05",
    ]
    assert points["2026-03-02"] == {
        "start": "2026-03-02",
        "positive": 1,
        "neutral": 0,
        "negative": 1,
        "untagged": 0,
    }
    assert points["2026-03-03"]["negative"] == 0
    assert points["2026-03-04"]["untagged"] == 1


def test_without_dates_the_range_is_the_data(analyst: TestClient, db: Engine) -> None:
    tagged(db, datetime(2026, 3, 2, 9, 0), Sentiment.NEGATIVE)
    tagged(db, datetime(2026, 3, 4, 9, 0), Sentiment.NEGATIVE)
    starts = [p["start"] for p in stats(analyst)["sentimentOverTime"]]
    assert starts == ["2026-03-02", "2026-03-03", "2026-03-04"]


def test_a_week_starts_on_monday_at_midnight_utc(analyst: TestClient, db: Engine) -> None:
    # 2026-03-08 is a Sunday, 2026-03-09 a Monday.
    tagged(db, datetime(2026, 3, 8, 23, 59, 59), Sentiment.NEGATIVE)
    tagged(db, datetime(2026, 3, 9, 0, 0), Sentiment.POSITIVE)
    body = stats(analyst, bucket="week")
    assert body["bucket"] == "week"
    assert [(p["start"], p["negative"], p["positive"]) for p in body["sentimentOverTime"]] == [
        ("2026-03-02", 1, 0),
        ("2026-03-09", 0, 1),
    ]


def test_auto_switches_to_weeks_past_90_days(analyst: TestClient, db: Engine) -> None:
    start = datetime(2026, 1, 5, 12, 0)  # a Monday
    tagged(db, start, Sentiment.NEUTRAL)
    tagged(db, start + timedelta(days=89), Sentiment.NEUTRAL)
    body = stats(analyst)
    assert body["bucket"] == "day"
    assert len(body["sentimentOverTime"]) == 90
    tagged(db, start + timedelta(days=90), Sentiment.NEUTRAL)
    body = stats(analyst)
    assert body["bucket"] == "week"
    assert len(body["sentimentOverTime"]) == 13
    assert sum(p["neutral"] for p in body["sentimentOverTime"]) == 3


def test_daily_points_over_a_year_are_refused(analyst: TestClient, db: Engine) -> None:
    response = analyst.get(
        "/api/stats",
        params={"from": "2025-01-01T00:00:00Z", "to": "2026-01-03T00:00:00Z", "bucket": "day"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "range_too_long"
    # A year is still fine.
    ok = analyst.get(
        "/api/stats",
        params={"from": "2025-01-01T00:00:00Z", "to": "2026-01-02T00:00:00Z", "bucket": "day"},
    )
    assert ok.status_code == 200
    assert len(ok.json()["sentimentOverTime"]) == 366


def test_topics_most_mentioned_first_with_their_sentiment(analyst: TestClient, db: Engine) -> None:
    day = datetime(2026, 3, 2, 10, 0)
    tagged(db, day, Sentiment.NEGATIVE, topics={TopicCode.DELIVERY: AI, TopicCode.PRICE: AI})
    tagged(db, day, Sentiment.NEGATIVE, topics={TopicCode.DELIVERY: AI})
    tagged(db, day, Sentiment.POSITIVE, topics={TopicCode.DELIVERY: TopicSource.HUMAN})
    tagged(db, day, Sentiment.POSITIVE, topics={TopicCode.BATTERY: AI})
    body = stats(analyst)
    assert body["topics"] == [
        {
            "code": "delivery",
            "label": "Delivery",
            "count": 3,
            "positive": 1,
            "neutral": 0,
            "negative": 2,
        },
        # Equal counts: in the order of the code, so the chart never reshuffles.
        {
            "code": "battery",
            "label": "Battery",
            "count": 1,
            "positive": 1,
            "neutral": 0,
            "negative": 0,
        },
        {"code": "price", "label": "Price", "count": 1, "positive": 0, "neutral": 0, "negative": 1},
    ]


# --- the same items as the list -----------------------------------------------------


@pytest.fixture
def mixed(db: Engine) -> None:
    """Items with every kind of value, spread over three weeks."""
    start = datetime(2026, 3, 2, 8, 0)
    sentiments = [Sentiment.POSITIVE, Sentiment.NEUTRAL, Sentiment.NEGATIVE, None]
    channels = list(Channel)
    topics = list(TopicCode)
    words = ["battery drains fast", "late delivery", "great price", "app keeps crashing"]
    for i in range(48):
        sentiment = sentiments[i % 4]
        fields: dict[str, Any] = {
            "received_at": start + timedelta(hours=11 * i),
            "channel": channels[i % len(channels)],
            "product": f"Product {i % 3}",
            "rating": (i % 5) + 1 if i % 6 else None,
        }
        if sentiment is not None:
            fields |= {
                "status": Status.DONE,
                "sentiment": sentiment,
                "urgency": [Urgency.LOW, Urgency.MEDIUM, Urgency.HIGH][i % 3],
                "human_reviewed": i % 7 == 0,
                "topics": {topics[i % len(topics)]: AI, topics[(i + 3) % len(topics)]: AI},
            }
        add_item(db, f"Item {i}: {words[i % 4]}", **fields)


FILTERS: list[dict[str, Any]] = [
    {},
    {"channel": ["email", "chat"]},
    {"product": "Product 1"},
    {"from": "2026-03-05T00:00:00Z", "to": "2026-03-12T00:00:00Z"},
    {"sentiment": "negative"},
    {"topic": ["delivery", "battery"]},
    {"humanReviewed": "false"},
    {"mismatch": "true"},
    {"q": "battery"},
    {"q": "delivery", "channel": "email", "urgency": "high"},
]

# Each tile, and the list filter that shows its items.
TILES = {
    "tagged": {"status": "done"},
    "negative": {"sentiment": "negative"},
    "highUrgency": {"urgency": "high"},
    "mismatch": {"mismatch": "true"},
    "humanReviewed": {"humanReviewed": "true"},
}


def narrowed(params: dict[str, Any], extra: dict[str, str]) -> dict[str, Any] | None:
    """Both filters at once, as list parameters; None when nothing can match
    (sentiment=negative and sentiment=positive)."""
    combined = dict(params)
    for key, value in extra.items():
        if key in combined:
            before = combined[key]
            values = set(before) if isinstance(before, list) else {before}
            if value not in values:
                return None
        combined[key] = value
    return combined


def list_total(client: TestClient, params: dict[str, Any] | None) -> int:
    if params is None:
        return 0
    response = client.get("/api/feedback", params=params)
    assert response.status_code == 200, response.text
    total: int = response.json()["total"]
    return total


@pytest.mark.parametrize("params", FILTERS, ids=lambda p: "&".join(p) or "none")
def test_every_number_is_what_the_list_shows(
    analyst: TestClient, mixed: None, params: dict[str, Any]
) -> None:
    body = stats(analyst, **params)
    assert body["kpis"]["total"] == list_total(analyst, params)
    for tile, extra in TILES.items():
        assert body["kpis"][tile] == list_total(analyst, narrowed(params, extra)), tile
    for topic in body["topics"]:
        assert topic["count"] == list_total(analyst, narrowed(params, {"topic": topic["code"]}))
    points = body["sentimentOverTime"]
    for sentiment in ("positive", "neutral", "negative"):
        in_points = sum(p[sentiment] for p in points)
        assert in_points == list_total(analyst, narrowed(params, {"sentiment": sentiment})), (
            sentiment
        )
    assert sum(p["untagged"] for p in points) + body["kpis"]["tagged"] == body["kpis"]["total"]


def test_a_topic_filter_shows_only_its_topics(analyst: TestClient, mixed: None) -> None:
    codes = [t["code"] for t in stats(analyst, topic=["delivery", "battery"])["topics"]]
    assert sorted(codes) == ["battery", "delivery"]


def test_the_filters_are_the_lists_own(analyst: TestClient, mixed: None) -> None:
    # The list's validation comes with its dependency.
    response = analyst.get("/api/stats", params={"channel": "pigeon"})
    assert response.status_code == 422
    response = analyst.get("/api/stats", params={"q": "!!"})
    assert response.json()["error"]["code"] == "bad_search"
