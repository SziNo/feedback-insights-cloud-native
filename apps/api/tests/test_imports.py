"""The CSV import through the API and the CLI, against MySQL 9.7."""

import json
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from feedback_insights import cli
from feedback_insights.imports import service
from feedback_insights.imports.parse import ParsedRow
from feedback_insights.models import Feedback, ImportJob
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Role
from tests.conftest import add_user, log_in

pytestmark = pytest.mark.mysql

SAMPLE = Path(__file__).parent.parent / "sample-data"
HEADER = "external_id,channel,product,received_at,rating,text\n"
NewClient = Callable[..., TestClient]


class Uploader:
    """A logged-in client that sends CSV files."""

    def __init__(self, client: TestClient, username: str) -> None:
        self.client = client
        self.csrf = log_in(client, username)

    def upload(
        self,
        data: bytes | str,
        *,
        dry_run: bool = False,
        content_type: str = "text/csv",
        csrf: bool = True,
    ) -> Any:
        raw = data.encode() if isinstance(data, str) else data
        headers = {"Content-Type": content_type}
        if csrf:
            headers["X-CSRF-Token"] = self.csrf
        params = {"dryRun": "true"} if dry_run else {}
        return self.client.post(
            "/api/imports", content=raw, headers=headers, params=params | {"filename": "f.csv"}
        )


@pytest.fixture
def admin(db: Engine, new_client: NewClient) -> Uploader:
    add_user(db, "boss", role=Role.ADMIN)
    return Uploader(new_client(), "boss")


def _count(engine: Engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(Feedback)) or 0


def _jobs(engine: Engine) -> list[ImportJob]:
    with Session(engine) as session:
        return list(session.scalars(select(ImportJob).order_by(ImportJob.id)))


def _counts(body: dict[str, Any]) -> tuple[int, int, int, int]:
    return (body["rowsTotal"], body["rowsNew"], body["rowsDuplicate"], body["rowsInvalid"])


# --- the happy path -----------------------------------------------------------------


def test_the_sample_imports_and_a_second_run_finds_only_duplicates(
    admin: Uploader, db: Engine
) -> None:
    data = (SAMPLE / "feedback.csv").read_bytes()
    first = admin.upload(data)
    assert first.status_code == 201, first.text
    assert _counts(first.json()) == (4000, 4000, 0, 0)
    assert first.json()["status"] == "done"
    assert first.json()["dryRun"] is False

    second = admin.upload(data)
    assert _counts(second.json()) == (4000, 0, 4000, 0)
    assert _count(db) == 4000
    assert [j.status for j in _jobs(db)] == ["done", "done"]


def test_broken_csv_reports_new_duplicate_and_invalid_rows(admin: Uploader, db: Engine) -> None:
    response = admin.upload((SAMPLE / "broken.csv").read_bytes())
    body = response.json()
    assert _counts(body) == (17, 4, 1, 12)
    assert {e["externalId"] for e in body["errors"]} >= {"BROKEN-bad-date", "BROKEN-bad-utf8"}

    job = admin.client.get(f"/api/imports/{body['jobId']}").json()
    assert job["status"] == "done"
    assert job["filename"] == "f.csv"
    assert job["source"] == "api"
    assert len(job["errors"]) == 12
    assert job["errors"][0] == {
        "line": 4,
        "externalId": "BROKEN-empty-text",
        "code": "empty_text",
        "message": "text is empty.",
    }


def test_imported_items_are_new_and_linked_to_their_job(admin: Uploader, db: Engine) -> None:
    body = admin.upload(HEADER + "A-1,survey,Phone,2026-03-02T10:15:00Z,5,Great\n").json()
    with Session(db) as session:
        item = session.scalars(select(Feedback)).one()
    assert item.status == "new"
    assert item.import_job_id == body["jobId"]
    assert item.rating == 5
    # An item with an external_id is told apart by it, not by a hash.
    assert item.content_hash is None


def test_rows_without_an_external_id_are_deduplicated_by_their_content(
    admin: Uploader, db: Engine
) -> None:
    data = (
        HEADER
        + ",chat,,2026-03-02T10:15:00Z,,Same words\n,chat,,2026-03-02T10:16:00Z,,Same words\n"
    )
    assert _counts(admin.upload(data).json()) == (2, 2, 0, 0)
    assert _counts(admin.upload(data).json()) == (2, 0, 2, 0)


