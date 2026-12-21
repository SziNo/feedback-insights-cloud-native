"""Reading an import CSV: the file's checks, then one check per row.

Pure functions, no database: the same parse serves the dry run and the real
import, and the tests can run every case of `broken.csv` without MySQL.

A problem with the whole file (another encoding, a wrong header, too big) stops
the import with one error. A problem with a row only skips that row: one bad line
in a file of 4,000 must not throw the other 3,999 away.
"""

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from feedback_insights.vocabulary import RATED_CHANNELS, Channel

REQUIRED_COLUMNS = ("channel", "received_at", "text")
OPTIONAL_COLUMNS = ("external_id", "product", "rating")
KNOWN_COLUMNS = frozenset(REQUIRED_COLUMNS + OPTIONAL_COLUMNS)

# Longer than any real piece of feedback, well inside what a MySQL TEXT holds
# (65,535 bytes; 10,000 characters are at most 40,000 bytes in utf8mb4).
MAX_TEXT_CHARS = 10_000
MAX_EXTERNAL_ID_CHARS = 64
MAX_PRODUCT_CHARS = 100
# A source system's clock may run a little ahead of ours; more than this is a
# wrong date, not a clock difference.
FUTURE_TOLERANCE = timedelta(minutes=5)

UTF8_BOM = b"\xef\xbb\xbf"
UTF16_BOMS = (b"\xff\xfe", b"\xfe\xff")

# Python's csv module refuses a field over 131,072 characters by default and
# raises an error that would stop the whole file. The byte limit of the upload
# already bounds every field, so the module's own limit is lifted, and a too-long
# text becomes that row's error instead. (A process-wide setting, but nothing else
# in the app reads CSV.)
csv.field_size_limit(1 << 30)


