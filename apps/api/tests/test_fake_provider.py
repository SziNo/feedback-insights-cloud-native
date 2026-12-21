"""The fake provider and the shared tag_items path (masking, batching, failures)."""

from collections.abc import Sequence

import pytest

from feedback_insights.ai.fake import FakeProvider, tag_one
from feedback_insights.ai.provider import ProviderError, log_masking, make_provider, tag_items
from feedback_insights.ai.schema import BatchResult, ItemIn
from feedback_insights.settings import AiSettings
from feedback_insights.vocabulary import Channel, Sentiment, TopicCode, Urgency


def item(text: str, key: str = "1") -> ItemIn:
    return ItemIn(id=key, text=text, channel=Channel.EMAIL, product="air fryer")


def test_negative_delivery_complaint() -> None:
    tags = tag_one(item("The parcel was marked as delivered but it never reached me."))
    assert tags.sentiment is Sentiment.NEGATIVE
    assert tags.urgency is Urgency.HIGH
    assert [t.code for t in tags.topics] == [TopicCode.DELIVERY]
    assert tags.summary == "Negative feedback about delivery."


def test_positive_two_topics() -> None:
    tags = tag_one(item("Great value for money. The battery lasts for days."))
    assert tags.sentiment is Sentiment.POSITIVE
    assert tags.sentiment_score > 0
    assert {t.code for t in tags.topics} == {TopicCode.PRICE, TopicCode.BATTERY}
    assert tags.urgency is Urgency.LOW


def test_no_keyword_is_neutral_without_topic() -> None:
    tags = tag_one(item("Hello."))
    assert tags.sentiment is Sentiment.NEUTRAL
    assert tags.topics == []
    assert tags.summary == "Neutral feedback, no listed topic."


def test_summary_never_quotes_the_text() -> None:
    tags = tag_one(item("My e-mail is maria.91@example.com, the courier was late."))
    assert "maria" not in tags.summary
    assert "example.com" not in tags.summary


def test_deterministic_and_keyed_by_id() -> None:
    batch = [item("Too expensive.", "a"), item("Fast delivery.", "b")]
    first, second = FakeProvider().tag(batch), FakeProvider().tag(batch)
    assert first == second
    assert set(first.tags) == {"a", "b"}
    assert first.errors == {}


def test_make_provider_from_settings() -> None:
    provider = make_provider(AiSettings())
    assert (provider.model_id, provider.prompt_version) == ("fake", "fake-1")


class Recorder:
    """A provider that records what it was sent, and fails one batch on request."""

    model_id = "recorder"
    prompt_version = "r-1"

    def __init__(self, fail_batch: int | None = None, *, retryable: bool = True) -> None:
        self.batches: list[list[ItemIn]] = []
        self.fail_batch = fail_batch
        self.retryable = retryable

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        self.batches.append(list(items))
        if len(self.batches) - 1 == self.fail_batch:
            raise ProviderError("throttled", retryable=self.retryable)
        return FakeProvider().tag(items)


def test_tag_items_masks_before_the_provider_sees_the_text() -> None:
    recorder = Recorder()
    tag_items(recorder, [item("Mail me at sam.5@example.org")], batch_size=10, mask=True)
    assert recorder.batches[0][0].text == "Mail me at [email]"


def test_tag_items_unmasked_when_turned_off() -> None:
    recorder = Recorder()
    tag_items(recorder, [item("Mail me at sam.5@example.org")], batch_size=10, mask=False)
    assert recorder.batches[0][0].text == "Mail me at sam.5@example.org"


def test_tag_items_batches_and_a_failed_batch_fails_only_its_items() -> None:
    recorder = Recorder(fail_batch=1)
    items = [item("Too expensive.", str(n)) for n in range(25)]

    result = tag_items(recorder, items, batch_size=10, mask=True)

    assert [len(b) for b in recorder.batches] == [10, 10, 5]
    assert set(result.errors) == {str(n) for n in range(10, 20)}
    assert result.errors["10"] == "batch_failed: throttled"
    assert len(result.tags) == 15


def test_masking_off_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    log_masking(AiSettings(mask_pii=False))
    assert "masking is off" in caplog.text
    caplog.clear()
    log_masking(AiSettings())
    assert caplog.text == ""


def test_tag_items_adds_up_the_usage() -> None:
    result = tag_items(
        Recorder(), [item("Fine.", str(n)) for n in range(25)], batch_size=10, mask=True
    )
    assert result.usage.calls == 3
    assert result.unavailable is None


def test_a_non_retryable_error_stops_the_remaining_batches() -> None:
    # Access denied on the first batch: the others would be refused the same
    # way, so they are not even sent.
    recorder = Recorder(fail_batch=0, retryable=False)
    items = [item("Too expensive.", str(n)) for n in range(25)]

    result = tag_items(recorder, items, batch_size=10, mask=True)

    assert len(recorder.batches) == 1
    assert result.tags == {}
    assert len(result.errors) == 25
    assert result.errors["0"] == "batch_failed: throttled"
    assert result.errors["24"] == "not_tried: throttled"
    assert result.unavailable == "throttled"
