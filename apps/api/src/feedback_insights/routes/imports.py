"""CSV import, admins only.

The body is the CSV itself (`Content-Type: text/csv`), not a multipart form: no
extra parser dependency, and the size limit is a simple count of the bytes read.
The frontend sends the file with `fetch` either way.

Preview: `?dryRun=true` checks the file and counts what would happen, writing
nothing. The frontend then sends the same file again without it; that request
checks everything again and its report is the one that counts.
"""

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select

from feedback_insights.api_models import ApiModel, UtcDatetime
from feedback_insights.auth.deps import Admin, Db, Now
from feedback_insights.errors import ApiError
from feedback_insights.imports.parse import FileError
from feedback_insights.imports.service import (
    ImportBusyError,
    ImportReport,
    error_dicts,
    run_import,
)
from feedback_insights.models import ImportJob
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import ImportSource, ImportStatus

router = APIRouter(prefix="/imports", tags=["imports"])

CSV_MEDIA_TYPE = "text/csv"


class RowErrorOut(ApiModel):
    line: int
    external_id: str | None
    code: str
    message: str


class ImportReportOut(ApiModel):
    dry_run: bool
    # Null for a dry run: nothing was written, so there is no job.
    job_id: int | None
    status: ImportStatus | None
    rows_total: int
    rows_new: int
    rows_duplicate: int
    rows_invalid: int
    # The first 100 row errors; rows_invalid has the full count.
    errors: list[RowErrorOut]


class ImportJobOut(ApiModel):
    id: int
    source: ImportSource
    filename: str | None
    created_by: int | None
    status: ImportStatus
    rows_total: int
    rows_new: int
    rows_duplicate: int
    rows_invalid: int
    created_at: UtcDatetime
    finished_at: UtcDatetime | None


class ImportJobDetailOut(ImportJobOut):
    errors: list[RowErrorOut]


class ImportJobPage(ApiModel):
    items: list[ImportJobOut]
    total: int
    page: int
    page_size: int


def _report_out(report: ImportReport) -> ImportReportOut:
    return ImportReportOut.model_validate(
        {
            "dry_run": report.dry_run,
            "job_id": report.job_id,
            "status": report.status,
            "rows_total": report.rows_total,
            "rows_new": report.rows_new,
            "rows_duplicate": report.rows_duplicate,
            "rows_invalid": report.rows_invalid,
            "errors": error_dicts(report.errors),
        }
    )


async def _read_body(request: Request, limit: int) -> bytes:
    too_large = ApiError(
        413, "file_too_large", f"The file is larger than {limit // (1024 * 1024)} MiB."
    )
    declared = request.headers.get("content-length", "")
    # Refused before reading, when the client says the size up front.
    if declared.isdecimal() and int(declared) > limit:
        raise too_large
    body = bytearray()
    # Counted while reading, because a chunked upload declares no size: the
    # memory used is never more than the limit plus one chunk.
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise too_large
    return bytes(body)


@router.post("", status_code=201)
async def create_import(
    request: Request,
    response: Response,
    admin: Admin,
    now: Now,
    dry_run: Annotated[bool, Query(alias="dryRun")] = False,
    filename: Annotated[str | None, Query(max_length=255)] = None,
) -> ImportReportOut:
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != CSV_MEDIA_TYPE:
        raise ApiError(415, "unsupported_media_type", "Send the file as text/csv.")
    settings: Settings = request.app.state.settings
    data = await _read_body(request, settings.import_max_bytes)
    try:
        # Parsing and the database calls block: they run in the thread pool,
        # so the event loop keeps serving other requests meanwhile.
        report = await run_in_threadpool(
            run_import,
            request.app.state.engine,
            data,
            now=now,
            max_rows=settings.import_max_rows,
            source=ImportSource.API,
            user_id=admin.id,
            filename=filename,
            dry_run=dry_run,
        )
    except FileError as exc:
        raise ApiError(422, exc.code, exc.message) from None
    except ImportBusyError:
        raise ApiError(
            409, "import_in_progress", "Another import is running. Try again when it is done."
        ) from None
    if dry_run:
        response.status_code = 200
    return _report_out(report)


@router.get("")
def list_imports(
    admin: Admin,
    db: Db,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> ImportJobPage:
    total = db.scalar(select(func.count()).select_from(ImportJob)) or 0
    jobs = db.scalars(
        select(ImportJob)
        .order_by(ImportJob.created_at.desc(), ImportJob.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return ImportJobPage(
        items=[ImportJobOut.model_validate(j) for j in jobs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{job_id}")
def get_import(job_id: int, admin: Admin, db: Db) -> ImportJobDetailOut:
    job = db.get(ImportJob, job_id)
    if job is None:
        raise ApiError(404, "not_found", "No such import.")
    return ImportJobDetailOut.model_validate(job)
