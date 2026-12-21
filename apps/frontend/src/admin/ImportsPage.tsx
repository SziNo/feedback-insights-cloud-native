import { useId, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import type { ImportJob, ImportReport, RowError } from "../api/types";
import { Alert } from "../ui/Alert";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { controlClass } from "../ui/Field";
import { formatCount, formatDateTime } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import {
  IMPORTS_PAGE_SIZE,
  MAX_IMPORT_BYTES,
  useImportErrors,
  useImportFile,
  useImports,
} from "./queries";

const MIB = 1024 * 1024;

function message(error: unknown, fallback: string): string {
  return error instanceof ApiError ? error.message : fallback;
}

function Counts({ report }: { report: ImportReport | ImportJob }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm tabular-nums sm:grid-cols-4">
      <div>
        <dt className="text-muted">Rows</dt>
        <dd className="text-lg font-semibold">
          {formatCount(report.rowsTotal)}
        </dd>
      </div>
      <div>
        <dt className="text-muted">New</dt>
        <dd className="text-lg font-semibold">{formatCount(report.rowsNew)}</dd>
      </div>
      <div>
        <dt className="text-muted">Already imported</dt>
        <dd className="text-lg font-semibold">
          {formatCount(report.rowsDuplicate)}
        </dd>
      </div>
      <div>
        <dt className="text-muted">Invalid</dt>
        <dd className="text-lg font-semibold">
          {formatCount(report.rowsInvalid)}
        </dd>
      </div>
    </dl>
  );
}

