"""The feedback list, its filters, the free-text search, one item, and the export,
against MySQL 9.7."""

import csv
import io
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session

from feedback_insights.feedback.query import (
    FT_STOPWORDS,
    FeedbackFilter,
    SortKey,
    fulltext_query,
)
from feedback_insights.imports.service import run_import
from feedback_insights.models import ExportLog, Feedback, FeedbackTopic
from feedback_insights.routes.feedback import EXPORT_BATCH, _csv_lines
from feedback_insights.vocabulary import (
    TOPIC_LABELS,
    Channel,
    ImportSource,
    Role,
    Sentiment,
    Status,
    TopicCode,
    TopicSource,
    Urgency,
)
from tests.conftest import add_user, log_in

pytestmark = pytest.mark.mysql

SAMPLE = Path(__file__).parent.parent / "sample-data"
NewClient = Callable[..., TestClient]
TOPIC_IDS = {code: i for i, code in enumerate(TOPIC_LABELS, 1)}


@pytest.fixture
def analyst(db: Engine, new_client: NewClient) -> TestClient:
    add_user(db, "anna", role=Role.ANALYST)
    client = new_client()
    log_in(client, "anna")
    return client


def add_item(engine: Engine, text_: str = "Some feedback", **fields: Any) -> int:
    topics: dict[TopicCode, TopicSource] = fields.pop("topics", {})
    values: dict[str, Any] = {
        "channel": Channel.EMAIL,
        "received_at": datetime(2026, 3, 2, 10, 0),
        "text": text_,
    }
    values.update(fields)
    with Session(engine) as session:
        item = Feedback(**values)
        session.add(item)
        session.flush()
        for code, source in topics.items():
            session.add(
                FeedbackTopic(
                    feedback_id=item.id,
                    topic_id=TOPIC_IDS[code],
                    source=source,
                    confidence=Decimal("0.9") if source is TopicSource.AI else None,
                )
            )
        session.commit()
        return item.id


def ids(response: Any) -> list[int]:
    assert response.status_code == 200, response.text
    return [i["id"] for i in response.json()["items"]]


# --- access -------------------------------------------------------------------------


def test_the_list_needs_a_login(db: Engine, new_client: NewClient) -> None:
    response = new_client().get("/api/feedback")
    assert response.status_code == 401


def test_an_analyst_sees_the_list_with_its_total(analyst: TestClient, db: Engine) -> None:
    for i in range(3):
        add_item(db, f"Item {i}")
    body = analyst.get("/api/feedback").json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["pageSize"] == 25
    item = body["items"][0]
    assert set(item) == {
        "id",
        "externalId",
        "channel",
        "product",
        "receivedAt",
        "rating",
        "status",
        "sentiment",
        "sentimentScore",
        "urgency",
        "summary",
        "humanReviewed",
        "topics",
        "excerpt",
    }
    assert item["receivedAt"] == "2026-03-02T10:00:00Z"


# --- filters ------------------------------------------------------------------------


def test_filter_by_channel_one_or_several(analyst: TestClient, db: Engine) -> None:
    email = add_item(db, channel=Channel.EMAIL)
    chat = add_item(db, channel=Channel.CHAT)
    add_item(db, channel=Channel.SURVEY, rating=3)
    assert ids(analyst.get("/api/feedback", params={"channel": "chat"})) == [chat]
    both = analyst.get("/api/feedback", params=[("channel", "chat"), ("channel", "email")])
    assert sorted(ids(both)) == sorted([email, chat])


def test_an_unknown_filter_value_is_a_422(analyst: TestClient, db: Engine) -> None:
    assert analyst.get("/api/feedback", params={"channel": "fax"}).status_code == 422


def test_filter_by_product_sentiment_urgency_and_status(analyst: TestClient, db: Engine) -> None:
    target = add_item(
        db,
        product="Phone",
        sentiment=Sentiment.NEGATIVE,
        urgency=Urgency.HIGH,
        status=Status.DONE,
    )
    add_item(db, product="Phone", sentiment=Sentiment.POSITIVE, urgency=Urgency.HIGH)
    add_item(db, product="Laptop", sentiment=Sentiment.NEGATIVE, urgency=Urgency.HIGH)
    add_item(db, product="Phone", sentiment=Sentiment.NEGATIVE, urgency=Urgency.LOW)
    params = {"product": "Phone", "sentiment": "negative", "urgency": "high", "status": "done"}
    assert ids(analyst.get("/api/feedback", params=params)) == [target]


