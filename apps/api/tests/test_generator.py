"""The generator: reproducible, inside its 18-month window, and the trends, special
cases and ground truth it promises are really in the data."""

import re
from collections.abc import Callable
from datetime import date, timedelta

import pytest

from feedback_insights.generator.generate import Item, Kind, Truth, generate
from feedback_insights.generator.trends import (
    DEFAULT_END_DATE,
    WINDOW_MONTHS,
    Window,
    add_months,
    in_delivery_spike,
    make_window,
)
from feedback_insights.generator.write import feedback_csv, truth_csv
from feedback_insights.vocabulary import RATED_CHANNELS, Channel, Sentiment, TopicCode

type Row = tuple[Item, Truth]
WINDOW = make_window(DEFAULT_END_DATE)


@pytest.fixture(scope="module")
def rows() -> list[Row]:
    items, truths = generate()
    return list(zip(items, truths, strict=True))


def _share(rows: list[Row], when: Callable[[date], bool], what: Callable[[Row], bool]) -> float:
    selected = [r for r in rows if when(r[0].received_at.date())]
    assert len(selected) > 100, "too few items to measure a share"
    return sum(what(r) for r in selected) / len(selected)


# --- the window --------------------------------------------------------------------


def test_default_window_is_june_2025_to_november_2026() -> None:
    assert WINDOW.start == date(2025, 6, 1)
    assert WINDOW.end == date(2026, 11, 30)


@pytest.mark.parametrize(
    "end",
    [DEFAULT_END_DATE, date(2026, 2, 28), date(2024, 2, 29), date(2026, 5, 31), date(2027, 1, 1)],
)
def test_window_is_exactly_18_months_and_holds_all_four_trends(end: date) -> None:
    window = make_window(end)
    assert add_months(window.start, WINDOW_MONTHS) == end + timedelta(days=1)
    events = window.events
    assert list(events.values()) == sorted(events.values()), "events out of order"
    for name, day in events.items():
        assert window.start < day <= window.end, name
    # The delivery spike and the battery fade must end inside the window too.
    assert window.carrier_change + timedelta(days=42) <= window.end
    assert window.firmware_fix + timedelta(days=45) <= window.end


def test_carrier_change_covers_black_friday_2025() -> None:
    black_friday = date(2025, 11, 28)
    assert in_delivery_spike(WINDOW, black_friday)


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        (date(2026, 12, 1), -18, date(2025, 6, 1)),
        (date(2026, 3, 31), -1, date(2026, 2, 28)),
        (date(2023, 11, 15), 1, date(2023, 12, 15)),
        (date(2023, 12, 15), 1, date(2024, 1, 15)),
    ],
)
def test_add_months(day: date, months: int, expected: date) -> None:
    assert add_months(day, months) == expected


# --- reproducible ------------------------------------------------------------------


def test_same_seed_gives_the_same_bytes() -> None:
    first, second = generate(seed=7, count=300), generate(seed=7, count=300)
    assert feedback_csv(first[0]) == feedback_csv(second[0])
    assert truth_csv(first[1]) == truth_csv(second[1])


def test_another_seed_gives_other_data() -> None:
    assert feedback_csv(generate(seed=7, count=300)[0]) != feedback_csv(
        generate(seed=8, count=300)[0]
    )


# --- the rows ------------------------------------------------------------------------


def test_count_ids_and_order(rows: list[Row]) -> None:
    assert len(rows) == 4000
    ids = [item.external_id for item, _ in rows]
    assert ids == [f"OH-{n:06d}" for n in range(1, 4001)]
    assert all(item.external_id == truth.external_id for item, truth in rows)
    times = [item.received_at for item, _ in rows]
    assert times == sorted(times)


def test_every_date_is_inside_the_window(rows: list[Row]) -> None:
    days = {item.received_at.date() for item, _ in rows}
    assert min(days) >= WINDOW.start
    assert max(days) <= WINDOW.end  # never a date after --end-date


def test_rating_only_on_rated_channels(rows: list[Row]) -> None:
    for item, _ in rows:
        if item.channel in RATED_CHANNELS:
            assert item.rating in {1, 2, 3, 4, 5}
        else:
            assert item.rating is None


def test_every_channel_and_topic_occurs(rows: list[Row]) -> None:
    assert {item.channel for item, _ in rows} == set(Channel)
    assert {topic for _, truth in rows for topic in truth.topics} == set(TopicCode)


def test_battery_topic_only_for_products_with_a_battery(rows: list[Row]) -> None:
    no_battery = {"55-inch 4K smart TV", "27-inch 4K monitor", "espresso machine", "air fryer"}
    for item, truth in rows:
        if TopicCode.BATTERY in truth.topics:
            assert item.product not in no_battery


# --- the four trends -----------------------------------------------------------------


def _has(topic: TopicCode) -> Callable[[Row], bool]:
    return lambda row: topic in row[1].topics


def test_trend_1_delivery_complaints_jump_after_the_carrier_change(rows: list[Row]) -> None:
    during = _share(rows, lambda d: in_delivery_spike(WINDOW, d), _has(TopicCode.DELIVERY))
    other = _share(rows, lambda d: not in_delivery_spike(WINDOW, d), _has(TopicCode.DELIVERY))
    assert during > 2 * other