function RowErrors({ errors }: { errors: RowError[] }) {
  if (errors.length === 0) return null;
  return (
    <div className="mt-4 max-h-72 overflow-auto">
      <table className="w-full text-left text-sm">
        <caption className="mb-1 text-left text-xs text-muted">
          The invalid rows are skipped; the others are imported.
        </caption>
        <thead className="text-xs text-muted">
          <tr>
            <th scope="col" className="py-1 font-medium">
              Line
            </th>
            <th scope="col" className="py-1 font-medium">
              ID
            </th>
            <th scope="col" className="py-1 font-medium">
              Problem
            </th>
          </tr>
        </thead>
        <tbody>
          {errors.map((e) => (
            <tr key={`${e.line}-${e.code}`} className="border-t border-line">
              <td className="py-1 tabular-nums">{e.line}</td>
              <td className="py-1">{e.externalId ?? "–"}</td>
              <td className="py-1">{e.message}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function JobErrors({ job }: { job: ImportJob }) {
  const [open, setOpen] = useState(false);
  // Read only when opened: most jobs have no errors, and nobody opens the rest.
  const detail = useImportErrors(job.id, open);
  return (
    <details
      onToggle={(e) => {
        setOpen(e.currentTarget.open);
      }}
    >
      <summary className="cursor-pointer text-accent">
        {formatCount(job.rowsInvalid)} invalid
      </summary>
      {detail.isPending && <Loading />}
      {detail.isError && (
        <Alert tone="error">
          {message(detail.error, "The errors could not be loaded.")}
        </Alert>
      )}
      {detail.data && <RowErrors errors={detail.data.errors} />}
    </details>
  );
}

function ImportHistory() {
  const [params] = useSearchParams();
  const page = Math.max(1, Number.parseInt(params.get("page") ?? "1", 10) || 1);
  const jobs = useImports(page);
  const pages = jobs.data
    ? Math.max(1, Math.ceil(jobs.data.total / IMPORTS_PAGE_SIZE))
    : 1;

  return (
    <Card title="Earlier imports">
      {jobs.isPending && <Loading />}
      {jobs.isError && (
        <Alert tone="error">
          {message(jobs.error, "The imports could not be loaded.")}
        </Alert>
      )}
      {jobs.data?.items.length === 0 && (
        <p className="text-sm text-muted">No import yet.</p>
      )}
      {jobs.data && jobs.data.items.length > 0 && (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm tabular-nums">
              <caption className="sr-only">
                Earlier imports, newest first
              </caption>
              <thead className="text-xs text-muted">
                <tr>
                  <th scope="col" className="py-1 font-medium">
                    Started
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    File
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Status
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    New
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Already imported
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Invalid
                  </th>
                </tr>
              </thead>
              <tbody>
                {jobs.data.items.map((job) => (
                  <tr key={job.id} className="border-t border-line align-top">
                    <td className="py-1.5">{formatDateTime(job.createdAt)}</td>
                    <td className="py-1.5">
                      {job.filename ??
                        (job.source === "cli" ? "(command line)" : "–")}
                    </td>
                    <td className="py-1.5">
                      <Badge
                        tone={
                          job.status === "done"
                            ? "positive"
                            : job.status === "failed"
                              ? "negative"
                              : "warning"
                        }
                      >
                        {job.status}
                      </Badge>
                    </td>
                    <td className="py-1.5">{formatCount(job.rowsNew)}</td>
                    <td className="py-1.5">{formatCount(job.rowsDuplicate)}</td>
                    <td className="py-1.5">
                      {job.rowsInvalid > 0 ? <JobErrors job={job} /> : "0"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 && (
            <nav
              aria-label="Pages"
              className="mt-3 flex items-center gap-3 text-sm"
            >
              {page > 1 && <Link to={`?page=${String(page - 1)}`}>Newer</Link>}
              <span className="text-muted">
                Page {page} of {pages}
              </span>
              {page < pages && (
                <Link to={`?page=${String(page + 1)}`}>Older</Link>
              )}
            </nav>
          )}
        </>
      )}
    </Card>
  );
}

export function ImportsPage() {
  const inputId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportReport | null>(null);
  const [done, setDone] = useState<ImportReport | null>(null);
  const upload = useImportFile();
  const tooLarge = file !== null && file.size > MAX_IMPORT_BYTES;

  const check = () => {
    if (!file || tooLarge) return;
    setDone(null);
    upload.mutate(
      { file, dryRun: true },
      {
        onSuccess: (report) => {
          setPreview(report);
        },
      },
    );
  };
  const importIt = () => {
    if (!file) return;
    upload.mutate(
      { file, dryRun: false },
      {
        onSuccess: (report) => {
          setDone(report);
          setPreview(null);
          setFile(null);
        },
      },
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Import feedback"
        description={
          <>
            A UTF-8 CSV file with the columns <code>channel</code>,{" "}
            <code>received_at</code> and <code>text</code>, and optionally{" "}
            <code>external_id</code>, <code>product</code> and{" "}
            <code>rating</code>. Rows already imported are skipped, so sending a
            file twice is safe.
          </>
        }
      />
      <Card title="1. Choose a file and check it">
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            check();
          }}
        >
          <div className="space-y-1">
            <label htmlFor={inputId} className="block text-sm font-medium">
              CSV file
            </label>
            <input
              id={inputId}
              type="file"
              accept=".csv,text/csv"
              className={controlClass}
              aria-describedby={`${inputId}-hint`}
              aria-invalid={tooLarge || undefined}
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                // A different file: the earlier check says nothing about it.
                setPreview(null);
                setDone(null);
                upload.reset();
              }}
            />
            <p id={`${inputId}-hint`} className="text-xs text-muted">
              At most {MAX_IMPORT_BYTES / MIB} MiB. Checking writes nothing.
            </p>
          </div>
          {tooLarge && (
            <Alert tone="error">
              The file is {(file.size / MIB).toFixed(1)} MiB; at most{" "}
              {MAX_IMPORT_BYTES / MIB} MiB can be imported. Split it into
              smaller files.
            </Alert>
          )}
          <Button
            type="submit"
            variant="primary"
            disabled={!file || tooLarge || upload.isPending}
          >
            Check the file
          </Button>
        </form>
      </Card>

      {upload.isError && (
        <Alert tone="error">
          {message(upload.error, "The file could not be sent.")}
        </Alert>
      )}

      {preview && file && (
        <Card title="2. What the import would do">
          <Counts report={preview} />
          <RowErrors errors={preview.errors} />
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <Button
              variant="primary"
              onClick={importIt}
              disabled={upload.isPending || preview.rowsNew === 0}
            >
              Import {formatCount(preview.rowsNew)} new item
              {preview.rowsNew === 1 ? "" : "s"}
            </Button>
            {preview.rowsNew === 0 && (
              <span className="text-sm text-muted">
                Nothing new in this file.
              </span>
            )}
          </div>
        </Card>
      )}

      {done && (
        <Alert tone="success">
          Imported: {formatCount(done.rowsNew)} new,{" "}
          {formatCount(done.rowsDuplicate)} already there,{" "}
          {formatCount(done.rowsInvalid)} invalid. The worker tags the new items
          in the background.
        </Alert>
      )}

      <ImportHistory />
    </div>
  );
}
