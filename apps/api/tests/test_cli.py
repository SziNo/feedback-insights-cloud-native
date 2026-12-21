"""The commands of the one image: generate, and migrate against a real database."""

import json
import socket
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import Engine, inspect

from feedback_insights.cli import main
from feedback_insights.settings import Settings


def test_generate_writes_the_three_files(tmp_path: Path) -> None:
    main(["generate", "--out-dir", str(tmp_path), "--count", "50", "--end-date", "2026-05-31"])
    feedback = (tmp_path / "feedback.csv").read_text(encoding="utf-8").splitlines()
    truth = (tmp_path / "ground_truth.csv").read_text(encoding="utf-8").splitlines()
    assert len(feedback) == len(truth) == 51  # header + 50
    assert (tmp_path / "broken.csv").exists()


def test_generate_refuses_a_bad_date(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["generate", "--out-dir", str(tmp_path), "--end-date", "30/11/2026"])
    assert exc.value.code == 2


def test_migrate_without_configuration_exits_1(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["migrate"])
    assert exc.value.code == 1
    error = json.loads(capsys.readouterr().err)
    assert error["message"] == "invalid configuration"


def test_migrate_with_an_unreachable_database_exits_1(
    make_settings: Callable[..., Settings],
) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    make_settings(DB_PORT=str(port))  # sets the environment main() reads
    with pytest.raises(SystemExit) as exc:
        main(["migrate"])
    assert exc.value.code == 1


@pytest.mark.mysql
def test_migrate_creates_the_tables(
    make_settings: Callable[..., Settings], mysql_env: dict[str, str], mysql_engine: Engine
) -> None:
    make_settings(**mysql_env)
    main(["migrate"])
    assert {"topic", "feedback", "feedback_topic"} <= set(inspect(mysql_engine).get_table_names())
