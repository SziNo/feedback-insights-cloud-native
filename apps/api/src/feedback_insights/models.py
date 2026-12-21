"""The database tables (SQLAlchemy 2, typed).

The core of the domain (feedback items, the fixed topic list and the link between
them, A2), the login tables (users, sessions, failed logins, A3), the import and
export records (A4), an item's queue state (A5b), and the corrections, the
reprocessing log and the weekly digests (A7).

All times are UTC. MySQL DATETIME holds no time zone, so every connection sets its
session time zone to UTC (see db.py) and the code only writes UTC values.
"""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    false,
    func,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from feedback_insights.vocabulary import (
    Channel,
    CorrectionField,
    ImportSource,
    ImportStatus,
    Role,
    Sentiment,
    Status,
    TopicSource,
    Urgency,
)

# Fixed constraint names: a later migration that drops or changes a constraint has
# to know its name, and MySQL's generated names differ between versions.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# Stated per table, so the tables do not depend on the server's defaults (an RDS
# parameter group may differ from the local container). utf8mb4: emoji and every
# language fit; 0900_ai_ci: MySQL's current Unicode collation, case-insensitive.
TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_0900_ai_ci",
}


def str_enum[E: StrEnum](enum: type[E], name: str) -> Enum:
    # A VARCHAR with a CHECK constraint, not a native MySQL ENUM: adding a value to
    # a native ENUM is an ALTER TABLE, and it sorts by position, not by name.
    # values_callable stores the lowercase value ("app_review"), not the member
    # name ("APP_REVIEW"), so the database holds what the CSV and the API use.
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=max(len(member.value) for member in enum),
        values_callable=lambda members: [member.value for member in members],
        validate_strings=True,
    )


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Topic(Base):
    __tablename__ = "topic"
    __table_args__ = TABLE_ARGS

    # Small, fixed ids: the rows are written by the migration, not by the app.
    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    label: Mapped[str] = mapped_column(String(64))


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
        CheckConstraint("sentiment_score BETWEEN -1 AND 1", name="sentiment_score_range"),
        # The free-text search (MATCH ... AGAINST). InnoDB keeps it up to date on
        # every insert; a new row is searchable once its transaction commits.
        Index("ft_feedback_text", "text", mysql_prefix="FULLTEXT"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # The id the item had in the source system. Optional, because not every
    # company's export has one; MySQL allows any number of NULLs in a UNIQUE index.
    external_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    channel: Mapped[Channel] = mapped_column(str_enum(Channel, "channel"))
    # Indexed for the product filter and the list of products the filter offers.
    product: Mapped[str | None] = mapped_column(String(100), index=True)
    language: Mapped[str] = mapped_column(String(8), server_default="en")
    text: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    # Stars (1-5) from app reviews and surveys; NULL elsewhere.
    rating: Mapped[int | None] = mapped_column(SmallInteger)

    # The processing state. "new" is the worker's outbox: its dispatcher sends a
    # queue message for every new item (see worker/dispatch.py). Indexed alone,
    # because InnoDB makes that (status, id): the dispatcher's "oldest new items
    # first" then reads and locks only the rows it takes.
    status: Mapped[Status] = mapped_column(
        str_enum(Status, "status"), server_default=Status.NEW.value, index=True
    )
    # When the status last changed (NULL for an item never touched by the
    # worker). A claim older than the visibility timeout is dead; an item stuck
    # longer than QUEUE_STALE_MINUTES gets a new message.
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Why the last attempt failed: field names and short reasons, never the text
    # (a model's answer may quote personal data).
    last_error: Mapped[str | None] = mapped_column(String(255))

    # The AI's tags: NULL until the item is processed.
    sentiment: Mapped[Sentiment | None] = mapped_column(str_enum(Sentiment, "sentiment"))
    sentiment_score: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    urgency: Mapped[Urgency | None] = mapped_column(str_enum(Urgency, "urgency"))
    summary: Mapped[str | None] = mapped_column(String(300))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Which model and which prompt produced the tags, so a reprocessing after a
    # change can pick exactly the items tagged by the old version.
    model_id: Mapped[str | None] = mapped_column(String(128))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    # Set when a person corrected the tags: the AI never overwrites them again.
    human_reviewed: Mapped[bool] = mapped_column(server_default=false())

    # The import that brought the item; NULL once that job's record is deleted.
    import_job_id: Mapped[int | None] = mapped_column(
        ForeignKey("import_job.id", ondelete="SET NULL"), index=True
    )
    # SHA-256 of the item's content, set only when the item has no external_id:
    # then it is the de-duplication key, and the unique index (any number of
    # NULLs allowed) decides. Items with an external_id are told apart by it, so
    # two items with different source ids but the same words stay two items.
    content_hash: Mapped[str | None] = mapped_column(String(64), unique=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    topic_links: Mapped[list[FeedbackTopic]] = relationship(
        back_populates="feedback", cascade="all, delete-orphan", passive_deletes=True
    )


class FeedbackTopic(Base):
    """One topic of one item, and who set it: the AI (with a confidence) or a person."""

    __tablename__ = "feedback_topic"
    __table_args__ = (
        CheckConstraint("confidence BETWEEN 0 AND 1", name="confidence_range"),
        # The topic filter asks "which items have topic X": the primary key starts
        # with feedback_id, so it cannot answer that; this index can, without
        # touching the table.
        Index(None, "topic_id", "feedback_id"),
        TABLE_ARGS,
    )

    # The database deletes the links with the item, even if a delete bypasses the ORM.
    feedback_id: Mapped[int] = mapped_column(
        ForeignKey("feedback.id", ondelete="CASCADE"), primary_key=True
    )
    topic_id: Mapped[int] = mapped_column(ForeignKey("topic.id"), primary_key=True)
    source: Mapped[TopicSource] = mapped_column(str_enum(TopicSource, "source"))
    # NULL for a person's tag: a person does not give a confidence.
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))

    feedback: Mapped[Feedback] = relationship(back_populates="topic_links")
    topic: Mapped[Topic] = relationship()


