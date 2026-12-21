"""The CSV checks, without a database: every row of broken.csv, and the errors of a
whole file, built here."""

from datetime import datetime
from pathlib import Path

import pytest

from feedback_insights.imports.parse import (
    MAX_TEXT_CHARS,
    FileError,
    ParsedRow,
    ParseResult,
    parse_csv,
)
from feedback_insights.vocabulary import Channel

SAMPLE = Path(__file__).parent.parent / "sample-data"
NOW = datetime(2026, 12, 20, 12, 0)
HEADER = "external_id,channel,product,received_at,rating,text\n"


def _parse(data: bytes | str, max_rows: int = 1000) -> ParseResult:
    raw = data.encode() if isinstance(data, str) else data
    return parse_csv(raw, NOW, max_rows)


def _file_error(data: bytes | str, max_rows: int = 1000) -> str:
    raw = data.encode() if isinstance(data, str) else data
    with pytest.raises(FileError) as excinfo:
        parse_csv(raw, NOW, max_rows)
    return excinfo.value.code


def test_every_broken_row_gives_exactly_its_own_error() -> None:
    result = parse_csv((SAMPLE / "broken.csv").read_bytes(), NOW, 1000)
    by_id = {e.external_id: e.code for e in result.errors}
    assert by_id == {
        "BROKEN-empty-text": "empty_text",
        "BROKEN-bad-date": "bad_date",
        "BROKEN-future-date": "future_date",
        "BROKEN-unknown-channel": "bad_channel",
        "BROKEN-missing-channel": "missing_channel",
        "BROKEN-rating-out-of-range": "bad_rating",
        "BROKEN-rating-not-a-number": "bad_rating",
        "BROKEN-rating-on-unrated-channel": "rating_not_allowed",
        "BROKEN-text-too-long": "text_too_long",
        "BROKEN-bad-utf8": "invalid_utf8",
        "BROKEN-missing-field": "missing_field",
        "BROKEN-extra-field": "extra_field",
    }
    assert result.rows_total == 17
    # The duplicate pair is valid row by row: telling them apart is the
    # import's de-duplication, not the parser's job.
    assert [r.external_id for r in result.rows] == [
        "GOOD-1",
        None,
        "BROKEN-duplicate-id",
        "BROKEN-duplicate-id",
        "GOOD-2",
    ]


def test_errors_name_the_line_where_the_row_starts() -> None:
    result = parse_csv((SAMPLE / "broken.csv").read_bytes(), NOW, 1000)
    lines = {e.external_id: e.line for e in result.errors}
    # broken.csv: header on line 1, GOOD-1 on 2, the id-less row on 3.
    assert lines["BROKEN-empty-text"] == 4
    assert lines["BROKEN-extra-field"] == 17


def test_the_sample_file_is_entirely_valid() -> None:
    result = parse_csv((SAMPLE / "feedback.csv").read_bytes(), NOW, 50_000)
    assert result.rows_total == 4000
    assert result.errors == []


def test_a_valid_row_is_parsed_into_utc_values() -> None:
    result = _parse(
        HEADER + 'X-1,survey,Air fryer,2026-03-02T11:15:00+01:00,4,"  Good, ""really"" "\n'
    )
    row = result.rows[0]
    assert row.channel is Channel.SURVEY
    assert row.received_at == datetime(2026, 3, 2, 10, 15)
    assert row.rating == 4
    assert row.text == 'Good, "really"'


def test_a_quoted_text_over_several_lines_keeps_its_start_line() -> None:
    result = _parse(
        HEADER + 'A,email,,2026-03-02T10:15:00Z,,"line one\nline two"\nB,email,,bad,,x\n'
    )
    assert result.rows[0].text == "line one\nline two"
    assert result.errors[0].line == 4


def test_columns_may_come_in_any_order_and_optional_ones_may_be_missing() -> None:
    result = _parse("text,received_at,channel\nHello,2026-03-02T10:15:00Z,chat\n")
    assert result.rows[0].external_id is None
    assert result.rows[0].rating is None