def test_a_repeated_row_in_one_file_is_a_duplicate(admin: Uploader, db: Engine) -> None:
    row = ",chat,,2026-03-02T10:15:00Z,,Twice\n"
    assert _counts(admin.upload(HEADER + row + row).json()) == (2, 1, 1, 0)


def test_external_ids_differing_only_in_case_or_accent_are_duplicates(
    admin: Uploader, db: Engine
) -> None:
    # The column's collation (ai_ci) sees "Café-1", "CAFE-1" and "cafe-1" as one
    # value. The case is caught before the insert; the accent only by the unique
    # index, through the row-by-row retry.
    rows = "Café-1,chat,,2026-03-02T10:15:00Z,,a\ncafe-1,chat,,2026-03-02T10:15:00Z,,b\n"
    rows += "CAFE-1,chat,,2026-03-02T10:15:00Z,,c\nOther,chat,,2026-03-02T10:15:00Z,,d\n"
    assert _counts(admin.upload(HEADER + rows).json()) == (4, 2, 2, 0)
    assert _count(db) == 2


# --- the dry run --------------------------------------------------------------------


def test_a_dry_run_writes_nothing(admin: Uploader, db: Engine) -> None:
    response = admin.upload((SAMPLE / "broken.csv").read_bytes(), dry_run=True)
    assert response.status_code == 200
    body = response.json()
    assert body["dryRun"] is True
    assert body["jobId"] is None
    assert body["status"] is None
    assert _counts(body) == (17, 4, 1, 12)
    assert _count(db) == 0
    assert _jobs(db) == []


def test_the_real_import_checks_again_after_a_dry_run(admin: Uploader, db: Engine) -> None:
    data = HEADER + "A-1,chat,,2026-03-02T10:15:00Z,,One\nA-2,chat,,2026-03-02T10:15:00Z,,Two\n"
    preview = admin.upload(data, dry_run=True).json()
    assert _counts(preview) == (2, 2, 0, 0)

    # Between the two requests, someone else's import brings A-2.
    admin.upload(HEADER + "A-2,email,,2026-03-01T09:00:00Z,,Elsewhere\n")

    # The real import does not believe the preview: A-2 is now a duplicate.
    real = admin.upload(data).json()
    assert _counts(real) == (2, 1, 1, 0)
    assert _count(db) == 2


def test_the_real_import_reads_the_file_it_gets_not_the_previewed_one(
    admin: Uploader, db: Engine
) -> None:
    previewed = HEADER + "A-1,chat,,2026-03-02T10:15:00Z,,One\n"
    changed = HEADER + "A-1,chat,,2026-03-02T10:15:00Z,,One\nA-2,fax,,2026-03-02T10:15:00Z,,x\n"
    assert _counts(admin.upload(previewed, dry_run=True).json()) == (1, 1, 0, 0)
    real = admin.upload(changed).json()
    assert _counts(real) == (2, 1, 0, 1)
    assert real["errors"][0]["code"] == "bad_channel"


# --- refusals -----------------------------------------------------------------------


def test_a_refused_file_writes_no_job(admin: Uploader, db: Engine) -> None:
    response = admin.upload("channel,received_at,text,ratting\n")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_header"
    assert _jobs(db) == []