class User(Base):
    """A person who can log in. There is no public sign-up: admins create users."""

    # USER is a MySQL keyword; app_user needs no quoting anywhere.
    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("failed_logins >= 0", name="failed_logins_not_negative"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # A username, not an e-mail address: the app sends no e-mail, so an address
    # would be personal data with no use. The collation is case-insensitive, so
    # "Admin" and "admin" cannot both exist.
    username: Mapped[str] = mapped_column(String(64), unique=True)
    # The whole argon2id string: algorithm, parameters, salt and hash.
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(str_enum(Role, "role"))
    is_active: Mapped[bool] = mapped_column(server_default=true())
    # Set when an admin chose the password: the user must replace it first.
    must_change_password: Mapped[bool] = mapped_column(server_default=false())
    # Failed logins in a row, and the lock they caused. In the database, not in
    # memory: with several api copies an in-memory counter would protect nothing.
    failed_logins: Mapped[int] = mapped_column(Integer, server_default="0")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    password_changed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class UserSession(Base):
    """A logged-in browser. The session token is stored only as a hash: a leaked
    table or backup gives no usable session."""

    __tablename__ = "user_session"
    __table_args__ = (TABLE_ARGS,)

    # SHA-256 (hex) of the random token in the cookie.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    # The CSRF token the frontend sends in X-CSRF-Token. Stored as it is, unlike
    # the session token: GET /api/auth/me must be able to hand it back to a
    # reloaded page, and without the session cookie it is worth nothing.
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime)
    # The absolute end; the idle timeout is counted from last_seen_at.
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    # Shown to the user and the admin later ("signed in from ..."); 45 fits IPv6.
    ip: Mapped[str] = mapped_column(String(45))
    user_agent: Mapped[str] = mapped_column(String(255))

    user: Mapped[User] = relationship()


