"""Masking e-mail addresses and phone numbers before a text goes to a provider."""

import csv
import re
from pathlib import Path

import pytest

from feedback_insights.ai.masking import mask_pii

SAMPLE = Path(__file__).parent.parent / "sample-data"


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("Write to maria.91@example.com.", "Write to [email]."),
        ("a.b+tag@mail.example.co.uk", "[email]"),
        ("Call +44 20 7946 0265 please", "Call [phone] please"),
        ("Call 020 7946 0265.", "Call [phone]."),
        ("(020) 7946-0265", "[phone]"),
        ("+44(0)20 7946 0123", "[phone]"),
        ("+1 415 555 1234", "[phone]"),
        ("07700 900123", "[phone]"),
        ("me@example.com or 020 7946 0001", "[email] or [phone]"),
        # The next sentence is not part of the number.
        ("call 020 7946 0123. 15 days later", "call [phone]. 15 days later"),
    ],
)
def test_masks(text: str, masked: str) -> None:
    assert mask_pii(text) == masked


@pytest.mark.parametrize(
    "text",
    [
        "Order OM-2026-381802 is late.",
        "It arrived on 2026-03-14.",
        "Sent on 14 March, 12 days ago.",
        "It costs €4.99 more, about 0.5% up.",
        "The 55-inch 4K smart TV and the 65W USB-C charger.",
        "The battery went from 40 to 5 in minutes.",
        "Ticket 2026 0 1 and 1000 items",
        "an @ sign alone, or user@localhost",
    ],
)
def test_leaves_look_alikes_alone(text: str) -> None:
    assert mask_pii(text) == text


def test_known_gap_numbers_without_plus_or_zero() -> None:
    # Written down as a limit (README, notes): only + and 0 prefixes are known.
    # Real data from North America would need more than this pattern.
    assert mask_pii("call 415-555-1234") == "call 415-555-1234"


def test_whole_sample_pii_masked_and_nothing_else_touched() -> None:
    # The generator planted reserved e-mails and drama phone numbers in the "pii"
    # items, and order numbers and dates as look-alikes everywhere else.
    with (SAMPLE / "ground_truth.csv").open(newline="") as file:
        kind = {row["external_id"]: row["kind"] for row in csv.DictReader(file)}
    with (SAMPLE / "feedback.csv").open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    pii_rows = [r for r in rows if kind[r["external_id"]] == "pii"]
    other_rows = [r for r in rows if kind[r["external_id"]] != "pii"]
    assert len(pii_rows) == 108

    for row in pii_rows:
        masked = mask_pii(row["text"])
        assert "@" not in masked
        assert not re.search(r"7946", masked), masked
        assert "[email]" in masked or "[phone]" in masked
    changed = [r["external_id"] for r in other_rows if mask_pii(r["text"]) != r["text"]]
    assert changed == []