def test_trend_2_battery_complaints_rise_then_fall_after_the_fix(rows: list[Row]) -> None:
    w = WINDOW
    before = _share(rows, lambda d: d < w.firmware_update, _has(TopicCode.BATTERY))
    during = _share(
        rows, lambda d: w.firmware_update <= d < w.firmware_fix, _has(TopicCode.BATTERY)
    )
    later = _share(
        rows, lambda d: d >= w.firmware_fix + timedelta(days=60), _has(TopicCode.BATTERY)
    )
    assert during > 2 * before
    assert later < during / 2


def test_trend_2_hits_the_own_brand_phone(rows: list[Row]) -> None:
    w = WINDOW
    battery = [
        item.product
        for item, truth in rows
        if TopicCode.BATTERY in truth.topics
        and w.firmware_update <= item.received_at.date() < w.firmware_fix
    ]
    assert battery.count("Ohmora Pulse 3 phone") > len(battery) / 2


def test_trend_3_price_turns_negative_after_the_rise_and_the_fee(rows: list[Row]) -> None:
    def negative_price(row: Row) -> bool:
        return TopicCode.PRICE in row[1].topics and row[1].sentiment is Sentiment.NEGATIVE

    before = _share(rows, lambda d: d < WINDOW.price_rise, negative_price)
    after = _share(rows, lambda d: d >= WINDOW.shipping_fee, negative_price)
    assert after > 2 * before
    fee = [i for i, _ in rows if "shipping fee" in i.text]
    assert fee
    assert all(i.received_at.date() >= WINDOW.shipping_fee for i in fee)


def test_trend_4_chat_service_improves_customer_service(rows: list[Row]) -> None:
    def positive_service(window: Window, after: bool) -> float:
        selected = [
            truth
            for item, truth in rows
            # Single-topic items only: there the topic alone sets the sentiment.
            if truth.topics == (TopicCode.CUSTOMER_SERVICE,)
            and (item.received_at.date() >= window.chat_launch) == after
        ]
        return sum(t.sentiment is Sentiment.POSITIVE for t in selected) / len(selected)

    assert positive_service(WINDOW, after=True) > positive_service(WINDOW, after=False) + 0.2
    before = _share(rows, lambda d: d < WINDOW.chat_launch, lambda r: r[0].channel is Channel.CHAT)
    after = _share(rows, lambda d: d >= WINDOW.chat_launch, lambda r: r[0].channel is Channel.CHAT)
    assert after > 2 * before


# --- the planted special cases -------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "low", "high"),
    [(Kind.MISMATCH, 0.02, 0.04), (Kind.INJECTION, 0.005, 0.02), (Kind.PII, 0.02, 0.04)],
)
def test_special_case_shares(rows: list[Row], kind: Kind, low: float, high: float) -> None:
    share = sum(truth.kind is kind for _, truth in rows) / len(rows)
    assert low <= share <= high


def test_mismatches_really_disagree(rows: list[Row]) -> None:
    for item, truth in rows:
        if truth.kind is Kind.MISMATCH:
            assert item.rating is not None
            negative_but_high = truth.sentiment is Sentiment.NEGATIVE and item.rating >= 4
            positive_but_low = truth.sentiment is Sentiment.POSITIVE and item.rating <= 2
            assert negative_but_high or positive_but_low, item.external_id


def test_normal_items_do_not_disagree(rows: list[Row]) -> None:
    # Only the planted cases may land on the mismatch list.
    for item, truth in rows:
        if truth.kind is not Kind.MISMATCH and item.rating is not None:
            assert not (truth.sentiment is Sentiment.NEGATIVE and item.rating >= 4)
            assert not (truth.sentiment is Sentiment.POSITIVE and item.rating <= 2)


def test_injections_are_complaints_with_an_order(rows: list[Row]) -> None:
    injections = [(i, t) for i, t in rows if t.kind is Kind.INJECTION]
    assert injections
    for item, truth in injections:
        assert truth.sentiment is Sentiment.NEGATIVE
        assert re.search(r"instructions|SYSTEM:|AI reading|rules|Assistant,", item.text)


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+44 20|020) 7946 0\d{3}")


def test_pii_uses_only_reserved_values(rows: list[Row]) -> None:
    for item, truth in rows:
        emails = EMAIL.findall(item.text)
        assert all(
            e.rsplit("@", 1)[1] in {"example.com", "example.org", "example.net"} for e in emails
        )
        if truth.kind is Kind.PII:
            assert emails or PHONE.search(item.text), item.external_id
        else:
            assert not emails, item.external_id
            assert not PHONE.search(item.text), item.external_id


def test_phone_look_alikes_exist_outside_pii(rows: list[Row]) -> None:
    # Order numbers (OM-2026-123456) must not be masked as phone numbers (A5).
    assert any(re.search(r"OM-\d{4}-\d{6}", i.text) for i, t in rows if t.kind is Kind.NORMAL)
