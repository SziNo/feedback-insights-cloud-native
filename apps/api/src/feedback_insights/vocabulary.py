"""The fixed values of the domain, in one place.

The database CHECK constraints, the generator, and later the AI provider's output
schema all use these lists, so a value can never exist in one and not the others.
StrEnum: a member is also its plain string, which is what the CSV files and the
database columns hold.
"""

from enum import StrEnum


class Channel(StrEnum):
    EMAIL = "email"
    APP_REVIEW = "app_review"
    SURVEY = "survey"
    CHAT = "chat"


# Only these channels carry a star rating; the mismatch list (stars against the
# AI's sentiment) depends on it.
RATED_CHANNELS = frozenset({Channel.APP_REVIEW, Channel.SURVEY})


class Status(StrEnum):
    NEW = "new"
    QUEUED = "queued"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"


class Sentiment(StrEnum):
    NEGATIVE = "negative"
    NEUTRAL = "neutral"
    POSITIVE = "positive"


class Urgency(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class TopicSource(StrEnum):
    AI = "ai"
    HUMAN = "human"


class TopicCode(StrEnum):
    """The fixed topic list: the model may only choose from it, so tags stay filterable."""

    DELIVERY = "delivery"
    PRICE = "price"
    QUALITY = "quality"
    BATTERY = "battery"
    CUSTOMER_SERVICE = "customer_service"
    RETURNS = "returns"
    USABILITY = "usability"
    PAYMENT = "payment"
    WARRANTY = "warranty"
    APP_WEBSITE = "app_website"


# Labels for people (the frontend, the digest). The order is the topic table's id
# order; a new topic goes at the end so existing ids never change.
TOPIC_LABELS: dict[TopicCode, str] = {
    TopicCode.DELIVERY: "Delivery",
    TopicCode.PRICE: "Price",
    TopicCode.QUALITY: "Product quality",
    TopicCode.BATTERY: "Battery",
    TopicCode.CUSTOMER_SERVICE: "Customer service",
    TopicCode.RETURNS: "Returns and refunds",
    TopicCode.USABILITY: "Ease of use",
    TopicCode.PAYMENT: "Payment",
    TopicCode.WARRANTY: "Warranty and repair",
    TopicCode.APP_WEBSITE: "App and website",
}


class CorrectionField(StrEnum):
    """What a person changed on an item: one correction row per changed field,
    and one per topic added or removed."""

    SENTIMENT = "sentiment"
    URGENCY = "urgency"
    TOPIC = "topic"


class Role(StrEnum):
    """What a user may do: an analyst reads, filters, corrects and exports; an
    admin also imports, reprocesses and manages users."""

    ADMIN = "admin"
    ANALYST = "analyst"


class ImportStatus(StrEnum):
    """An import job's state. There is no "queued": an import runs inside its request."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class ImportSource(StrEnum):
    """Where an import came from: the API (an admin's upload) or the CLI (no user)."""

    API = "api"
    CLI = "cli"
