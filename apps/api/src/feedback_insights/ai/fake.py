"""The fake provider: deterministic, keyword-based, free.

For local runs, compose and the tests, where no AWS account exists. It has its own
keyword lists and does not import the generator's templates, but both describe the
same small world in similar words, so its eval score is expected to be high and
says nothing about a real model. It cannot follow an instruction in a text at all,
so it says nothing about prompt injection either; that test belongs to Bedrock.
"""

import re
from collections.abc import Sequence

from feedback_insights.ai.schema import BatchResult, ItemIn, Tags, TopicTag, Usage
from feedback_insights.vocabulary import TOPIC_LABELS, Sentiment, TopicCode, Urgency

T = TopicCode


def _words(*patterns: str) -> re.Pattern[str]:
    # Whole words or phrases, any case; a pattern may end in \w* for word forms.
    return re.compile(r"\b(?:" + "|".join(patterns) + r")\b", re.IGNORECASE)


TOPIC_WORDS: dict[TopicCode, re.Pattern[str]] = {
    T.DELIVERY: _words(
        r"deliver\w*", r"courier", r"parcel", r"tracking", r"depot", r"later than promised"
    ),
    T.PRICE: _words(
        r"prices?",
        r"expensive",
        r"cheaper",
        r"value for money",
        r"discount",
        r"in the sale",
        r"costs?",
        r"shipping fee",
    ),
    T.QUALITY: _words(
        r"broken?",
        r"broke",
        r"cracked",
        r"stopped working",
        r"well made",
        r"quality",
        r"materials",
        r"solid",
        r"works perfectly",
        r"came loose",
        r"burning",
        r"superb",
        r"nothing special",
        r"best",
    ),
    T.BATTERY: _words(r"battery", r"batteries", r"charging", r"charges?"),
    T.CUSTOMER_SERVICE: _words(r"support", r"customer service", r"agent", r"on hold", r"called"),
    T.RETURNS: _words(r"return\w*", r"refund\w*", r"sent the .{1,60}? back", r"send back"),
    T.USABILITY: _words(
        r"set up",
        r"setting up",
        r"settings menu",
        r"manual",
        r"pairing",
        r"intuitive",
        r"ready to use",
        r"options",
        r"beeping",
        r"controls",
    ),
    T.PAYMENT: _words(
        r"payment",
        r"paid",
        r"paying",
        r"charged twice",
        r"cards?",
        r"invoice",
        r"instalments",
        r"bank transfer",
    ),
    T.WARRANTY: _words(r"warranty", r"repair\w*"),
    T.APP_WEBSITE: _words(r"app", r"website", r"log in", r"checkout on"),
}

NEGATIVE = _words(
    r"not",
    r"never",
    r"nobody",
    r"cannot",
    r"broken?",
    r"broke",
    r"cracked",
    r"late",
    r"later than",
    r"rude",
    r"crash\w*",
    r"fail\w*",
    r"freezes",
    r"refused",
    r"rejected",
    r"waited",
    r"waiting",
    r"stuck",
    r"drains",
    r"dies",
    r"barely",
    r"hot",
    r"confusing",
    r"mess",
    r"joke",
    r"wrong",
    r"crushed",
    r"stopped",
    r"loose",
    r"smells?",
    r"toy",
    r"too expensive",
    r"gone up",
    r"higher price",
    r"more than it did",
    r"charged twice",
    r"explains nothing",
    r"still have no",
    r"no refund",
    r"same fault",
    r"faulty",
    r"less",
    r"hate",
    r"rain",
    r"took ages",
    r"took an hour",
    r"missed",
    r"different",
)

POSITIVE = _words(
    r"great",
    r"love",
    r"excellent",
    r"amazing",
    r"fantastic",
    r"wonderful",
    r"fast",
    r"quick\w*",
    r"easy",
    r"helpful",
    r"friendly",
    r"patient",
    r"perfect\w*",
    r"superb",
    r"best",
    r"solid",
    r"well made",
    r"well packed",
    r"simple",
    r"intuitive",
    r"free",
    r"on time",
    r"earlier than",
    r"accurate",
    r"cheaper",
    r"good price",
    r"value for money",
    r"lasts for days",
    r"solved",
    r"right away",
    r"no questions asked",
    r"without any fuss",
    r"clear",
    r"holds well",
)

HIGH_URGENCY = _words(
    r"charged twice",
    r"arrived broken",
    r"burning",
    r"never reached",
    r"left my account",
    r"no refund",
    r"freezes",
    r"gets hot",
    r"marked as delivered",
)

# Above this share of positive words the text is positive, below its negative
# the text is negative; in between, or with no such words at all, neutral.
SENTIMENT_THRESHOLD = 0.2


def _topics(text: str) -> list[TopicTag]:
    hits = {topic: len(pattern.findall(text)) for topic, pattern in TOPIC_WORDS.items()}
    found = sorted((t for t, n in hits.items() if n), key=lambda t: (-hits[t], t.value))
    return [
        # More hits, more confidence; never a certainty from keywords.
        TopicTag(code=t, confidence=round(min(0.95, 0.6 + 0.15 * hits[t]), 3))
        for t in found[:3]
    ]


def _sentiment(text: str) -> tuple[Sentiment, float]:
    negative = len(NEGATIVE.findall(text))
    positive = len(POSITIVE.findall(text))
    if negative + positive == 0:
        return Sentiment.NEUTRAL, 0.0
    score = round((positive - negative) / (positive + negative), 3)
    if score > SENTIMENT_THRESHOLD:
        return Sentiment.POSITIVE, score
    if score < -SENTIMENT_THRESHOLD:
        return Sentiment.NEGATIVE, score
    return Sentiment.NEUTRAL, score


def _summary(sentiment: Sentiment, topics: list[TopicTag]) -> str:
    # A sentence built from the tags, never a quote from the text: no personal
    # data can reach the summary column this way.
    if not topics:
        return f"{sentiment.value.capitalize()} feedback, no listed topic."
    labels = " and ".join(TOPIC_LABELS[t.code].lower() for t in topics)
    return f"{sentiment.value.capitalize()} feedback about {labels}."


def tag_one(item: ItemIn) -> Tags:
    topics = _topics(item.text)
    sentiment, score = _sentiment(item.text)
    if HIGH_URGENCY.search(item.text):
        urgency = Urgency.HIGH
    elif sentiment is Sentiment.NEGATIVE:
        urgency = Urgency.MEDIUM
    else:
        urgency = Urgency.LOW
    return Tags(
        sentiment=sentiment,
        sentiment_score=score,
        urgency=urgency,
        topics=topics,
        summary=_summary(sentiment, topics),
    )


class FakeProvider:
    model_id = "fake"
    # Raise when the keyword lists change, so a reprocessing can find the items
    # tagged by the old lists, exactly as it will for a new Bedrock prompt.
    prompt_version = "fake-1"

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        return BatchResult(tags={item.id: tag_one(item) for item in items}, usage=Usage(calls=1))
