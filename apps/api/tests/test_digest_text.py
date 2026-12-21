"""The digest's sentences from given numbers: no database."""

from typing import Any

from feedback_insights.digest.text import write_text
from feedback_insights.vocabulary import TOPIC_LABELS


def topic(
    code: str, count: int, base: float | None, change: float | None, neg: float | None
) -> Any:
    return {
        "code": code,
        "label": TOPIC_LABELS[code],  # type: ignore[index]
        "count": count,
        "baselineAverage": base,
        "changePct": change,
        "negativeShare": neg,
    }


def data(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "weekStart": "2026-11-23",
        "weekEnd": "2026-11-29",
        "baselineWeeks": 4,
        "items": 16,
        "tagged": 16,
        "taggedShare": 1.0,
        "sentiment": {
            "negative": {"count": 9, "share": 0.6, "baselineShare": 0.4, "changePoints": 20.0},
            "neutral": {"count": 0, "share": 0.0, "baselineShare": 0.0, "changePoints": 0.0},
            "positive": {"count": 6, "share": 0.4, "baselineShare": 0.6, "changePoints": -20.0},
        },
        "topics": [
            topic("delivery", 15, 10.0, 50.0, 0.6),
            topic("price", 12, 15.0, -20.0, 0.5),
            topic("battery", 4, 1.0, 300.0, 1.0),  # too few items to mention
            topic("quality", 11, 10.0, 10.0, 0.2),  # too small a change
        ],
        "highUrgency": {"count": 2, "baselineAverage": 1.0, "changePct": 100.0},
        "mismatch": 1,
        "corrections": 3,
    }
    values.update(overrides)
    return values


def test_a_full_week() -> None:
    assert write_text(data()).splitlines() == [
        "Week of 23 Nov 2026: 16 feedback items, 16 tagged.",
        "Sentiment: 60% negative, 40% positive; negative up 20 points on the 4-week average (40%).",
        "Delivery up 50%: 15 items against an average of 10 (60% of them negative).",
        "Price down 20%: 12 items against an average of 15 (50% of them negative).",
        "Most mentioned: Delivery (15), Price (12), Battery (4).",
        "2 high-urgency items (average 1).",
        "1 item where the stars and the text disagree.",
        "3 tags corrected by people this week.",
    ]


def test_small_or_slight_changes_are_not_mentioned() -> None:
    quiet = data(
        topics=[topic("battery", 4, 1.0, 300.0, 1.0), topic("quality", 11, 10.0, 10.0, 0.2)]
    )
    assert "No larger topic moved by 20% or more." in write_text(quiet)


def test_at_most_three_movers_the_largest_first() -> None:
    topics = [
        topic("delivery", 20, 10.0, 100.0, 0.5),
        topic("price", 10, 20.0, -50.0, 0.5),
        topic("quality", 13, 10.0, 30.0, 0.5),
        topic("returns", 12, 10.0, 20.0, 0.5),
    ]
    lines = write_text(data(topics=topics)).splitlines()
    movers = [line for line in lines if " up " in line or " down " in line][1:]
    assert [m.split(" ")[0] for m in movers] == ["Delivery", "Price", "Product"]


def test_an_unfinished_week_says_so() -> None:
    text = write_text(data(items=20, tagged=16, taggedShare=0.8))
    assert "Only 80% of this week's items are tagged yet" in text


def test_without_earlier_weeks_nothing_is_compared() -> None:
    text = write_text(
        data(
            baselineWeeks=0,
            topics=[topic("delivery", 15, None, None, 0.6)],
            highUrgency={"count": 2, "baselineAverage": None, "changePct": None},
        )
    )
    assert "There are no earlier weeks to compare with." in text
    assert "average" not in text
    assert " up " not in text


def test_an_empty_week_is_one_line() -> None:
    assert write_text(data(items=0, tagged=0, taggedShare=None)) == (
        "Week of 23 Nov 2026: 0 feedback items, 0 tagged."
    )


def test_a_week_with_nothing_tagged_yet() -> None:
    assert write_text(data(items=5, tagged=0, taggedShare=0.0)).splitlines() == [
        "Week of 23 Nov 2026: 5 feedback items, 0 tagged.",
        "Only 0% of this week's items are tagged yet; the numbers may still change.",
    ]


def test_one_is_singular() -> None:
    text = write_text(
        data(
            items=1,
            tagged=1,
            corrections=1,
            highUrgency={"count": 1, "baselineAverage": 1.0, "changePct": 0.0},
        )
    )
    assert "1 feedback item, 1 tagged." in text
    assert "1 high-urgency item (average 1)." in text
    assert "1 tag corrected" in text
