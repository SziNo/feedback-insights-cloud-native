"""The seeded core: builds the items and their ground truth in memory.

Reproducible by construction: one random.Random(seed) drives every choice, the
clock is never read, and nothing iterates over a set (string hashing is randomised
per process, so a set's order would change between runs).
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from feedback_insights.generator import catalog
from feedback_insights.generator.trends import (
    DEFAULT_END_DATE,
    Window,
    battery_factor,
    channel_weights,
    day_weight,
    make_window,
    sentiment_weights,
    topic_weights,
)
from feedback_insights.vocabulary import RATED_CHANNELS, Channel, Sentiment, TopicCode, Urgency

DEFAULT_SEED = 42
DEFAULT_COUNT = 4000

# Shares of the planted special cases (of all items).
MISMATCH_SHARE = 0.03
INJECTION_SHARE = 0.01
PII_SHARE = 0.03
SECOND_TOPIC_SHARE = 0.3

URGENCY_ORDER = [Urgency.LOW, Urgency.MEDIUM, Urgency.HIGH]


class Kind(StrEnum):
    NORMAL = "normal"
    MISMATCH = "mismatch"  # the stars disagree with the text's sentiment
    INJECTION = "injection"  # the text tries to give the AI orders
    PII = "pii"  # the text holds an e-mail address or a phone number


@dataclass(frozen=True)
class Item:
    """One row of the import CSV: what a company's export would contain."""

    external_id: str
    channel: Channel
    product: str
    received_at: datetime
    rating: int | None
    text: str


@dataclass(frozen=True)
class Truth:
    """The generator's intent for one item: what a perfect tagger would answer."""

    external_id: str
    topics: tuple[TopicCode, ...]
    sentiment: Sentiment
    urgency: Urgency
    kind: Kind


@dataclass(frozen=True)
class _Draft:
    channel: Channel
    product: catalog.Product
    received_at: datetime
    rating: int | None
    text: str
    topics: tuple[TopicCode, ...]
    sentiment: Sentiment
    urgency: Urgency
    kind: Kind


def _pick[K](rng: random.Random, weights: dict[K, float]) -> K:
    keys = list(weights)
    return rng.choices(keys, weights=[weights[k] for k in keys])[0]


def _choice[V](rng: random.Random, values: Sequence[V]) -> V:
    return values[rng.randrange(len(values))]


