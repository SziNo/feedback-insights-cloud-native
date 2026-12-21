"""Running an import: parse, find the duplicates, write the new items.

The API and the CLI call `run_import`; both get the same report. A dry run does
everything but write. The real import never trusts an earlier dry run: it parses
and checks the uploaded bytes again, because the file or the database (a duplicate
arriving in between) may have changed since.
"""

import logging
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, Engine, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from feedback_insights.imports.parse import ParsedRow, RowError, parse_csv
from feedback_insights.metrics import IMPORT_ROWS
from feedback_insights.models import Feedback, ImportJob
from feedback_insights.vocabulary import ImportSource, ImportStatus

audit = logging.getLogger("audit")

# One import at a time, across every api copy and the CLI: the duplicate check
# reads first and writes later, which is only safe while nobody else writes.
LOCK_NAME = "feedback_insights_import"
# Rows per INSERT statement and per IN (...) lookup.
BATCH_SIZE = 1000
# The row errors kept in the job and in the report: enough to fix a file.
MAX_ERRORS_KEPT = 100
# MySQL's error number for a duplicate key in a unique index.
ER_DUP_ENTRY = 1062


class ImportBusyError(Exception):
    """Another import holds the lock."""


@dataclass
class ImportReport:
    dry_run: bool
    rows_total: int
    rows_new: int
    rows_duplicate: int
    rows_invalid: int
    errors: list[RowError] = field(default_factory=list)
    job_id: int | None = None
    status: ImportStatus | None = None


def error_dicts(errors: Iterable[RowError]) -> list[dict[str, object]]:
    """Row errors as stored in the job: the same camelCase keys the API returns."""
    return [
        {"line": e.line, "externalId": e.external_id, "code": e.code, "message": e.message}
        for e in errors
    ]


