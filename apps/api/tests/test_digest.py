"""The weekly digest against MySQL 9.7: the numbers of a known week, the baseline,
the upsert, the command and the API."""

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from feedback_insights.cli import main
from feedback_insights.digest.compute import compute, last_full_week, week_start, write
from feedback_insights.settings import Settings
from tests.conftest import add_user, log_in

pytestmark = pytest.mark.mysql

MONDAY = date(2026, 11, 23)
NOW = datetime(2026, 12, 1, 6, 0)


def add(
    db: Engine,
    received: datetime,
    sentiment: str | None = "negative",
    *,
    status: str = "done",
    urgency: str = "low",
    topics: tuple[str, ...] = ("delivery",),
    rating: int | None = None,
) -> int:
    with db.begin() as conn:
        item = conn.execute(
            text(
                "INSERT INTO feedback (channel, text, received_at, status, sentiment, urgency,"
                " rating) VALUES ('survey', 'Text', :received, :status, :sentiment, :urgency,"
                " :rating)"
            ),
            {
                "received": received,
                "status": status,
                "sentiment": sentiment,
                "urgency": urgency,
                "rating": rating,
            },
        ).lastrowid
        for code in topics:
            conn.execute(
                text(
                    "INSERT INTO feedback_topic (feedback_id, topic_id, source)"
                    " SELECT :id, id, 'ai' FROM topic WHERE code = :code"
                ),
                {"id": item, "code": code},
            )
    assert isinstance(item, int)
    return item


def at(monday: date, day: int = 0, hour: int = 12) -> datetime:
    return datetime.combine(monday, datetime.min.time()) + timedelta(days=day, hours=hour)


def known_weeks(db: Engine) -> None:
    """Four baseline weeks of 10 delivery items (4 negative, 1 high), then a week
    of 15 (9 negative, 2 high, 1 mismatch) and one untagged item."""
    for back in range(1, 5):
        monday = MONDAY - timedelta(weeks=back)
        for i in range(10):
            add(
                db,
                at(monday, i % 7),
                "negative" if i < 4 else "positive",
                urgency="high" if i == 0 else "low",
            )
    for i in range(15):
        add(
            db,
            at(MONDAY, i % 7),
            "negative" if i < 9 else "positive",
            urgency="high" if i < 2 else "low",
            rating=5 if i == 0 else None,
        )
    add(db, at(MONDAY, 6, 23), None, status="new", topics=())
    # Just outside the window, on both sides.
    add(db, at(MONDAY, 7, 0), "negative")
    add(db, at(MONDAY - timedelta(weeks=4), 0, 0) - timedelta(seconds=1), "negative")


def test_week_start_and_the_last_full_week() -> None:
    assert week_start(date(2026, 11, 29)) == MONDAY  # a Sunday
    assert week_start(MONDAY) == MONDAY
    assert last_full_week(date(2026, 12, 1)) == MONDAY
    assert last_full_week(date(2026, 11, 30)) == MONDAY  # Monday: the week just ended


def test_the_numbers_of_a_known_week(db: Engine) -> None:
    known_weeks(db)
    with db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO tag_correction (feedback_id, field, old_value, new_value, created_at)"
                " SELECT MIN(id), 'urgency', 'low', 'high', :t FROM feedback"
            ),
            {"t": at(MONDAY, 2)},
        )
        digest = compute(conn, MONDAY)

    data = digest.data
    assert (digest.items, digest.tagged) == (16, 15)
    assert data["weekEnd"] == "2026-11-29"
    assert data["baselineWeeks"] == 4
    assert data["taggedShare"] == 0.938
    assert data["sentiment"]["negative"] == {
        "count": 9,
        "share": 0.6,
        "baselineShare": 0.4,
        "changePoints": 20.0,
    }
    delivery = data["topics"][0]
    assert delivery == {
        "code": "delivery",
        "label": "Delivery",
        "count": 15,
        "baselineAverage": 10.0,
        "changePct": 50.0,
        "negativeShare": 0.6,
    }
    # Every topic is listed, the ones without items too.
    assert len(data["topics"]) == 10
    assert data["highUrgency"] == {"count": 2, "baselineAverage": 1.0, "changePct": 100.0}
    assert data["mismatch"] == 1
    assert data["corrections"] == 1
    assert "Delivery up 50%: 15 items against an average of 10" in digest.text


