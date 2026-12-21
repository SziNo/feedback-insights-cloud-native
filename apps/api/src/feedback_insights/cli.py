"""The single entry point of the image: `feedback-insights <command>`.

One image runs as several processes on the platform (api, worker, migrate,
cleanup, digest, import-csv and eval); the command decides which.
argparse is enough for a few subcommands and adds no dependency.
"""

import argparse
import json
import logging
import signal
import sys
import threading
from datetime import date
from pathlib import Path

import uvicorn
from pydantic import ValidationError

from feedback_insights import admin_cli, migrate
from feedback_insights.ai import eval as ai_eval
from feedback_insights.ai.estimate import cost_usd
from feedback_insights.ai.estimate import estimate as estimate_cost
from feedback_insights.ai.provider import log_masking, make_provider
from feedback_insights.ai.schema import Usage
from feedback_insights.app import create_app
from feedback_insights.db import create_db_engine, utc_now
from feedback_insights.digest import compute as digest
from feedback_insights.generator import generate as gen
from feedback_insights.generator import trends
from feedback_insights.generator.write import write_all
from feedback_insights.imports.parse import FileError
from feedback_insights.imports.service import ImportBusyError, error_dicts, run_import
from feedback_insights.logs import configure_logging
from feedback_insights.queue.base import QueueError
from feedback_insights.queue.sqs import SqsQueue, make_sqs_client, max_receive_count, queue_name
from feedback_insights.settings import AiSettings, Settings, WorkerSettings
from feedback_insights.vocabulary import ImportSource
from feedback_insights.worker.health import HealthServer
from feedback_insights.worker.loop import Worker

# The platform gives a pod 30 seconds after SIGTERM before it is killed; the
# brief's budget is 25. uvicorn stops taking connections at once and waits at
# most this long for running requests.
GRACEFUL_SHUTDOWN_SECONDS = 20


def load_settings[S: AiSettings](cls: type[S]) -> S:
    try:
        return cls()  # values come from the environment
    except ValidationError as exc:
        # One readable JSON line naming the bad variables, then exit 1. Only
        # field names and messages are printed, never the values: one of them
        # may be the database password.
        # A rule across several variables (a model validator) has no location;
        # its message names the variables itself.
        problems = [
            {
                "variable": "_".join(str(p) for p in err["loc"]).upper() or None,
                "problem": err["msg"],
            }
            for err in exc.errors()
        ]
        print(
            json.dumps({"level": "error", "message": "invalid configuration", "errors": problems}),
            file=sys.stderr,
        )
        raise SystemExit(1) from None


def run_api() -> None:
    settings = load_settings(Settings)
    configure_logging(settings.log_level)
    logging.getLogger("startup").info("starting api", extra={"port": settings.port})
    uvicorn.run(
        create_app(settings),
        host="0.0.0.0",  # noqa: S104  # inside a container: the pod network must reach it
        port=settings.port,
        # We read X-Forwarded-For ourselves, only from trusted proxies.
        proxy_headers=False,
        # Our own request log replaces uvicorn's plain-text access log.
        access_log=False,
        server_header=False,
        log_config=None,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )


def check_redrive(settings: WorkerSettings) -> None:
    """Refuse to start when SQS_MAX_RECEIVES is not the queue's maxReceiveCount:
    the stale threshold (see WorkerSettings) is only safe if both agree."""
    log = logging.getLogger("startup")
    client = make_sqs_client(settings.aws_region)
    try:
        actual = max_receive_count(client, settings.sqs_queue_url)
    except QueueError as exc:
        log.error("cannot read the queue's redrive policy", extra={"error": str(exc)})
        raise SystemExit(1) from None
    if actual != settings.sqs_max_receives:
        log.error(
            "SQS_MAX_RECEIVES does not match the queue",
            extra={
                "queue": queue_name(settings.sqs_queue_url),
                "maxReceiveCount": actual,
                "sqsMaxReceives": settings.sqs_max_receives,
            },
        )
        raise SystemExit(1)