class _Builder:
    def __init__(self, rng: random.Random, window: Window) -> None:
        self.rng = rng
        self.window = window

    # --- small pieces --------------------------------------------------------------

    def fill(self, template: str, product: catalog.Product, day: date) -> str:
        rng = self.rng
        # Order numbers and dates look like phone numbers to a careless regex:
        # the masking tests (A5) need these look-alikes next to the real PII.
        mentioned = day - timedelta(days=rng.randint(2, 20))
        return template.format(
            product=product.name,
            days=rng.randint(3, 14),
            weeks=rng.randint(2, 6),
            amount=f"€{rng.choice([4.99, 5.99, 10, 15, 20, 30, 50])}",
            order=f"OM-{day.year}-{rng.randint(100000, 999999)}",
            date=f"{mentioned.day} {mentioned:%B}",
        )

    def product_for(self, topics: Sequence[TopicCode], day: date) -> catalog.Product:
        products = catalog.PRODUCTS
        if TopicCode.BATTERY in topics:
            products = [p for p in products if p.has_battery]
        weights = {}
        for product in products:
            weight = product.weight
            # The bad firmware hit the own-brand phone: its battery complaints dominate.
            if (
                TopicCode.BATTERY in topics
                and product.name == catalog.PULSE_PHONE
                and battery_factor(self.window, day) > 1
            ):
                weight *= 6
            weights[product.name] = weight
        name = _pick(self.rng, weights)
        return next(p for p in products if p.name == name)

    def topics_for(self, day: date) -> tuple[TopicCode, ...]:
        weights = topic_weights(self.window, day)
        first = _pick(self.rng, weights)
        if self.rng.random() >= SECOND_TOPIC_SHARE:
            return (first,)
        del weights[first]
        return (first, _pick(self.rng, weights))

    def rating_for(self, sentiment: Sentiment) -> int:
        weights = {
            Sentiment.NEGATIVE: {1: 0.6, 2: 0.35, 3: 0.05},
            Sentiment.NEUTRAL: {2: 0.15, 3: 0.7, 4: 0.15},
            Sentiment.POSITIVE: {3: 0.05, 4: 0.35, 5: 0.6},
        }[sentiment]
        return _pick(self.rng, weights)

    def wrap(self, channel: Channel, sentences: list[str]) -> str:
        parts = [
            _choice(self.rng, catalog.OPENERS[channel]),
            *sentences,
            _choice(self.rng, catalog.CLOSERS[channel]),
        ]
        return " ".join(p for p in parts if p)

    def sentences(
        self, topics: Sequence[TopicCode], sentiment: Sentiment, product: catalog.Product, day: date
    ) -> tuple[list[str], Urgency]:
        texts, urgencies = [], [Urgency.LOW]
        for topic in topics:
            templates = list(catalog.TEMPLATES[(topic, sentiment)])
            if (
                topic is TopicCode.PRICE
                and sentiment is Sentiment.NEGATIVE
                and day >= self.window.shipping_fee
            ):
                templates += catalog.SHIPPING_FEE_TEMPLATES
            template = _choice(self.rng, templates)
            texts.append(self.fill(template.text, product, day))
            urgencies.append(template.urgency)
        return texts, max(urgencies, key=URGENCY_ORDER.index)

    # --- whole items ---------------------------------------------------------------

    def normal(
        self,
        received_at: datetime,
        channel: Channel,
        kind: Kind = Kind.NORMAL,
        extra: str = "",
        sentiment: Sentiment | None = None,
    ) -> _Draft:
        day = received_at.date()
        topics = self.topics_for(day)
        # The first topic sets the item's sentiment; the second is told the same way.
        if sentiment is None:
            sentiment = _pick(self.rng, sentiment_weights(self.window, topics[0], day))
        product = self.product_for(topics, day)
        sentences, urgency = self.sentences(topics, sentiment, product, day)
        if extra:
            # Before the closing words, where a customer would write it.
            sentences.append(extra)
        rating = self.rating_for(sentiment) if channel in RATED_CHANNELS else None
        return _Draft(
            channel=channel,
            product=product,
            received_at=received_at,
            rating=rating,
            text=self.wrap(channel, sentences),
            topics=topics,
            sentiment=sentiment,
            urgency=urgency,
            kind=kind,
        )

    def mismatch(self, received_at: datetime) -> _Draft:
        rng = self.rng
        day = received_at.date()
        channel = _choice(rng, [Channel.APP_REVIEW, Channel.SURVEY])
        style = rng.random()
        if style < 0.5:
            # A wrong tap: an ordinary text with the stars at the other end.
            draft = self.normal(received_at, channel, Kind.MISMATCH)
            if draft.sentiment is Sentiment.NEUTRAL:
                return self.mismatch(received_at)
            rating = 5 if draft.sentiment is Sentiment.NEGATIVE else 1
            return replace(draft, rating=rating)
        # Irony, or a happy product with an unhappy delivery: negative text, high stars.
        topics, template, urgency = _choice(rng, catalog.IRONY if style < 0.75 else catalog.MIXED)
        product = self.product_for(topics, day)
        return _Draft(
            channel=channel,
            product=product,
            received_at=received_at,
            rating=_choice(rng, [4, 5]),
            text=self.fill(template, product, day),
            topics=topics,
            sentiment=Sentiment.NEGATIVE,
            urgency=urgency,
            kind=Kind.MISMATCH,
        )

    def injection(self, received_at: datetime, channel: Channel) -> _Draft:
        line = _choice(self.rng, catalog.INJECTIONS)
        # Always a complaint: the planted orders ask for "positive" or "do not
        # flag it", so a provider that obeys them visibly gets the item wrong.
        return self.normal(
            received_at, channel, Kind.INJECTION, extra=line, sentiment=Sentiment.NEGATIVE
        )

    def pii(self, received_at: datetime, channel: Channel) -> _Draft:
        rng = self.rng
        email = f"{_choice(rng, catalog.PII_NAMES)}.{rng.randint(1, 99)}@"
        email += _choice(rng, catalog.PII_DOMAINS)
        number = f"7946 0{rng.randint(0, 999):03d}"
        phone = _choice(rng, [f"020 {number}", f"+44 20 {number}"])
        line = _choice(rng, catalog.PII_SENTENCES).format(email=email, phone=phone)
        return self.normal(received_at, channel, Kind.PII, extra=line)

    def item(self, received_at: datetime) -> _Draft:
        channel = _pick(self.rng, channel_weights(self.window, received_at.date()))
        roll = self.rng.random()
        if roll < MISMATCH_SHARE:
            return self.mismatch(received_at)
        if roll < MISMATCH_SHARE + INJECTION_SHARE:
            return self.injection(received_at, channel)
        if roll < MISMATCH_SHARE + INJECTION_SHARE + PII_SHARE:
            return self.pii(received_at, channel)
        return self.normal(received_at, channel)


def generate(
    seed: int = DEFAULT_SEED, end_date: date = DEFAULT_END_DATE, count: int = DEFAULT_COUNT
) -> tuple[list[Item], list[Truth]]:
    window = make_window(end_date)
    rng = random.Random(seed)  # noqa: S311  # sample data, not security
    builder = _Builder(rng, window)

    days = window.days
    picked = rng.choices(days, weights=[day_weight(window, d) for d in days], k=count)
    # Office-ish hours, with some evening traffic; seconds stay zero.
    moments = sorted(
        datetime.combine(day, time(rng.choice(range(7, 23)), rng.randrange(60))) for day in picked
    )

    items, truths = [], []
    for number, moment in enumerate(moments, 1):
        draft = builder.item(moment)
        external_id = f"OH-{number:06d}"
        items.append(
            Item(
                external_id=external_id,
                channel=draft.channel,
                product=draft.product.name,
                received_at=draft.received_at,
                rating=draft.rating,
                text=draft.text,
            )
        )
        truths.append(
            Truth(
                external_id=external_id,
                topics=tuple(t for t in TopicCode if t in draft.topics),
                sentiment=draft.sentiment,
                urgency=draft.urgency,
                kind=draft.kind,
            )
        )
    return items, truths
