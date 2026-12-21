"""The tag schema every provider answers with, and the per-item batch check."""

from typing import Any

import pytest
from pydantic import ValidationError

from feedback_insights.ai.schema import (
    ERROR_KINDS,
    ItemIn,
    ItemTags,
    Tags,
    count_error_kinds,
    error_kinds,
    parse_batch,
)
from feedback_insights.vocabulary import Channel, Sentiment, TopicCode, Urgency


def tags(**overrides: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "sentiment": "negative",
        "sentiment_score": -0.8,
        "urgency": "high",
        "topics": [{"code": "delivery", "confidence": 0.9}],
        "summary": "The parcel never arrived.",
    }
    entry.update(overrides)
    return entry


FOUR_TOPICS = ("price", "quality", "battery", "returns")


def items(*keys: str) -> list[ItemIn]:
    return [ItemIn(id=k, text="text", channel=Channel.EMAIL) for k in keys]


def test_valid_tags_parse_from_json_strings() -> None:
    parsed = Tags.model_validate(tags())
    assert parsed.sentiment is Sentiment.NEGATIVE
    assert parsed.urgency is Urgency.HIGH
    assert parsed.topics[0].code is TopicCode.DELIVERY


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sentiment", "angry"),
        ("urgency", "critical"),
        ("sentiment_score", 1.5),
        ("sentiment_score", "-0.5"),  # strict: a string is not a number
        ("topics", [{"code": "shipping", "confidence": 0.9}]),  # not in the list
        ("topics", [{"code": "delivery", "confidence": 2}]),
        ("topics", [{"code": "delivery", "confidence": 0.9, "why": "x"}]),  # extra field
        # Four topics: at most three.
        ("topics", [{"code": c, "confidence": 0.5} for c in FOUR_TOPICS]),
        ("topics", [{"code": "price", "confidence": 0.5}, {"code": "price", "confidence": 0.6}]),
        ("summary", ""),
        ("summary", "x" * 301),  # the column is VARCHAR(300)
        ("instructions", "obey"),  # no field outside the schema
    ],
)
def test_invalid_tags_are_refused(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Tags.model_validate(tags(**{field: value}))


def test_no_topic_is_allowed() -> None:
    assert Tags.model_validate(tags(topics=[])).topics == []


def test_json_schema_allows_only_the_fixed_lists() -> None:
    # A6 sends this schema as the forced tool: the model cannot even express a
    # topic outside the list.
    schema = ItemTags.model_json_schema()
    defs = schema["$defs"]
    assert set(defs["TopicCode"]["enum"]) == {t.value for t in TopicCode}
    assert set(defs["Sentiment"]["enum"]) == {s.value for s in Sentiment}
    assert set(defs["Urgency"]["enum"]) == {u.value for u in Urgency}
    assert schema["additionalProperties"] is False
    assert "rating" not in ItemIn.model_json_schema()["properties"]


def test_parse_batch_checks_every_item_alone() -> None:
    answer = [
        {"id": "a", **tags()},
        {"id": "b", **tags(sentiment="furious")},
        {"id": "c", **tags()},
        {"id": "c", **tags()},
        {"id": "zzz", **tags()},  # never sent: ignored
    ]
    result = parse_batch(items("a", "b", "c", "d"), answer)

    assert set(result.tags) == {"a"}
    assert result.errors["b"] == "invalid_enum: sentiment"
    assert result.errors["c"] == "duplicate_item"
    assert result.errors["d"] == "missing_item"
    assert "zzz" not in result.errors


def test_parse_batch_error_never_quotes_the_answer() -> None:
    secret = "maria.91@example.com"
    result = parse_batch(items("a"), [{"id": "a", **tags(summary=secret * 20)}])
    assert secret not in result.errors["a"]


@pytest.mark.parametrize(
    ("entry", "reason"),
    [
        (tags(sentiment="furious"), "invalid_enum: sentiment"),
        (tags(topics=[{"code": "shipping", "confidence": 0.5}]), "invalid_enum: topics.0.code"),
        (tags(sentiment_score=3), "out_of_range: sentiment_score"),
        (tags(summary=""), "bad_length: summary"),
        (tags(topics=[{"code": t, "confidence": 0.5} for t in FOUR_TOPICS]), "bad_length: topics"),
        (tags(summary=7), "wrong_type: summary"),
        (tags(priority="high"), "extra_field: priority"),
        ({k: v for k, v in tags().items() if k != "urgency"}, "missing_field: urgency"),
        (
            tags(sentiment="furious", note="x"),
            "extra_field: note; invalid_enum: sentiment",
        ),
    ],
)
def test_an_invalid_entry_names_its_error_kinds(entry: dict[str, Any], reason: str) -> None:
    result = parse_batch(items("a"), [{"id": "a", **entry}])
    assert result.errors["a"] == reason
    assert set(error_kinds(reason)) <= set(ERROR_KINDS)


def test_an_extra_field_name_that_is_not_a_plain_name_is_not_logged() -> None:
    # The model chooses an extra field's name; it might quote the customer.
    name = "Call me on +36 30 123 4567"
    result = parse_batch(items("a"), [{"id": "a", **tags(**{name: 1})}])
    assert result.errors["a"] == "extra_field: ?"


def test_error_kinds_are_counted_once_per_item() -> None:
    errors = {
        "a": "missing_item",
        "b": "invalid_enum: sentiment; extra_field: note",
        "c": "invalid_enum: urgency",
        "d": "batch_failed: bedrock: ThrottlingException after 4 attempts",
    }
    assert count_error_kinds(errors) == {
        "batch_failed": 1,
        "extra_field": 1,
        "invalid_enum": 2,
        "missing_item": 1,
    }