def _chunks[T](items: Sequence[T], size: int = BATCH_SIZE) -> Iterator[Sequence[T]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _existing_keys(db: Session, rows: Sequence[ParsedRow]) -> set[tuple[str, str]]:
    """The keys of `rows` already in the database. The database compares, so its
    collation decides what counts as the same external_id."""
    found: set[tuple[str, str]] = set()
    ids = [r.external_id for r in rows if r.external_id is not None]
    for chunk in _chunks(ids):
        for value in db.scalars(
            select(Feedback.external_id).where(Feedback.external_id.in_(chunk))
        ):
            if value is not None:
                found.add(("external_id", value.casefold()))
    hashes = [r.content_hash() for r in rows if r.external_id is None]
    for chunk in _chunks(hashes):
        for value in db.scalars(
            select(Feedback.content_hash).where(Feedback.content_hash.in_(chunk))
        ):
            if value is not None:
                found.add(("content_hash", value))
    return found


def _split_new(db: Session, rows: Sequence[ParsedRow]) -> tuple[list[ParsedRow], int]:
    """The rows to insert, and how many were duplicates (in the file or in the database)."""
    existing = _existing_keys(db, rows)
    seen: set[tuple[str, str]] = set()
    new: list[ParsedRow] = []
    for row in rows:
        key = row.dedup_key()
        if key in existing or key in seen:
            continue
        seen.add(key)
        new.append(row)
    return new, len(rows) - len(new)


def _values(row: ParsedRow, job_id: int) -> dict[str, Any]:
    return {
        "external_id": row.external_id,
        "channel": row.channel,
        "product": row.product,
        "received_at": row.received_at,
        "rating": row.rating,
        "text": row.text,
        "import_job_id": job_id,
        "content_hash": row.content_hash() if row.external_id is None else None,
    }


def _is_duplicate(exc: IntegrityError) -> bool:
    return bool(exc.orig is not None and exc.orig.args and exc.orig.args[0] == ER_DUP_ENTRY)


def _insert(db: Session, rows: Sequence[ParsedRow], job_id: int) -> int:
    """Insert the rows; returns how many went in.

    The unique indexes have the last word: two external ids that differ only in an
    accent ("café", "cafe") are the same to the collation, and our check before
    did not see that. Such a batch is retried row by row, and the row the index
    refuses counts as a duplicate. Any other integrity error is a bug and fails
    the import.
    """
    inserted = 0
    for chunk in _chunks(rows):
        try:
            with db.begin_nested():
                db.execute(insert(Feedback), [_values(r, job_id) for r in chunk])
            inserted += len(chunk)
        except IntegrityError as exc:
            if not _is_duplicate(exc):
                raise
            for row in chunk:
                try:
                    with db.begin_nested():
                        db.execute(insert(Feedback), [_values(row, job_id)])
                    inserted += 1
                except IntegrityError as row_exc:
                    if not _is_duplicate(row_exc):
                        raise
    return inserted


def _dry_run(engine: Engine, rows: list[ParsedRow]) -> tuple[int, int]:
    with Session(engine) as db:
        new, duplicates = _split_new(db, rows)
    return len(new), duplicates


def _locked_import(
    conn: Connection,
    rows: list[ParsedRow],
    report: ImportReport,
    *,
    now: datetime,
    source: ImportSource,
    user_id: int | None,
    filename: str | None,
) -> None:
    # The Session runs on the connection that holds the lock: GET_LOCK belongs to
    # one MySQL connection, so every transaction of the import must go through it.
    with Session(bind=conn, expire_on_commit=False) as db:
        job = ImportJob(
            created_by=user_id,
            source=source,
            filename=filename,
            status=ImportStatus.RUNNING,
            rows_total=report.rows_total,
            rows_invalid=report.rows_invalid,
            errors=error_dicts(report.errors),
            created_at=now,
        )
        db.add(job)
        # Committed on its own, so a job that dies half way is still visible
        # (as "running", then "failed" below).
        db.commit()
        report.job_id = job.id
        try:
            new, duplicates = _split_new(db, rows)
            inserted = _insert(db, new, job.id)
            report.rows_new = inserted
            report.rows_duplicate = duplicates + (len(new) - inserted)
            job.rows_new = report.rows_new
            job.rows_duplicate = report.rows_duplicate
            job.status = ImportStatus.DONE
            job.finished_at = now
            # The items and the job's counts commit together: a "done" job always
            # matches the items it brought.
            db.commit()
        except Exception:
            db.rollback()
            job.status = ImportStatus.FAILED
            job.finished_at = now
            db.commit()
            report.status = ImportStatus.FAILED
            raise
        report.status = ImportStatus.DONE


def run_import(
    engine: Engine,
    data: bytes,
    *,
    now: datetime,
    max_rows: int,
    source: ImportSource,
    user_id: int | None = None,
    filename: str | None = None,
    dry_run: bool = False,
) -> ImportReport:
    """Parse, check and (unless dry_run) write one CSV file.

    Raises FileError for a refused file and ImportBusyError when another import
    runs. A file error writes nothing, not even a job: the caller shows the reason.
    """
    parsed = parse_csv(data, now, max_rows)
    report = ImportReport(
        dry_run=dry_run,
        rows_total=parsed.rows_total,
        rows_new=0,
        rows_duplicate=0,
        rows_invalid=len(parsed.errors),
        errors=parsed.errors[:MAX_ERRORS_KEPT],
    )
    if dry_run:
        report.rows_new, report.rows_duplicate = _dry_run(engine, parsed.rows)
        return report

    # GET_LOCK is held by a MySQL connection, not by a transaction or a process.
    # So the lock is taken on this one connection, every transaction of the
    # import runs on it, and it is released on it at the end. Were the pool to
    # hand out another connection in between, that one would run without the
    # lock (and a RELEASE_LOCK there would release nothing).
    with engine.connect() as conn:
        got_lock = conn.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": LOCK_NAME}).scalar()
        # The lock outlives transactions; ending this one lets the Session below
        # begin and commit its own transactions on the connection.
        conn.commit()
        if got_lock != 1:
            raise ImportBusyError
        try:
            _locked_import(
                conn,
                parsed.rows,
                report,
                now=now,
                source=source,
                user_id=user_id,
                filename=filename,
            )
        finally:
            conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK_NAME})
            conn.commit()

    IMPORT_ROWS.labels(result="new").inc(report.rows_new)
    IMPORT_ROWS.labels(result="duplicate").inc(report.rows_duplicate)
    IMPORT_ROWS.labels(result="invalid").inc(report.rows_invalid)
    audit.info(
        "import done",
        extra={
            "actorId": user_id,
            "source": source,
            "jobId": report.job_id,
            "rowsNew": report.rows_new,
            "rowsDuplicate": report.rows_duplicate,
            "rowsInvalid": report.rows_invalid,
        },
    )
    return report