def test_weeks_before_the_first_item_are_not_counted_as_zeros(db: Engine) -> None:
    for i in range(10):
        add(db, at(MONDAY - timedelta(weeks=1), i % 7))
    for i in range(10):
        add(db, at(MONDAY, i % 7))
    with db.connect() as conn:
        data = compute(conn, MONDAY).data
    assert data["baselineWeeks"] == 1
    # Not 10 against an average of 2.5 (+300%).
    assert data["topics"][0]["changePct"] == 0.0


def test_the_first_week_has_nothing_to_compare(db: Engine) -> None:
    add(db, at(MONDAY))
    with db.connect() as conn:
        digest = compute(conn, MONDAY)
    assert digest.data["baselineWeeks"] == 0
    assert digest.data["topics"][0]["changePct"] is None
    assert "There are no earlier weeks to compare with." in digest.text


def test_a_corrected_tag_counts_as_corrected(db: Engine) -> None:
    item = add(db, at(MONDAY), "negative")
    with db.begin() as conn:
        conn.execute(
            text(
                "UPDATE feedback SET sentiment = 'positive', human_reviewed = true WHERE id = :id"
            ),
            {"id": item},
        )
        assert compute(conn, MONDAY).data["sentiment"]["positive"]["count"] == 1


def test_writing_a_week_again_replaces_it(db: Engine) -> None:
    add(db, at(MONDAY))
    write(db, MONDAY, NOW)
    add(db, at(MONDAY, 1))
    later = NOW + timedelta(hours=1)
    write(db, MONDAY, later)

    with db.connect() as conn:
        rows = conn.execute(
            text("SELECT item_count, created_at, updated_at, data FROM weekly_digest")
        ).all()
    assert len(rows) == 1
    count, created, updated, data = rows[0]
    assert (count, created, updated) == (2, NOW, later)
    assert json.loads(data)["items"] == 2


# --- the command --------------------------------------------------------------------


def test_the_command_backfills_weeks(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    known_weeks(db)
    make_settings(**mysql_env)
    main(["digest", "--week", "2026-11-25", "--weeks", "3"])

    # The logs go to stdout too (JSON lines); the report is the last line.
    printed = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert [w["weekStart"] for w in printed["weeks"]] == ["2026-11-09", "2026-11-16", "2026-11-23"]
    assert printed["weeks"][-1] == {"weekStart": "2026-11-23", "items": 16, "tagged": 15}
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM weekly_digest")).scalar() == 3


def test_the_command_refuses_too_many_weeks(
    make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> None:
    make_settings(**mysql_env)
    with pytest.raises(SystemExit) as exc:
        main(["digest", "--weeks", "105"])
    assert exc.value.code == 2


def test_the_command_exits_1_when_the_database_fails(
    make_settings: Callable[..., Settings],
) -> None:
    make_settings(DB_PORT="1")  # nothing listens there
    with pytest.raises(SystemExit) as exc:
        main(["digest"])
    assert exc.value.code == 1


# --- the API ------------------------------------------------------------------------


@pytest.fixture
def analyst(db: Engine, new_client: Callable[..., TestClient]) -> TestClient:
    add_user(db, "anna")
    client = new_client()
    log_in(client, "anna")
    return client


def test_the_digests_newest_first(analyst: TestClient, db: Engine) -> None:
    add(db, at(MONDAY))
    for back in range(3):
        write(db, MONDAY - timedelta(weeks=back), NOW)

    body = analyst.get("/api/digests", params={"limit": 2}).json()

    assert [d["weekStart"] for d in body] == ["2026-11-23", "2026-11-16"]
    first: dict[str, Any] = body[0]
    assert set(first) == {"weekStart", "itemCount", "taggedCount", "data", "text", "updatedAt"}
    assert first["data"]["items"] == 1
    assert first["updatedAt"] == "2026-12-01T06:00:00Z"


def test_one_digest_by_any_day_of_its_week(analyst: TestClient, db: Engine) -> None:
    write(db, MONDAY, NOW)
    assert analyst.get("/api/digests/2026-11-27").json()["weekStart"] == "2026-11-23"
    missing = analyst.get("/api/digests/2026-11-30")
    assert missing.status_code == 404
    assert analyst.get("/api/digests/not-a-date").status_code == 422


def test_the_digests_need_a_login(db: Engine, new_client: Callable[..., TestClient]) -> None:
    assert new_client().get("/api/digests").status_code == 401