def test_filter_by_topic_means_any_of_them(analyst: TestClient, db: Engine) -> None:
    delivery = add_item(db, topics={TopicCode.DELIVERY: TopicSource.AI})
    both = add_item(
        db, topics={TopicCode.DELIVERY: TopicSource.AI, TopicCode.RETURNS: TopicSource.HUMAN}
    )
    returns = add_item(db, topics={TopicCode.RETURNS: TopicSource.AI})
    add_item(db, topics={TopicCode.PRICE: TopicSource.AI})
    add_item(db)
    found = analyst.get("/api/feedback", params=[("topic", "delivery"), ("topic", "returns")])
    assert sorted(ids(found)) == sorted([delivery, both, returns])
    item = next(i for i in found.json()["items"] if i["id"] == both)
    assert item["topics"] == ["delivery", "returns"]


def test_filter_by_human_review(analyst: TestClient, db: Engine) -> None:
    reviewed = add_item(db, human_reviewed=True)
    add_item(db)
    assert ids(analyst.get("/api/feedback", params={"humanReviewed": "true"})) == [reviewed]


def test_the_date_range_includes_from_and_excludes_to(analyst: TestClient, db: Engine) -> None:
    add_item(db, received_at=datetime(2026, 2, 28, 23, 59))
    first = add_item(db, received_at=datetime(2026, 3, 1, 0, 0))
    last = add_item(db, received_at=datetime(2026, 3, 31, 23, 59))
    add_item(db, received_at=datetime(2026, 4, 1, 0, 0))
    found = analyst.get("/api/feedback", params={"from": "2026-03-01", "to": "2026-04-01"})
    assert sorted(ids(found)) == [first, last]


def test_a_time_with_a_zone_is_converted_to_utc(analyst: TestClient, db: Engine) -> None:
    item = add_item(db, received_at=datetime(2026, 3, 1, 9, 30))
    # 10:00 in Budapest (UTC+1 in March) is 09:00 UTC: the item at 09:30 is after it.
    params = {"from": "2026-03-01T10:00:00+01:00", "to": "2026-03-01T10:31:00+01:00"}
    assert ids(analyst.get("/api/feedback", params=params)) == [item]


# --- the mismatch list --------------------------------------------------------------


def test_mismatch_finds_exactly_the_planted_cases(analyst: TestClient, db: Engine) -> None:
    # The import, then the sentiment the generator intended (as if the AI had
    # tagged every item right): the mismatch list must then be exactly the
    # items the generator planted as mismatches, and nothing else.
    run_import(
        db,
        (SAMPLE / "feedback.csv").read_bytes(),
        now=datetime(2026, 12, 20),
        max_rows=50_000,
        source=ImportSource.CLI,
    )
    with (SAMPLE / "ground_truth.csv").open(newline="") as file:
        truth = list(csv.DictReader(file))
    with Session(db) as session:
        for sentiment in Sentiment:
            ext_ids = [r["external_id"] for r in truth if r["sentiment"] == sentiment]
            session.execute(
                update(Feedback)
                .where(Feedback.external_id.in_(ext_ids))
                .values(sentiment=sentiment)
            )
        session.commit()
        id_by_ext = {
            ext: id_ for ext, id_ in session.execute(select(Feedback.external_id, Feedback.id))
        }
    planted = {id_by_ext[r["external_id"]] for r in truth if r["kind"] == "mismatch"}

    found: set[int] = set()
    page = 1
    while True:
        body = analyst.get(
            "/api/feedback", params={"mismatch": "true", "pageSize": 100, "page": page}
        ).json()
        found |= {i["id"] for i in body["items"]}
        if page * 100 >= body["total"]:
            break
        page += 1
    assert len(planted) == 125
    assert found == planted


def test_items_without_a_rating_or_tags_are_never_a_mismatch(
    analyst: TestClient, db: Engine
) -> None:
    hit = add_item(db, channel=Channel.SURVEY, rating=5, sentiment=Sentiment.NEGATIVE)
    add_item(db, channel=Channel.SURVEY, rating=5)  # not tagged yet
    add_item(db, sentiment=Sentiment.NEGATIVE)  # no rating
    add_item(db, channel=Channel.SURVEY, rating=3, sentiment=Sentiment.NEGATIVE)
    add_item(db, channel=Channel.SURVEY, rating=1, sentiment=Sentiment.NEGATIVE)
    low = add_item(db, channel=Channel.SURVEY, rating=2, sentiment=Sentiment.POSITIVE)
    assert sorted(ids(analyst.get("/api/feedback", params={"mismatch": "true"}))) == [hit, low]


# --- paging and sorting -------------------------------------------------------------


def test_paging_with_equal_dates_never_repeats_or_skips(analyst: TestClient, db: Engine) -> None:
    created = [add_item(db, f"Same time {i}") for i in range(7)]
    seen: list[int] = []
    for page in (1, 2, 3):
        seen += ids(analyst.get("/api/feedback", params={"pageSize": 3, "page": page}))
    # Newest first; equal dates fall back to the id, newest id first.
    assert seen == sorted(created, reverse=True)