class LoginFailure(Base):
    """One failed login, by client IP: the per-IP limit counts these rows.

    Not linked to a user: guesses at usernames that do not exist count as well.
    """

    __tablename__ = "login_failure"
    __table_args__ = (Index(None, "ip", "created_at"), TABLE_ARGS)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ip: Mapped[str] = mapped_column(String(45))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class ImportJob(Base):
    """One CSV import and its result. Rows and counts commit together, so a job
    that is "done" always matches the items it brought."""

    __tablename__ = "import_job"
    __table_args__ = (TABLE_ARGS,)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # NULL for the CLI, which runs without a login.
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )
    source: Mapped[ImportSource] = mapped_column(str_enum(ImportSource, "source"))
    filename: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[ImportStatus] = mapped_column(str_enum(ImportStatus, "status"))
    rows_total: Mapped[int] = mapped_column(Integer, server_default="0")
    rows_new: Mapped[int] = mapped_column(Integer, server_default="0")
    rows_duplicate: Mapped[int] = mapped_column(Integer, server_default="0")
    rows_invalid: Mapped[int] = mapped_column(Integer, server_default="0")
    # The first row errors (line, external id, code, message): enough to fix a
    # file, bounded so a file of 50,000 bad rows does not make a huge row.
    errors: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)


class ExportLog(Base):
    """Every export, with who ran it and with which filters: the export is the
    one way data leaves the app in bulk."""

    __tablename__ = "export_log"
    __table_args__ = (TABLE_ARGS,)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    # Kept when the user is deleted (users are only disabled today, but the log
    # must outlive them either way).
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )
    filters: Mapped[dict[str, object]] = mapped_column(JSON)
    row_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class TagCorrection(Base):
    """One change a person made to an item's tags: who, when, from what to what.

    The model and prompt that produced the replaced tag are copied in, so the
    corrections show later where each model version is most often wrong, even
    after the item was reprocessed.
    """

    __tablename__ = "tag_correction"
    __table_args__ = (
        # The item's history, newest first.
        Index(None, "feedback_id", "created_at"),
        # "Which field is corrected most, and when": a later report.
        Index(None, "field", "created_at"),
        TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    feedback_id: Mapped[int] = mapped_column(ForeignKey("feedback.id", ondelete="CASCADE"))
    # Kept when the user is deleted: the correction stays a fact.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )
    field: Mapped[CorrectionField] = mapped_column(str_enum(CorrectionField, "field"))
    # NULL means "none": a topic added has no old value, a removed one no new value,
    # and an item the AI never tagged has no old sentiment.
    old_value: Mapped[str | None] = mapped_column(String(32))
    new_value: Mapped[str | None] = mapped_column(String(32))
    model_id: Mapped[str | None] = mapped_column(String(128))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class ReprocessLog(Base):
    """Every reprocessing an admin started: it may cost money (a Bedrock call per
    ten items), so who, which items and the estimate are kept."""

    __tablename__ = "reprocess_log"
    __table_args__ = (TABLE_ARGS,)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), index=True
    )
    filters: Mapped[dict[str, object]] = mapped_column(JSON)
    # The items actually put back, not the dry run's count.
    item_count: Mapped[int] = mapped_column(Integer)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    created_at: Mapped[datetime] = mapped_column(DateTime, index=True)


class WeeklyDigest(Base):
    """What changed in one week (Monday to Sunday, UTC, by received_at).

    One row per week: the digest command writes it again when it runs again
    (a CronJob may run twice), and the latest numbers win.
    """

    __tablename__ = "weekly_digest"
    __table_args__ = (TABLE_ARGS,)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    week_start: Mapped[date] = mapped_column(Date, unique=True)
    item_count: Mapped[int] = mapped_column(Integer)
    tagged_count: Mapped[int] = mapped_column(Integer)
    # The numbers behind the text, for the dashboard's own rendering.
    data: Mapped[dict[str, object]] = mapped_column(JSON)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
