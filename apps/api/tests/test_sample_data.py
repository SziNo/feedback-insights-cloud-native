"""The committed files in sample-data/ are exactly what the generator writes, and
broken.csv holds the errors its row ids promise."""

import csv
import io
from pathlib import Path

import pytest

from feedback_insights.generator.trends import DEFAULT_END_DATE
from feedback_insights.generator.write import (
    BROKEN_FILE,
    FEEDBACK_COLUMNS,
    FEEDBACK_FILE,
    TOO_LONG_TEXT_CHARS,
    TRUTH_FILE,
    write_all,
)

SAMPLE_DATA = Path(__file__).resolve().parents[1] / "sample-data"


@pytest.mark.parametrize("name", [FEEDBACK_FILE, TRUTH_FILE, BROKEN_FILE])
def test_committed_files_equal_a_fresh_run(tmp_path: Path, name: str) -> None:
    # If this fails, the generator changed: run `feedback-insights generate` and
    # commit the new files together with the change.
    write_all(tmp_path, seed=42, end_date=DEFAULT_END_DATE, count=4000)
    assert (tmp_path / name).read_bytes() == (SAMPLE_DATA / name).read_bytes()


def _broken_rows() -> list[list[str]]:
    raw = (SAMPLE_DATA / BROKEN_FILE).read_bytes()
    # errors="replace" only to read the file here; the import must refuse that row.
    return list(csv.reader(io.StringIO(raw.decode("utf-8", errors="replace"))))


def test_broken_csv_has_every_kind_of_error() -> None:
    header, *rows = _broken_rows()
    assert header == FEEDBACK_COLUMNS
    ids = [row[0] for row in rows]
    assert {i for i in ids if i.startswith("BROKEN-")} == {
        "BROKEN-empty-text",
        "BROKEN-bad-date",
        "BROKEN-future-date",
        "BROKEN-unknown-channel",
        "BROKEN-missing-channel",
        "BROKEN-rating-out-of-range",
        "BROKEN-rating-not-a-number",
        "BROKEN-rating-on-unrated-channel",
        "BROKEN-duplicate-id",
        "BROKEN-text-too-long",
        "BROKEN-bad-utf8",
        "BROKEN-missing-field",
        "BROKEN-extra-field",
    }
    assert ids.count("BROKEN-duplicate-id") == 2
    assert ids.count("GOOD-1") == 1
    assert "GOOD-2" in ids


def test_broken_csv_rows_break_what_they_say() -> None:
    _, *rows = _broken_rows()
    by_id = {row[0]: row for row in rows if row[0]}
    assert len(by_id["BROKEN-missing-field"]) == len(FEEDBACK_COLUMNS) - 1
    assert len(by_id["BROKEN-extra-field"]) == len(FEEDBACK_COLUMNS) + 1
    assert len(by_id["BROKEN-text-too-long"][5]) >= TOO_LONG_TEXT_CHARS
    assert by_id["BROKEN-future-date"][3] > f"{DEFAULT_END_DATE.isoformat()}T23:59:59Z"
    raw = (SAMPLE_DATA / BROKEN_FILE).read_bytes()
    with pytest.raises(UnicodeDecodeError):
        raw.decode("utf-8")
    # Only the one row is bad: without it, the file is valid UTF-8.
    good = b"\n".join(line for line in raw.split(b"\n") if not line.startswith(b"BROKEN-bad-utf8"))
    good.decode("utf-8")


def test_sample_feedback_has_no_tags() -> None:
    # The import file must never carry the answers.
    with (SAMPLE_DATA / FEEDBACK_FILE).open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert header == FEEDBACK_COLUMNS