def test_page_size_is_limited(analyst: TestClient, db: Engine) -> None:
    assert analyst.get("/api/feedback", params={"pageSize": 101}).status_code == 422


def test_sort_by_rating_puts_unrated_items_last(analyst: TestClient, db: Engine) -> None:
    none = add_item(db)
    five = add_item(db, channel=Channel.SURVEY, rating=5)
    one = add_item(db, channel=Channel.SURVEY, rating=1)
    assert ids(analyst.get("/api/feedback", params={"sort": "rating"})) == [one, five, none]
    assert ids(analyst.get("/api/feedback", params={"sort": "-rating"})) == [five, one, none]


def test_sort_by_relevance_needs_a_search(analyst: TestClient, db: Engine) -> None:
    response = analyst.get("/api/feedback", params={"sort": "relevance"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "bad_sort"


# --- free-text search ---------------------------------------------------------------


def test_search_needs_every_word_and_matches_prefixes(analyst: TestClient, db: Engine) -> None:
    drains = add_item(db, "The battery drains overnight.")
    add_item(db, "The battery is fine.")
    add_item(db, "My laptop drains nothing.")
    assert ids(analyst.get("/api/feedback", params={"q": "battery drain"})) == [drains]
    assert len(ids(analyst.get("/api/feedback", params={"q": "batter"}))) == 2


def test_search_ignores_stopwords_and_short_words(analyst: TestClient, db: Engine) -> None:
    # As a required word "the" would match nothing (it is not indexed), and as a
    # prefix "the*" would also match "there" and "them".
    item = add_item(db, "The battery died.")
    add_item(db, "There is a problem with them.")
    found = analyst.get("/api/feedback", params={"q": "the battery is ok"})
    assert ids(found) == [item]


def test_search_operators_typed_by_a_user_are_harmless(analyst: TestClient, db: Engine) -> None:
    item = add_item(db, "The battery died.")
    for q in ["++battery", "@3 battery", "battery (*", "-battery", '"battery', "battery*~<>"]:
        assert ids(analyst.get("/api/feedback", params={"q": q})) == [item], q


def test_a_search_with_no_usable_word_is_a_422(analyst: TestClient, db: Engine) -> None:
    response = analyst.get("/api/feedback", params={"q": "the ok !!"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "bad_search"


def test_search_sorted_by_relevance(analyst: TestClient, db: Engine) -> None:
    once = add_item(db, "battery and screen")
    many = add_item(db, "battery battery battery, the battery again")
    assert ids(analyst.get("/api/feedback", params={"q": "battery", "sort": "relevance"})) == [
        many,
        once,
    ]


def test_search_combines_with_filters(analyst: TestClient, db: Engine) -> None:
    chat = add_item(db, "Battery issue", channel=Channel.CHAT)
    add_item(db, "Battery issue", channel=Channel.EMAIL)
    assert ids(analyst.get("/api/feedback", params={"q": "battery", "channel": "chat"})) == [chat]


def test_the_stopword_list_is_the_servers(db: Engine) -> None:
    with db.connect() as conn:
        server = set(
            conn.execute(text("SELECT value FROM INFORMATION_SCHEMA.INNODB_FT_DEFAULT_STOPWORD"))
            .scalars()
            .all()
        )
        min_token = conn.execute(text("SELECT @@innodb_ft_min_token_size")).scalar()
    assert server == FT_STOPWORDS
    assert min_token == 3


def test_fulltext_query_keeps_only_words() -> None:
    assert fulltext_query("The BATTERY, the battery!! +drains-fast") == "+battery* +drains* +fast*"


# --- one item -----------------------------------------------------------------------


def test_one_item_with_its_topics(analyst: TestClient, db: Engine) -> None:
    item_id = add_item(
        db,
        "Full text " * 50,
        sentiment=Sentiment.NEGATIVE,
        sentiment_score=Decimal("-0.750"),
        topics={TopicCode.BATTERY: TopicSource.AI, TopicCode.DELIVERY: TopicSource.HUMAN},
    )
    body = analyst.get(f"/api/feedback/{item_id}").json()
    assert body["text"] == "Full text " * 50
    assert body["sentimentScore"] == -0.75
    assert body["topics"] == [
        {"code": "delivery", "label": "Delivery", "source": "human", "confidence": None},
        {"code": "battery", "label": "Battery", "source": "ai", "confidence": 0.9},
    ]
    # The list carries only the start of a long text.
    listed = analyst.get("/api/feedback").json()["items"][0]
    assert len(listed["excerpt"]) == 280
    assert listed["excerpt"].endswith("…")


def test_an_unknown_item_is_a_404(analyst: TestClient, db: Engine) -> None:
    response = analyst.get("/api/feedback/999999")
    assert response.status_code == 404


def test_export_csv_is_not_taken_for_an_item_id(analyst: TestClient, db: Engine) -> None:
    response = analyst.get("/api/feedback/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")


def test_the_topic_and_product_lists(analyst: TestClient, db: Engine) -> None:
    add_item(db, product="Phone")
    add_item(db, product="Laptop")
    add_item(db, product="Phone")
    add_item(db)
    topics = analyst.get("/api/topics").json()
    assert [t["code"] for t in topics] == [c.value for c in TOPIC_LABELS]
    assert analyst.get("/api/products").json() == ["Laptop", "Phone"]


# --- export -------------------------------------------------------------------------


def _rows(response: Any) -> list[dict[str, str]]:
    assert response.status_code == 200, response.text
    body = response.content.decode("utf-8")
    assert body.startswith("﻿")
    return list(csv.DictReader(io.StringIO(body.removeprefix("﻿"), newline="")))


def test_the_export_holds_exactly_the_filtered_list(analyst: TestClient, db: Engine) -> None:
    for i in range(5):
        add_item(db, f"Chat {i}", channel=Channel.CHAT)
    add_item(db, "An e-mail", channel=Channel.EMAIL)
    params = {"channel": "chat", "sort": "receivedAt"}
    listed = ids(analyst.get("/api/feedback", params=params))
    exported = _rows(analyst.get("/api/feedback/export.csv", params=params))
    assert [int(r["id"]) for r in exported] == listed
    assert list(exported[0]) == [
        "id",
        "external_id",
        "channel",
        "product",
        "received_at",
        "rating",
        "text",
        "status",
        "sentiment",
        "sentiment_score",
        "urgency",
        "topics",
        "summary",
        "human_reviewed",
    ]


def test_the_export_streams_more_rows_than_one_batch(analyst: TestClient, db: Engine) -> None:
    with Session(db) as session:
        session.add_all(
            Feedback(channel=Channel.CHAT, received_at=datetime(2026, 3, 2), text=f"Row {i}")
            for i in range(1203)
        )
        session.commit()
    assert len(_rows(analyst.get("/api/feedback/export.csv"))) == 1203


def test_export_cells_that_look_like_formulas_are_defused(analyst: TestClient, db: Engine) -> None:
    add_item(
        db,
        '=HYPERLINK("http://attacker.example")',
        product="@SUM(A1)",
        external_id="-2+3",
        sentiment=Sentiment.NEGATIVE,
        sentiment_score=Decimal("-0.500"),
        topics={TopicCode.PRICE: TopicSource.AI},
    )
    row = _rows(analyst.get("/api/feedback/export.csv"))[0]
    assert row["text"] == '\'=HYPERLINK("http://attacker.example")'
    assert row["product"] == "'@SUM(A1)"
    assert row["external_id"] == "'-2+3"
    # A number stays a number.
    assert row["sentiment_score"] == "-0.500"
    assert row["topics"] == "price"
    assert row["received_at"] == "2026-03-02T10:00:00Z"


def test_every_export_is_logged_with_its_filters(analyst: TestClient, db: Engine) -> None:
    add_item(db, "Battery", channel=Channel.CHAT)
    add_item(db, "Other", channel=Channel.CHAT)
    response = analyst.get("/api/feedback/export.csv", params={"channel": "chat", "q": "battery"})
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith(
        'attachment; filename="feedback-export-'
    )
    with Session(db) as session:
        log = session.scalars(select(ExportLog)).one()
        user_id = session.execute(text("SELECT id FROM app_user WHERE username = 'anna'")).scalar()
    assert log.user_id == user_id
    assert log.row_count == 1
    assert log.filters == {"channels": ["chat"], "q": "battery"}


def test_the_export_needs_a_login(db: Engine, new_client: NewClient) -> None:
    assert new_client().get("/api/feedback/export.csv").status_code == 401
    with Session(db) as session:
        assert session.scalars(select(ExportLog)).all() == []


def test_items_arriving_during_an_export_do_not_shift_its_pages(db: Engine) -> None:
    # Driven by hand, to insert between two batches: newest-first paging would
    # otherwise repeat the rows pushed down by the new ones.
    with Session(db) as session:
        session.add_all(
            Feedback(channel=Channel.CHAT, received_at=datetime(2026, 3, 2), text=f"Row {i}")
            for i in range(EXPORT_BATCH + 10)
        )
        session.commit()
    chunks = _csv_lines(db, FeedbackFilter(), SortKey.RECEIVED_AT_DESC)
    body = next(chunks)
    for i in range(20):
        add_item(db, f"Newer {i}", received_at=datetime(2026, 3, 3))
    body += b"".join(chunks)
    rows = list(csv.DictReader(io.StringIO(body.decode().removeprefix("﻿"), newline="")))
    found = [int(r["id"]) for r in rows]
    assert len(found) == EXPORT_BATCH + 10
    assert len(set(found)) == len(found)
    assert not any(r["text"].startswith("Newer") for r in rows)