def test_an_analyst_cannot_import(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna", role=Role.ANALYST)
    analyst = Uploader(new_client(), "anna")
    response = analyst.upload(HEADER)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_an_import_without_the_csrf_token_is_refused(admin: Uploader, db: Engine) -> None:
    response = admin.upload(HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n", csrf=False)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"
    assert _count(db) == 0


@pytest.mark.parametrize("content_type", ["application/json", "multipart/form-data", "text/plain"])
def test_only_text_csv_is_accepted(admin: Uploader, db: Engine, content_type: str) -> None:
    response = admin.upload(HEADER, content_type=content_type)
    assert response.status_code == 415


def test_charset_parameter_is_allowed(admin: Uploader, db: Engine) -> None:
    response = admin.upload(
        HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n", content_type="text/csv; charset=utf-8"
    )
    assert response.status_code == 201


@pytest.fixture
def small_limit(
    auth_app: FastAPI, make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> None:
    auth_app.state.settings = make_settings(**mysql_env, IMPORT_MAX_BYTES="2048")


def test_a_file_over_the_size_limit_is_refused(
    admin: Uploader, db: Engine, small_limit: None
) -> None:
    response = admin.upload(HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n" * 100)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "file_too_large"


def test_a_chunked_upload_over_the_limit_is_refused_while_reading(
    admin: Uploader, db: Engine, small_limit: None
) -> None:
    # No Content-Length: the size is only known by counting.
    def chunks() -> Iterator[bytes]:
        yield HEADER.encode()
        for _ in range(100):
            yield b"A,chat,,2026-03-02T10:15:00Z,,Hi\n"

    response = admin.client.post(
        "/api/imports",
        content=chunks(),
        headers={"Content-Type": "text/csv", "X-CSRF-Token": admin.csrf},
    )
    assert response.status_code == 413


# --- one import at a time, on one connection ----------------------------------------


def test_a_second_import_while_one_runs_gets_409(admin: Uploader, db: Engine) -> None:
    with db.connect() as other:
        other.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": service.LOCK_NAME})
        response = admin.upload(HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n")
        other.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": service.LOCK_NAME})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "import_in_progress"
    assert _jobs(db) == []


def test_the_lock_is_held_by_the_connection_that_writes(
    admin: Uploader, db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[object] = []
    original = service._insert

    def checking_insert(session: Session, rows: Sequence[ParsedRow], job_id: int) -> int:
        # Asked on the connection that writes the rows: is the lock ours?
        seen.append(
            session.execute(
                text("SELECT IS_USED_LOCK(:name) = CONNECTION_ID()"), {"name": service.LOCK_NAME}
            ).scalar()
        )
        return original(session, rows, job_id)

    monkeypatch.setattr(service, "_insert", checking_insert)
    admin.upload(HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n")
    assert seen == [1]
    with db.connect() as conn:
        # Released afterwards.
        assert (
            conn.execute(text("SELECT IS_USED_LOCK(:name)"), {"name": service.LOCK_NAME}).scalar()
            is None
        )


def test_a_failing_import_leaves_no_rows_and_a_failed_job(
    admin: Uploader, db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = service._insert

    def insert_then_fail(session: Session, rows: Sequence[ParsedRow], job_id: int) -> int:
        original(session, rows, job_id)
        raise RuntimeError("the database went away half way")

    monkeypatch.setattr(service, "_insert", insert_then_fail)
    response = admin.upload((SAMPLE / "broken.csv").read_bytes())
    assert response.status_code == 500
    assert _count(db) == 0
    jobs = _jobs(db)
    assert [j.status for j in jobs] == ["failed"]
    assert jobs[0].finished_at is not None
    # The lock was released even so: the next import runs.
    monkeypatch.setattr(service, "_insert", original)
    assert admin.upload(HEADER + "A,chat,,2026-03-02T10:15:00Z,,Hi\n").status_code == 201


# --- the job list -------------------------------------------------------------------


def test_jobs_are_listed_newest_first_with_paging(admin: Uploader, db: Engine) -> None:
    for i in range(3):
        admin.upload(HEADER + f"A-{i},chat,,2026-03-02T10:15:00Z,,Hi\n")
    page = admin.client.get("/api/imports", params={"pageSize": 2}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 2
    assert page["items"][0]["id"] > page["items"][1]["id"]
    assert "errors" not in page["items"][0]
    assert admin.client.get("/api/imports/999999").status_code == 404


# --- the CLI ------------------------------------------------------------------------


def test_the_cli_imports_a_file_and_prints_the_report(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    make_settings(**mysql_env)  # puts the variables into the environment
    cli.main(["import-csv", str(SAMPLE / "broken.csv")])
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert _counts(report) == (17, 4, 1, 12)
    job = _jobs(db)[0]
    assert job.source == "cli"
    assert job.created_by is None
    assert job.filename == "broken.csv"


def test_the_cli_dry_run_writes_nothing(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    make_settings(**mysql_env)
    cli.main(["import-csv", "--dry-run", str(SAMPLE / "broken.csv")])
    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert report["dryRun"] is True
    assert _jobs(db) == []


def test_the_cli_exits_1_on_a_refused_file(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    tmp_path: Path,
) -> None:
    make_settings(**mysql_env)
    bad = tmp_path / "bad.csv"
    bad.write_text("no,header,here\n")
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["import-csv", str(bad)])
    assert excinfo.value.code == 1
    with pytest.raises(SystemExit):
        cli.main(["import-csv", str(tmp_path / "missing.csv")])
