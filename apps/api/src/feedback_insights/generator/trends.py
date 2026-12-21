"""The time window and the four built-in trends.

The window is exactly 18 calendar months ending at --end-date. Every event is
placed relative to the window's start, so any end date still contains all four
trends. With the default end date (2026-11-30) the window starts on 2025-06-01 and
the carrier change falls on the Black Friday peak of 2025.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from feedback_insights.vocabulary import Channel, Sentiment, TopicCode

WINDOW_MONTHS = 18
DEFAULT_END_DATE = date(2026, 11, 30)

# How long a trend's effect lasts or fades.
DELIVERY_SPIKE_DAYS = 42
BATTERY_FADE_DAYS = 45


def add_months(day: date, months: int) -> date:
    """The same day `months` later (or earlier), clamped to the month's last day."""
    month_index = day.year * 12 + day.month - 1 + months
    year, month = divmod(month_index, 12)
    month += 1
    next_month = date(year + (month == 12), month % 12 + 1, 1)
    last_day = (next_month - timedelta(days=1)).day
    return date(year, month, min(day.day, last_day))


@dataclass(frozen=True)
class Window:
    start: date
    end: date  # inclusive: the last day with feedback

    # The events of the four trends.
    carrier_change: date  # 1. delivery complaints jump for DELIVERY_SPIKE_DAYS
    firmware_update: date  # 2. battery complaints rise ...
    firmware_fix: date  #    ... and fade out after the fix
    price_rise: date  # 3. prices go up ...
    shipping_fee: date  #    ... then a shipping fee appears
    chat_launch: date  # 4. the new chat service: better customer service

    @property
    def days(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range((self.end - self.start).days + 1)]

    @property
    def events(self) -> dict[str, date]:
        return {
            "carrier_change": self.carrier_change,
            "firmware_update": self.firmware_update,
            "firmware_fix": self.firmware_fix,
            "price_rise": self.price_rise,
            "shipping_fee": self.shipping_fee,
            "chat_launch": self.chat_launch,
        }


def make_window(end_date: date) -> Window:
    # end + 1 day, minus 18 months: 2026-11-30 gives 2025-06-01, exactly 18 months.
    start = add_months(end_date + timedelta(days=1), -WINDOW_MONTHS)
    return Window(
        start=start,
        end=end_date,
        # Month 5 plus 20 days: 2025-11-21 with the default window, a week before
        # Black Friday, so the spike covers the whole peak.
        carrier_change=add_months(start, 5) + timedelta(days=20),
        firmware_update=add_months(start, 9),
        firmware_fix=add_months(start, 11),
        price_rise=add_months(start, 12),
        shipping_fee=add_months(start, 13),
        chat_launch=add_months(start, 14),
    )


def in_delivery_spike(window: Window, day: date) -> bool:
    return (
        window.carrier_change <= day < window.carrier_change + timedelta(days=DELIVERY_SPIKE_DAYS)
    )


def battery_factor(window: Window, day: date) -> float:
    """1 normally, 4 while the bad firmware is out, fading back to 1 after the fix."""
    if day < window.firmware_update:
        return 1.0
    if day < window.firmware_fix:
        return 4.0
    faded = (day - window.firmware_fix).days / BATTERY_FADE_DAYS
    return max(1.0, 4.0 - 3.0 * faded)


def day_weight(window: Window, day: date) -> float:
    """How many items a day gets, relative to an ordinary weekday."""
    weight = 0.75 if day.weekday() >= 5 else 1.0
    if day.month in (11, 12):  # the holiday shopping season
        weight *= 1.4
    if in_delivery_spike(window, day):
        weight *= 1.3
    return weight


BASE_TOPIC_WEIGHTS: dict[TopicCode, float] = {
    TopicCode.DELIVERY: 0.16,
    TopicCode.PRICE: 0.10,
    TopicCode.QUALITY: 0.16,
    TopicCode.BATTERY: 0.07,
    TopicCode.CUSTOMER_SERVICE: 0.12,
    TopicCode.RETURNS: 0.09,
    TopicCode.USABILITY: 0.10,
    TopicCode.PAYMENT: 0.06,
    TopicCode.WARRANTY: 0.06,
    TopicCode.APP_WEBSITE: 0.08,
}


def topic_weights(window: Window, day: date) -> dict[TopicCode, float]:
    weights = dict(BASE_TOPIC_WEIGHTS)
    if in_delivery_spike(window, day):
        weights[TopicCode.DELIVERY] *= 4
    weights[TopicCode.BATTERY] *= battery_factor(window, day)
    if day >= window.price_rise:
        weights[TopicCode.PRICE] *= 2
    if day >= window.shipping_fee:
        weights[TopicCode.PRICE] *= 1.5
    return weights


# (negative, neutral, positive)
BASE_SENTIMENT = (0.45, 0.20, 0.35)
TOPIC_SENTIMENT: dict[TopicCode, tuple[float, float, float]] = {
    TopicCode.QUALITY: (0.35, 0.20, 0.45),
    TopicCode.CUSTOMER_SERVICE: (0.55, 0.20, 0.25),
    TopicCode.PAYMENT: (0.40, 0.35, 0.25),
}


def sentiment_weights(window: Window, topic: TopicCode, day: date) -> dict[Sentiment, float]:
    neg, neu, pos = TOPIC_SENTIMENT.get(topic, BASE_SENTIMENT)
    if topic is TopicCode.DELIVERY and in_delivery_spike(window, day):
        neg, neu, pos = 0.85, 0.10, 0.05
    if topic is TopicCode.BATTERY and battery_factor(window, day) > 1:
        neg, neu, pos = 0.85, 0.10, 0.05
    if topic is TopicCode.PRICE and day >= window.price_rise:
        neg, neu, pos = (0.85, 0.10, 0.05) if day >= window.shipping_fee else (0.75, 0.15, 0.10)
    if topic is TopicCode.CUSTOMER_SERVICE and day >= window.chat_launch:
        neg, neu, pos = 0.20, 0.20, 0.60
    return {Sentiment.NEGATIVE: neg, Sentiment.NEUTRAL: neu, Sentiment.POSITIVE: pos}


def channel_weights(window: Window, day: date) -> dict[Channel, float]:
    chat_share = 0.35 if day >= window.chat_launch else 0.10
    return {
        Channel.EMAIL: 0.35,
        Channel.APP_REVIEW: 0.30,
        Channel.SURVEY: 0.25,
        Channel.CHAT: chat_share,
    }