def run_worker() -> None:
    settings = load_settings(WorkerSettings)
    configure_logging(settings.log_level)
    log = logging.getLogger("startup")
    log_masking(settings)
    check_redrive(settings)

    client = make_sqs_client(settings.aws_region)
    engine = create_db_engine(settings)
    worker = Worker(
        engine,
        SqsQueue(client, settings.sqs_queue_url),
        SqsQueue(client, settings.sqs_dlq_url),
        make_provider(settings),
        clock=utc_now,
        visibility_seconds=settings.sqs_visibility_seconds,
        stale_minutes=settings.queue_stale_minutes,
        dispatch_interval_seconds=settings.dispatch_interval_seconds,
        # SQS hands out at most 10 messages per receive.
        batch_size=min(settings.ai_batch_size, 10),
        mask=settings.mask_pii,
    )
    # A round can take as long as one batch may (the visibility timeout); only a
    # loop silent for longer than that, plus a margin, counts as stuck.
    health = HealthServer(
        settings.port,
        engine,
        beat_age=lambda: worker.monotonic() - worker.last_beat,
        max_beat_age=settings.sqs_visibility_seconds + 60,
        provider_ready=worker.provider_ready,
    )
    stop = threading.Event()

    def _on_signal(signum: int, _frame: object) -> None:
        log.info("stopping", extra={"signal": signal.Signals(signum).name})
        stop.set()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    health.start()
    log.info(
        "starting worker",
        extra={
            "port": settings.port,
            "queue": queue_name(settings.sqs_queue_url),
            "provider": settings.ai_provider,
        },
    )
    try:
        worker.run(stop)
    finally:
        health.stop()
        engine.dispose()


def run_migrate() -> None:
    settings = load_settings(Settings)
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)
    try:
        migrate.upgrade(engine)
    except Exception:
        # One JSON line with the stack trace, and a non-zero exit code: the
        # Kubernetes Job then fails and the deploy does not go on.
        logging.getLogger("migrate").exception("migration failed")
        raise SystemExit(1) from None
    finally:
        engine.dispose()


def run_create_admin(username: str, password_stdin: bool) -> None:
    settings = load_settings(Settings)
    configure_logging(settings.log_level)
    log = logging.getLogger("admin")
    engine = create_db_engine(settings)
    try:
        password = admin_cli.read_password(password_stdin)
        user_id = admin_cli.create_admin(engine, username, password)
    except admin_cli.AdminError as exc:
        # The reason only; the password is never logged.
        log.error("admin not created", extra={"reason": str(exc)})
        raise SystemExit(1) from None
    finally:
        engine.dispose()
    log.info("admin created", extra={"userId": user_id})


def run_cleanup() -> None:
    settings = load_settings(Settings)
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)
    try:
        deleted = admin_cli.cleanup(engine, settings)
    except Exception:
        logging.getLogger("cleanup").exception("cleanup failed")
        raise SystemExit(1) from None
    finally:
        engine.dispose()
    logging.getLogger("cleanup").info("cleanup done", extra={"deleted": deleted})


# The most weeks one digest run writes: two years, enough to backfill the sample.
MAX_DIGEST_WEEKS = 104


def run_digest(week: date | None, weeks: int) -> None:
    """Write the digest of one week (default: the last full week), or of
    `weeks` weeks ending with it. A CronJob runs it every Monday; running it
    again rewrites the same weeks with the latest data."""
    settings = load_settings(Settings)
    configure_logging(settings.log_level)
    log = logging.getLogger("digest")
    now = utc_now()
    last = digest.week_start(week) if week is not None else digest.last_full_week(now.date())
    engine = create_db_engine(settings)
    written = []
    try:
        for back in range(weeks - 1, -1, -1):
            result = digest.write(engine, last - back * digest.WEEK, now)
            log.info(
                "digest written",
                extra={
                    "weekStart": result.week_start.isoformat(),
                    "items": result.items,
                    "tagged": result.tagged,
                },
            )
            written.append(
                {
                    "weekStart": result.week_start.isoformat(),
                    "items": result.items,
                    "tagged": result.tagged,
                }
            )
    except Exception:
        log.exception("digest failed")
        raise SystemExit(1) from None
    finally:
        engine.dispose()
    print(json.dumps({"weeks": written}))