class FileError(Exception):
    """The whole file is refused; `code` is the API error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class RowError:
    # The line in the file where the row starts (the header is line 1), so a
    # spreadsheet user can find it.
    line: int
    external_id: str | None
    code: str
    message: str


@dataclass(frozen=True)
class ParsedRow:
    line: int
    external_id: str | None
    channel: Channel
    product: str | None
    received_at: datetime  # naive UTC, as the database holds it
    rating: int | None
    text: str

    def content_hash(self) -> str:
        """The de-duplication key of a row without an external_id."""
        # The unit separator cannot appear in a field, so ("ab", "c") and
        # ("a", "bc") never give the same input.
        parts = (
            self.channel.value,
            self.received_at.isoformat(),
            self.product or "",
            self.text,
        )
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()

    def dedup_key(self) -> tuple[str, str]:
        # casefold: the external_id column's collation ignores case, so "oh-1"
        # and "OH-1" are the same item to the database, and must be here too.
        if self.external_id is not None:
            return ("external_id", self.external_id.casefold())
        return ("content_hash", self.content_hash())


@dataclass(frozen=True)
class ParseResult:
    rows: list[ParsedRow]
    errors: list[RowError]
    rows_total: int


class _RowRefusedError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _decode(data: bytes) -> str:
    if not data.strip():
        raise FileError("empty_file", "The file is empty.")
    if data.startswith(UTF16_BOMS) or b"\x00" in data:
        # UTF-16 (Excel's "Unicode text") is full of NUL bytes; UTF-8 text never
        # contains one.
        raise FileError("invalid_encoding", "The file must be UTF-8 (it looks like UTF-16).")
    data = data.removeprefix(UTF8_BOM)  # Excel's "CSV UTF-8" starts with one
    # surrogateescape keeps bytes that are not UTF-8 as markers instead of
    # failing the whole file; the row that holds them is then refused alone.
    return data.decode("utf-8", errors="surrogateescape")


def _has_bad_bytes(value: str) -> bool:
    return any("\udc80" <= ch <= "\udcff" for ch in value)


def _printable(value: str) -> str:
    """A value that may hold undecodable bytes, made safe to show and store."""
    return value.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="replace")


def _header(record: list[str]) -> list[str]:
    names = [name.strip() for name in record]
    duplicates = sorted({n for n in names if names.count(n) > 1})
    if duplicates:
        raise FileError("invalid_header", f"Columns appear twice: {', '.join(duplicates)}.")
    missing = [c for c in REQUIRED_COLUMNS if c not in names]
    if missing:
        raise FileError("invalid_header", f"Required columns are missing: {', '.join(missing)}.")
    unknown = [n for n in names if n not in KNOWN_COLUMNS]
    if unknown:
        # Refused, not ignored: a misspelt "ratting" column would otherwise drop
        # every rating without a word.
        raise FileError(
            "invalid_header",
            f"Unknown columns: {', '.join(unknown)}. "
            f"Allowed: {', '.join(REQUIRED_COLUMNS + OPTIONAL_COLUMNS)}.",
        )
    return names


def _received_at(value: str, now: datetime) -> datetime:
    if not value:
        raise _RowRefusedError("missing_date", "received_at is empty.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise _RowRefusedError(
            "bad_date", "received_at must be an ISO 8601 date and time, e.g. 2026-03-02T10:15:00Z."
        ) from None
    if parsed.tzinfo is None:
        # Without a zone the same text means different instants in different
        # offices; guessing would shift trends by hours.
        raise _RowRefusedError("bad_date", "received_at needs a time zone (Z or +hh:mm).")
    utc = parsed.astimezone(UTC).replace(tzinfo=None, microsecond=0)
    if utc > now + FUTURE_TOLERANCE:
        raise _RowRefusedError("future_date", "received_at is in the future.")
    return utc


def _rating(value: str, channel: Channel) -> int | None:
    if not value:
        return None
    if channel not in RATED_CHANNELS:
        raise _RowRefusedError(
            "rating_not_allowed", f"Only app_review and survey items have a rating, not {channel}."
        )
    if not value.isdecimal() or not value.isascii():
        raise _RowRefusedError("bad_rating", "rating must be a whole number from 1 to 5.")
    rating = int(value)
    if not 1 <= rating <= 5:
        raise _RowRefusedError("bad_rating", "rating must be a whole number from 1 to 5.")
    return rating


def _row(fields: dict[str, str], line: int, now: datetime) -> ParsedRow:
    if any(_has_bad_bytes(v) for v in fields.values()):
        raise _RowRefusedError("invalid_utf8", "The row contains bytes that are not UTF-8.")

    external_id = fields.get("external_id", "").strip() or None
    if external_id is not None and len(external_id) > MAX_EXTERNAL_ID_CHARS:
        raise _RowRefusedError(
            "external_id_too_long", f"external_id is longer than {MAX_EXTERNAL_ID_CHARS}."
        )

    channel_value = fields["channel"].strip()
    if not channel_value:
        raise _RowRefusedError("missing_channel", "channel is empty.")
    try:
        channel = Channel(channel_value)
    except ValueError:
        allowed = ", ".join(c.value for c in Channel)
        raise _RowRefusedError(
            "bad_channel", f"Unknown channel '{channel_value}'; allowed: {allowed}."
        ) from None

    received_at = _received_at(fields["received_at"].strip(), now)
    rating = _rating(fields.get("rating", "").strip(), channel)

    product = fields.get("product", "").strip() or None
    if product is not None and len(product) > MAX_PRODUCT_CHARS:
        raise _RowRefusedError("product_too_long", f"product is longer than {MAX_PRODUCT_CHARS}.")

    text = fields["text"].strip()
    if not text:
        raise _RowRefusedError("empty_text", "text is empty.")
    if len(text) > MAX_TEXT_CHARS:
        raise _RowRefusedError(
            "text_too_long", f"text is longer than {MAX_TEXT_CHARS:,} characters."
        )

    return ParsedRow(
        line=line,
        external_id=external_id,
        channel=channel,
        product=product,
        received_at=received_at,
        rating=rating,
        text=text,
    )


def parse_csv(data: bytes, now: datetime, max_rows: int) -> ParseResult:
    """Check a whole file. Raises FileError; returns the valid rows and the row errors."""
    reader = csv.reader(io.StringIO(_decode(data), newline=""), strict=True)
    rows: list[ParsedRow] = []
    errors: list[RowError] = []
    rows_total = 0
    header: list[str] | None = None
    line = 1
    try:
        for record in reader:
            # reader.line_num is the line where this record ended; a quoted text
            # may span several lines, so the start is remembered separately.
            start, line = line, reader.line_num + 1
            if not record:  # a blank line
                continue
            if header is None:
                header = _header(record)
                continue
            rows_total += 1
            if rows_total > max_rows:
                raise FileError("too_many_rows", f"The file has more than {max_rows:,} rows.")
            try:
                if len(record) != len(header):
                    code = "missing_field" if len(record) < len(header) else "extra_field"
                    raise _RowRefusedError(
                        code, f"The row has {len(record)} fields; the header has {len(header)}."
                    )
                rows.append(_row(dict(zip(header, record, strict=True)), start, now))
            except _RowRefusedError as problem:
                raw_id = ""
                if "external_id" in header and header.index("external_id") < len(record):
                    raw_id = record[header.index("external_id")].strip()
                errors.append(
                    RowError(
                        line=start,
                        external_id=_printable(raw_id)[:MAX_EXTERNAL_ID_CHARS] or None,
                        code=problem.code,
                        message=problem.message,
                    )
                )
    except csv.Error as exc:
        # A quote that is never closed, for example: the rest of the file cannot
        # be read reliably, so the whole file is refused.
        raise FileError(
            "invalid_csv", f"The file is not valid CSV near line {line}: {exc}."
        ) from None
    if header is None:
        raise FileError("empty_file", "The file has no header row.")
    return ParseResult(rows=rows, errors=errors, rows_total=rows_total)
