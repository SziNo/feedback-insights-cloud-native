import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { ReprocessIn, ReprocessOut, TagVersion } from "../api/types";
import { apiError, loggedIn, session } from "../test/fixtures";
import { renderApp, required } from "../test/render";
import { server } from "../test/server";

const VERSIONS: TagVersion[] = [
  {
    modelId: "fake",
    promptVersion: "fake-1",
    items: 4000,
    reprocessable: 3990,
  },
  {
    modelId: "eu.anthropic.claude-haiku-4-5",
    promptVersion: "v2",
    items: 120,
    reprocessable: 118,
  },
];

function plan(overrides: Partial<ReprocessOut> = {}): ReprocessOut {
  return {
    confirmed: false,
    count: 118,
    maxItems: 5000,
    estimate: {
      items: 118,
      calls: 6,
      inputTokens: 30000,
      outputTokens: 9000,
      costUsd: 0.075,
      modelId: "eu.anthropic.claude-haiku-4-5",
    },
    ...overrides,
  };
}

function reprocessServer(answer = plan()) {
  const sent: ReprocessIn[] = [];
  server.use(
    ...loggedIn(session({ role: "admin" })),
    http.get("/api/tag-versions", () => HttpResponse.json(VERSIONS)),
    http.post("/api/reprocess", async ({ request }) => {
      const body = (await request.json()) as ReprocessIn;
      sent.push(body);
      return HttpResponse.json(
        body.confirm ? { ...answer, confirmed: true } : answer,
      );
    }),
  );
  return sent;
}

describe("the reprocessing", () => {
  it("counts first, then asks, then puts the items back", async () => {
    const sent = reprocessServer();
    const { user } = renderApp("/reprocess");
    await user.click(
      await screen.findByRole("radio", {
        name: "eu.anthropic.claude-haiku-4-5",
      }),
    );
    await user.type(screen.getByLabelText("Received from"), "2026-11-01");
    await user.click(
      screen.getByRole("button", {
        name: "Count the items and estimate the cost",
      }),
    );

    await screen.findByText(/would go back to the queue/);
    expect(sent).toHaveLength(1);
    expect(sent[0]).toMatchObject({
      confirm: false,
      modelIds: ["eu.anthropic.claude-haiku-4-5"],
      promptVersions: ["v2"],
      from: "2026-11-01T00:00:00Z",
      to: null,
    });
    const card = required(
      screen
        .getByRole("heading", { name: "2. Check and confirm" })
        .closest("section"),
    );
    expect(within(card).getByText("$0.075")).toBeInTheDocument();

    // The button only opens the question; nothing is sent yet.
    await user.click(
      screen.getByRole("button", { name: "Reprocess 118 items…" }),
    );
    const dialog = screen.getByRole("dialog", {
      name: "Reprocess these items?",
    });
    expect(sent).toHaveLength(1);
    await user.click(within(dialog).getByRole("button", { name: "Reprocess" }));

    expect(
      await screen.findByText(/118 items put back in the queue/),
    ).toBeInTheDocument();
    expect(sent).toHaveLength(2);
    expect(sent[1]).toMatchObject({
      confirm: true,
      modelIds: ["eu.anthropic.claude-haiku-4-5"],
    });
  });

  it("sends nothing when the question is cancelled", async () => {
    const sent = reprocessServer();
    const { user } = renderApp("/reprocess");
    await user.click(
      await screen.findByRole("button", {
        name: "Count the items and estimate the cost",
      }),
    );
    await user.click(
      await screen.findByRole("button", { name: "Reprocess 118 items…" }),
    );
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(sent.map((s) => s.confirm)).toEqual([false]);
  });

  it("does not offer more items than the server allows", async () => {
    reprocessServer(plan({ count: 6000, maxItems: 5000 }));
    const { user } = renderApp("/reprocess");
    await user.click(
      await screen.findByRole("button", {
        name: "Count the items and estimate the cost",
      }),
    );
    expect(await screen.findByText(/At most 5,000 items/)).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Reprocess 6,000 items…" }),
    ).toBeDisabled();
  });

  it("shows the server's message when another reprocessing runs", async () => {
    reprocessServer();
    server.use(
      http.post("/api/reprocess", async ({ request }) => {
        const body = (await request.json()) as ReprocessIn;
        return body.confirm
          ? apiError(409, "reprocess_busy", "Another reprocessing is running.")
          : HttpResponse.json(plan());
      }),
    );
    const { user } = renderApp("/reprocess");
    await user.click(
      await screen.findByRole("button", {
        name: "Count the items and estimate the cost",
      }),
    );
    await user.click(
      await screen.findByRole("button", { name: "Reprocess 118 items…" }),
    );
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Reprocess",
      }),
    );
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "Another reprocessing is running.",
      );
    });
  });
});