def run_import_csv(path: Path, dry_run: bool) -> None:
    """The API's import, from a file: for loading the sample data or a first
    export without logging in. The same checks, the same report, a job with
    source "cli"."""
    settings = load_settings(Settings)
    configure_logging(settings.log_level)
    log = logging.getLogger("import")
    try:
        if path.stat().st_size > settings.import_max_bytes:
            log.error("import refused", extra={"code": "file_too_large"})
            raise SystemExit(1)
        data = path.read_bytes()
    except OSError as exc:
        log.error("import refused", extra={"code": "unreadable_file", "reason": exc.strerror})
        raise SystemExit(1) from None
    engine = create_db_engine(settings)
    try:
        report = run_import(
            engine,
            data,
            now=utc_now(),
            max_rows=settings.import_max_rows,
            source=ImportSource.CLI,
            filename=path.name,
            dry_run=dry_run,
        )
    except FileError as exc:
        log.error("import refused", extra={"code": exc.code, "reason": exc.message})
        raise SystemExit(1) from None
    except ImportBusyError:
        log.error("import refused", extra={"code": "import_in_progress"})
        raise SystemExit(1) from None
    except Exception:
        log.exception("import failed")
        raise SystemExit(1) from None
    finally:
        engine.dispose()
    # The report on stdout, as JSON, so a script can read the counts; the log
    # lines stay one JSON object per line as well.
    print(
        json.dumps(
            {
                "dryRun": report.dry_run,
                "jobId": report.job_id,
                "status": report.status,
                "rowsTotal": report.rows_total,
                "rowsNew": report.rows_new,
                "rowsDuplicate": report.rows_duplicate,
                "rowsInvalid": report.rows_invalid,
                "errors": error_dicts(report.errors),
            }
        )
    )


# The most items one paid eval run may tag. A full run of the 4,000-item
# sample is never needed to compare prompts, and a typo must not cost much.
MAX_PAID_EVAL_ITEMS = 1000


def run_eval(
    data_dir: Path, sample: int | None, seed: int, which: str | None, confirmed: bool
) -> None:
    """Tag the sample files with the configured provider and compare the tags
    with the ground truth. Needs no database.

    With a paid provider it is guarded: --sample is required and capped, and
    without --yes it only prints the estimated cost and calls nothing."""
    settings = load_settings(AiSettings)
    configure_logging(settings.log_level)
    log = logging.getLogger("eval")
    log_masking(settings)
    paid = settings.ai_provider != "fake"
    if paid and (sample is None or sample > MAX_PAID_EVAL_ITEMS):
        log.error(
            "eval refused",
            extra={
                "reason": f"a paid provider needs --sample N with N <= {MAX_PAID_EVAL_ITEMS}",
                "provider": settings.ai_provider,
            },
        )
        raise SystemExit(2)
    try:
        items, truth = ai_eval.load_sample(data_dir)
    except ai_eval.EvalDataError as exc:
        log.error("eval refused", extra={"reason": str(exc)})
        raise SystemExit(1) from None
    if which is not None:
        items = ai_eval.split(items, which)
    chosen = ai_eval.choose(items, sample, seed)
    run = {"split": which, "sample": sample, "seed": seed}

    if settings.ai_provider == "bedrock":
        estimate = estimate_cost(chosen, settings).as_json()
        if not confirmed:
            # Only the estimate, and nothing is called: the paid run needs a
            # second, deliberate command.
            log.info("estimate only; run again with --yes to call the provider")
            print(json.dumps({**run, "estimate": estimate, "confirmed": False}))
            return
        log.info("calling the provider", extra={"estimate": estimate})

    report = ai_eval.run_eval(
        make_provider(settings),
        chosen,
        truth,
        batch_size=settings.ai_batch_size,
        mask=settings.mask_pii,
    )
    if settings.ai_provider == "bedrock":
        report["costUsd"] = cost_usd(
            Usage(
                input_tokens=report["usage"]["inputTokens"],
                output_tokens=report["usage"]["outputTokens"],
            ),
            settings,
        )
    # The report on stdout as one JSON object, like import-csv's.
    print(json.dumps({**run, **report}))