def test_a_utf8_bom_is_accepted() -> None:
    result = _parse(b"\xef\xbb\xbf" + (HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n").encode())
    assert len(result.rows) == 1


def test_blank_lines_are_skipped_and_not_counted() -> None:
    result = _parse(HEADER + "\nA,chat,,2026-03-02T10:15:00Z,,Hi\n\n")
    assert result.rows_total == 1


def test_a_date_without_a_time_zone_is_refused() -> None:
    result = _parse(HEADER + "A,chat,,2026-03-02T10:15:00,,Hi\n")
    assert result.errors[0].code == "bad_date"


def test_a_few_minutes_of_clock_difference_is_not_the_future() -> None:
    result = _parse(HEADER + "A,chat,,2026-12-20T12:04:00Z,,Hi\nB,chat,,2026-12-20T12:06:00Z,,Hi\n")
    assert [r.external_id for r in result.rows] == ["A"]
    assert result.errors[0].code == "future_date"


def test_rating_must_be_plain_digits() -> None:
    result = _parse(
        HEADER + "A,survey,,2026-03-02T10:15:00Z,4.0,x\nB,survey,,2026-03-02T10:15:00Z,٤,x\n"
    )
    assert [e.code for e in result.errors] == ["bad_rating", "bad_rating"]


def test_text_at_the_limit_passes_and_one_more_fails() -> None:
    ok = "a" * MAX_TEXT_CHARS
    result = _parse(
        HEADER + f"A,chat,,2026-03-02T10:15:00Z,,{ok}\nB,chat,,2026-03-02T10:15:00Z,,{ok}b\n"
    )
    assert [r.external_id for r in result.rows] == ["A"]
    assert result.errors[0].code == "text_too_long"


def test_too_long_external_id_and_product_are_row_errors() -> None:
    result = _parse(
        HEADER
        + f"{'i' * 65},chat,,2026-03-02T10:15:00Z,,x\n"
        + f"B,chat,{'p' * 101},2026-03-02T10:15:00Z,,x\n"
    )
    assert [e.code for e in result.errors] == [
        "external_id_too_long",
        "product_too_long",
    ]


def test_bad_bytes_in_the_external_id_are_shown_safely() -> None:
    result = _parse(HEADER.encode() + b"ID-\xff,chat,,2026-03-02T10:15:00Z,,x\n")
    error = result.errors[0]
    assert error.code == "invalid_utf8"
    assert error.external_id == "ID-�"


def test_the_content_hash_ignores_nothing_that_tells_items_apart() -> None:
    def row(**changes: object) -> ParsedRow:
        values: dict[str, object] = {
            "line": 2,
            "external_id": None,
            "channel": Channel.CHAT,
            "product": "Phone",
            "received_at": datetime(2026, 3, 2, 10, 15),
            "rating": None,
            "text": "Hello",
        }
        values.update(changes)
        return ParsedRow(**values)  # type: ignore[arg-type]

    base = row().content_hash()
    assert row(line=99).content_hash() == base
    assert row(channel=Channel.EMAIL).content_hash() != base
    assert row(product=None).content_hash() != base
    assert row(text="Hello!").content_hash() != base
    assert row(received_at=datetime(2026, 3, 2, 10, 16)).content_hash() != base
    # The separator keeps field borders: ("Phone", "Hello") is not ("PhoneH", "ello").
    assert row(product="PhoneH", text="ello").content_hash() != base


def test_external_ids_are_compared_without_case() -> None:
    result = _parse(
        HEADER + "oh-1,chat,,2026-03-02T10:15:00Z,,x\nOH-1,chat,,2026-03-02T10:15:00Z,,y\n"
    )
    keys = {r.dedup_key() for r in result.rows}
    assert len(keys) == 1


# --- errors of the whole file -------------------------------------------------------


def test_an_empty_file_is_refused() -> None:
    assert _file_error(b"") == "empty_file"
    assert _file_error(b"\n\n") == "empty_file"


def test_utf16_is_refused() -> None:
    assert _file_error((HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n").encode("utf-16")) == (
        "invalid_encoding"
    )


def test_a_latin1_file_fails_row_by_row_not_as_a_whole() -> None:
    # Latin-1 has no NUL bytes: it cannot be told from UTF-8 by the file alone,
    # so each row with an accent is refused, and the plain rows still import.
    data = HEADER + "A,chat,,2026-03-02T10:15:00Z,,Café\nB,chat,,2026-03-02T10:15:00Z,,Tea\n"
    result = _parse(data.encode("latin-1"))
    assert [e.code for e in result.errors] == ["invalid_utf8"]
    assert [r.external_id for r in result.rows] == ["B"]


def test_a_missing_required_column_is_refused() -> None:
    assert _file_error("external_id,channel,text\nA,chat,Hi\n") == "invalid_header"


def test_an_unknown_column_is_refused() -> None:
    assert _file_error("channel,received_at,text,ratting\n") == "invalid_header"


def test_a_column_named_twice_is_refused() -> None:
    assert _file_error("channel,received_at,text,text\n") == "invalid_header"


def test_too_many_rows_are_refused() -> None:
    rows = "".join(f"A{i},chat,,2026-03-02T10:15:00Z,,Hi\n" for i in range(3))
    assert _file_error(HEADER + rows, max_rows=2) == "too_many_rows"
    assert _parse(HEADER + rows, max_rows=3).rows_total == 3


def test_an_unclosed_quote_is_refused() -> None:
    assert _file_error(HEADER + 'A,chat,,2026-03-02T10:15:00Z,,"never closed\n') == "invalid_csv"
