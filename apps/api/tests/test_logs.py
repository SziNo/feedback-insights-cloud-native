import json
import logging
import sys
from pathlib import Path

from feedback_insights.logs import JsonFormatter


def _format(record: logging.LogRecord) -> dict[str, object]:
    parsed: dict[str, object] = json.loads(JsonFormatter().format(record))
    return parsed


def test_one_json_object_with_the_extra_fields() -> None:
    record = logging.makeLogRecord(
        {"name": "http.request", "levelname": "INFO", "msg": "request", "status": 200}
    )
    entry = _format(record)
    assert entry["logger"] == "http.request"
    assert entry["level"] == "info"
    assert entry["message"] == "request"
    assert entry["status"] == 200
    assert "time" in entry


def test_non_json_values_do_not_break_the_line() -> None:
    record = logging.makeLogRecord({"msg": "x", "where": Path("data/report.csv")})
    assert _format(record)["where"] == "data/report.csv"


def test_exception_is_included() -> None:
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", None, None)
        record.exc_info = sys.exc_info()
    entry = _format(record)
    assert "RuntimeError: boom" in str(entry["exception"])
