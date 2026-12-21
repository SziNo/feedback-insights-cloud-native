import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { ImportJob, ImportReport } from "../api/types";
import { apiError, loggedIn, session } from "../test/fixtures";
import { renderApp } from "../test/render";
import { server } from "../test/server";
import { MAX_IMPORT_BYTES } from "./queries";

const CSV =
  "channel,received_at,text\nemail,2026-11-20T10:00:00Z,Late parcel\n";

function report(overrides: Partial<ImportReport> = {}): ImportReport {
  return {
    dryRun: true,
    jobId: null,
    status: null,
    rowsTotal: 3,
    rowsNew: 2,
    rowsDuplicate: 0,
    rowsInvalid: 1,
    errors: [
      {
        line: 4,
        externalId: "ext-9",
        code: "bad_channel",
        message: "Unknown channel: fax.",
      },
    ],
    ...overrides,
  };
}

function job(overrides: Partial<ImportJob> = {}): ImportJob {
  return {
    id: 7,
    source: "api",
    filename: "november.csv",
    createdBy: 1,
    status: "done",
    rowsTotal: 10,
    rowsNew: 9,
    rowsDuplicate: 0,
    rowsInvalid: 1,
    createdAt: "2026-11-30T09:00:00Z",
    finishedAt: "2026-11-30T09:00:02Z",
    ...overrides,
  };
}

interface Sent {
  dryRun: string | null;
  filename: string | null;
  contentType: string | null;
  csrf: string | null;
  body: string;
}

function importServer(answer = report()) {
  const sent: Sent[] = [];
  server.use(
    ...loggedIn(session({ role: "admin" })),
    http.post("/api/imports", async ({ request }) => {
      const url = new URL(request.url);
      const dryRun = url.searchParams.get("dryRun");
      sent.push({
        dryRun,
        filename: url.searchParams.get("filename"),
        contentType: request.headers.get("content-type"),
        csrf: request.headers.get("x-csrf-token"),
        body: await request.text(),
      });
      return dryRun
        ? HttpResponse.json(answer)
        : HttpResponse.json(
            { ...answer, dryRun: false, jobId: 8, status: "done" },
            { status: 201 },
          );
    }),
    http.get("/api/imports", () =>
      HttpResponse.json({ items: [job()], total: 1, page: 1, pageSize: 20 }),
    ),
    http.get("/api/imports/7", () =>
      HttpResponse.json({ ...job(), errors: report().errors }),
    ),
  );
  return sent;
}

function csvFile(content = CSV, name = "november.csv") {
  return new File([content], name, { type: "text/csv" });
}

describe("the import", () => {
  it("checks the file first, then imports the same file", async () => {
    const sent = importServer();
    const { user } = renderApp("/imports");
    await user.upload(await screen.findByLabelText("CSV file"), csvFile());
    await user.click(screen.getByRole("button", { name: "Check the file" }));

    // The check: the raw file as text/csv, with dryRun, and nothing written.
    await screen.findByRole("heading", { name: "2. What the import would do" });
    expect(sent).toHaveLength(1);
    expect(sent[0]).toEqual({
      dryRun: "true",
      filename: "november.csv",
      contentType: "text/csv",
      csrf: "csrf-1",
      body: CSV,
    });
    expect(screen.getByText("Unknown channel: fax.")).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Import 2 new items" }),
    );
    expect(await screen.findByText(/Imported: 2 new/)).toBeInTheDocument();
    expect(sent).toHaveLength(2);
    expect(sent[1]?.dryRun).toBeNull();
    expect(sent[1]?.body).toBe(CSV);
  });

  it("refuses a file over the limit before sending it", async () => {
    const sent = importServer();
    const { user } = renderApp("/imports");
    const big = csvFile();
    Object.defineProperty(big, "size", { value: MAX_IMPORT_BYTES + 1 });
    await user.upload(await screen.findByLabelText("CSV file"), big);
    expect(screen.getByRole("alert")).toHaveTextContent("at most 10 MiB");
    expect(
      screen.getByRole("button", { name: "Check the file" }),
    ).toBeDisabled();
    expect(sent).toHaveLength(0);
  });

  it("shows the server's reason for refusing the file", async () => {
    importServer();
    // Added later, so it answers before importServer's handler.
    server.use(
      http.post("/api/imports", () =>
        apiError(422, "bad_header", "The header misses the column text."),
      ),
    );
    const { user } = renderApp("/imports");
    await user.upload(await screen.findByLabelText("CSV file"), csvFile());
    await user.click(screen.getByRole("button", { name: "Check the file" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The header misses the column text.",
    );
  });

  it("forgets the check when another file is chosen", async () => {
    importServer();
    const { user } = renderApp("/imports");
    const input = await screen.findByLabelText("CSV file");
    await user.upload(input, csvFile());
    await user.click(screen.getByRole("button", { name: "Check the file" }));
    await screen.findByRole("heading", { name: "2. What the import would do" });
    await user.upload(input, csvFile("other", "december.csv"));
    expect(
      screen.queryByRole("heading", { name: "2. What the import would do" }),
    ).not.toBeInTheDocument();
  });

  it("lists the earlier imports and reads a job's errors when asked", async () => {
    let detailAsked = 0;
    importServer();
    server.use(
      http.get("/api/imports/7", () => {
        detailAsked += 1;
        return HttpResponse.json({ ...job(), errors: report().errors });
      }),
    );
    const { user } = renderApp("/imports");
    const table = await screen.findByRole("table", {
      name: "Earlier imports, newest first",
    });
    expect(within(table).getByText("november.csv")).toBeInTheDocument();
    expect(detailAsked).toBe(0);
    await user.click(within(table).getByText("1 invalid"));
    expect(
      await within(table).findByText("Unknown channel: fax."),
    ).toBeInTheDocument();
    expect(detailAsked).toBe(1);
  });

  it("works with the keyboard once the file is chosen", async () => {
    // Choosing the file opens the system's own dialog, which a test cannot
    // drive; from there on, Tab and Enter do everything.
    const sent = importServer();
    const { user } = renderApp("/imports");
    const input = await screen.findByLabelText("CSV file");
    await user.upload(input, csvFile());
    input.focus();

    await user.tab();
    expect(
      screen.getByRole("button", { name: "Check the file" }),
    ).toHaveFocus();
    await user.keyboard("{Enter}");
    const confirm = await screen.findByRole("button", {
      name: "Import 2 new items",
    });
    await user.tab();
    expect(confirm).toHaveFocus();
    await user.keyboard("{Enter}");
    await waitFor(() => {
      expect(sent.map((s) => s.dryRun)).toEqual(["true", null]);
    });
  });
});
