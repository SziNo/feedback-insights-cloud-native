"""Writes the generated data as three CSV files.

- feedback.csv: what a company would import (A4). No tags: the AI adds them.
- ground_truth.csv: the generator's intent per external_id, for `eval` (A5). Kept
  apart so the import never sees the answers.
- broken.csv: a small file with one deliberate error per row, for the import tests.

UTF-8, a header row, "\n" line ends and UTC times with a "Z", the same on every
machine, so a regenerated file is byte-for-byte equal to the committed one.
"""

import csv
import io
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path

from feedback_insights.generator.generate import Item, Truth, generate

FEEDBACK_COLUMNS = ["external_id", "channel", "product", "received_at", "rating", "text"]
TRUTH_COLUMNS = ["external_id", "topics", "sentiment", "urgency", "kind"]

FEEDBACK_FILE = "feedback.csv"
TRUTH_FILE = "ground_truth.csv"
BROKEN_FILE = "broken.csv"

# Longer than a MySQL TEXT column can hold (65,535 bytes): whatever limit the
# import chooses, this row must be refused.
TOO_LONG_TEXT_CHARS = 70_000
# Replaced by bytes that are not valid UTF-8 after the CSV is encoded.
_BAD_BYTES_MARK = "@@BAD-BYTES@@"


def iso_utc(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _csv_text(header: list[str], rows: Iterable[list[str]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buffer.getvalue()


def feedback_csv(items: Iterable[Item]) -> str:
    return _csv_text(
        FEEDBACK_COLUMNS,
        (
            [
                i.external_id,
                i.channel.value,
                i.product,
                iso_utc(i.received_at),
                "" if i.rating is None else str(i.rating),
                i.text,
            ]
            for i in items
        ),
    )


def truth_csv(truths: Iterable[Truth]) -> str:
    return _csv_text(
        TRUTH_COLUMNS,
        (
            [
                t.external_id,
                ";".join(topic.value for topic in t.topics),
                t.sentiment.value,
                t.urgency.value,
                t.kind.value,
            ]
            for t in truths
        ),
    )


def broken_csv(end_date: date) -> bytes:
    """Each BROKEN-<error> row has exactly that one error; GOOD rows are valid.

    BROKEN-duplicate-id appears twice: the first is valid, the second is the
    duplicate. A short row and a long row break the column count.
    """
    t = "2026-03-02T10:15:00Z"
    future = iso_utc(datetime.combine(end_date + timedelta(days=45), datetime.min.time()))
    rows = [
        ["GOOD-1", "email", "Ohmora Book 14 laptop", t, "", "The laptop arrived late."],
        ["", "chat", "", t, "", "Valid without an external id or a product."],
        ["BROKEN-empty-text", "email", "air fryer", t, "", ""],
        ["BROKEN-bad-date", "email", "air fryer", "31/02/2026", "", "Date is not a date."],
        ["BROKEN-future-date", "email", "air fryer", future, "", "Sent from the future."],
        ["BROKEN-unknown-channel", "fax", "air fryer", t, "", "Nobody faxes any more."],
        ["BROKEN-missing-channel", "", "air fryer", t, "", "Channel is empty."],
        ["BROKEN-rating-out-of-range", "survey", "air fryer", t, "7", "Seven stars."],
        ["BROKEN-rating-not-a-number", "survey", "air fryer", t, "five", "Five stars."],
        [
            "BROKEN-rating-on-unrated-channel",
            "email",
            "air fryer",
            t,
            "4",
            "E-mails have no stars.",
        ],
        ["BROKEN-duplicate-id", "survey", "air fryer", t, "4", "First copy, valid."],
        ["BROKEN-duplicate-id", "survey", "air fryer", t, "4", "Second copy, a duplicate."],
        ["BROKEN-text-too-long", "email", "air fryer", t, "", "long " * (TOO_LONG_TEXT_CHARS // 5)],
        ["BROKEN-bad-utf8", "email", "air fryer", t, "", f"Bad bytes: {_BAD_BYTES_MARK}"],
        ["BROKEN-missing-field", "email", "air fryer", t, ""],
        ["BROKEN-extra-field", "email", "air fryer", t, "", "Text.", "unexpected"],
        ["GOOD-2", "app_review", "Ohmora Buds 2 earbuds", t, "5", 'Great sound, "really" great.'],
    ]
    encoded = _csv_text(FEEDBACK_COLUMNS, rows).encode()
    # 0xFF never occurs in UTF-8.
    return encoded.replace(_BAD_BYTES_MARK.encode(), b"\xff\xfe")


def write_all(out_dir: Path, seed: int, end_date: date, count: int) -> dict[str, int]:
    """Write the three files; returns the number of data rows per file."""
    items, truths = generate(seed=seed, end_date=end_date, count=count)
    out_dir.mkdir(parents=True, exist_ok=True)
    # newline="" keeps our "\n" as it is on every operating system.
    with (out_dir / FEEDBACK_FILE).open("w", encoding="utf-8", newline="") as f:
        f.write(feedback_csv(items))
    with (out_dir / TRUTH_FILE).open("w", encoding="utf-8", newline="") as f:
        f.write(truth_csv(truths))
    broken = broken_csv(end_date)
    (out_dir / BROKEN_FILE).write_bytes(broken)
    # No text in broken.csv holds a line break, so lines minus the header are rows.
    return {
        FEEDBACK_FILE: len(items),
        TRUTH_FILE: len(truths),
        BROKEN_FILE: broken.count(b"\n") - 1,
    }