def run_generate(seed: int, end_date: date, count: int, out_dir: Path) -> None:
    # No settings and no database: the generator only writes files.
    configure_logging("INFO")
    rows = write_all(out_dir, seed=seed, end_date=end_date, count=count)
    logging.getLogger("generate").info(
        "sample data written", extra={"outDir": str(out_dir), "rows": rows, "seed": seed}
    )


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="feedback-insights")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("api", help="run the HTTP API on port 8080")
    commands.add_parser("worker", help="tag new items through the queue (health on port 8080)")
    commands.add_parser("migrate", help="bring the database schema to the newest version")
    create_admin = commands.add_parser("create-admin", help="create an admin user")
    create_admin.add_argument("--username", required=True)
    create_admin.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the password from the first line of stdin instead of a prompt",
    )
    commands.add_parser("cleanup", help="delete expired sessions and old login failures")
    import_csv = commands.add_parser("import-csv", help="import a feedback CSV file")
    import_csv.add_argument("file", type=Path)
    import_csv.add_argument(
        "--dry-run", action="store_true", help="check and count only, write nothing"
    )
    evaluate = commands.add_parser(
        "eval", help="tag the sample files and compare the tags with the ground truth"
    )
    evaluate.add_argument("--data-dir", type=Path, default=Path("sample-data"))
    evaluate.add_argument(
        "--sample", type=_positive_int, default=None, help="tag only this many random items"
    )
    evaluate.add_argument("--seed", type=int, default=1, help="the seed of the sample")
    evaluate.add_argument(
        "--split",
        choices=ai_eval.SPLITS,
        default=None,
        help="draw the sample from one fixed half: dev for tuning, test for the final numbers",
    )
    evaluate.add_argument(
        "--yes",
        action="store_true",
        help="with a paid provider: really call it (without it only the estimate is printed)",
    )
    weekly = commands.add_parser("digest", help="write the weekly digest")
    weekly.add_argument(
        "--week",
        type=date.fromisoformat,
        default=None,
        help="any day of the (last) week to write (default: the last full week)",
    )
    weekly.add_argument(
        "--weeks",
        type=_positive_int,
        default=1,
        help=f"also the weeks before it, this many in all (at most {MAX_DIGEST_WEEKS})",
    )
    generate = commands.add_parser("generate", help="write the sample CSV files")
    generate.add_argument("--seed", type=int, default=gen.DEFAULT_SEED)
    generate.add_argument(
        "--end-date",
        type=date.fromisoformat,
        default=trends.DEFAULT_END_DATE,
        help="the last day of the 18-month window (default: %(default)s)",
    )
    generate.add_argument("--count", type=int, default=gen.DEFAULT_COUNT)
    generate.add_argument("--out-dir", type=Path, default=Path("sample-data"))
    args = parser.parse_args(argv)

    if args.command == "api":
        run_api()
    elif args.command == "worker":
        run_worker()
    elif args.command == "migrate":
        run_migrate()
    elif args.command == "create-admin":
        run_create_admin(args.username, args.password_stdin)
    elif args.command == "cleanup":
        run_cleanup()
    elif args.command == "import-csv":
        run_import_csv(args.file, args.dry_run)
    elif args.command == "eval":
        run_eval(args.data_dir, args.sample, args.seed, args.split, args.yes)
    elif args.command == "digest":
        if args.weeks > MAX_DIGEST_WEEKS:
            parser.error(f"--weeks: at most {MAX_DIGEST_WEEKS}")
        run_digest(args.week, args.weeks)
    elif args.command == "generate":
        run_generate(args.seed, args.end_date, args.count, args.out_dir)


if __name__ == "__main__":
    main()
