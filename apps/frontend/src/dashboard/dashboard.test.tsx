import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Digest } from "../api/types";
import { EMPTY_FILTERS } from "../feedback/filters";
import {
  apiError,
  FAKE_TAG_VERSIONS,
  item,
  loggedIn,
  page,
  stats,
} from "../test/fixtures";
import { renderApp, required } from "../test/render";
import { server } from "../test/server";
import { addDays } from "./chart";
import { bucketDays } from "./SentimentChart";

const DIGEST: Digest = {
  weekStart: "2026-11-23",
  itemCount: 52,
  taggedCount: 50,
  data: {},
  text: "52 items this week. Delivery complaints rose by a third.",
  updatedAt: "2026-11-30T06:00:00Z",
};

/** Records the queries of the dashboard's requests. */
function dashboardRequests(numbers = stats()) {
  const sent = {
    stats: [] as URLSearchParams[],
    urgent: [] as URLSearchParams[],
  };
  server.use(
    ...loggedIn(),
    http.get("/api/stats", ({ request }) => {
      sent.stats.push(new URL(request.url).searchParams);
      return HttpResponse.json(numbers);
    }),
    http.get("/api/feedback", ({ request }) => {
      sent.urgent.push(new URL(request.url).searchParams);
      return HttpResponse.json(page([item()], 9));
    }),
    http.get("/api/digests", () => HttpResponse.json([DIGEST])),
    http.get("/api/tag-versions", () => HttpResponse.json(FAKE_TAG_VERSIONS)),
  );
  return sent;
}

function tile(name: string) {
  const tiles = screen.getByRole("list", { name: "Key numbers" });
  return within(tiles).getByRole("link", { name: new RegExp(name) });
}

describe("the dashboard", () => {
  it("is the start page, with the key numbers as links to their items", async () => {
    dashboardRequests();
    renderApp("/?channel=chat");
    await screen.findByRole("list", { name: "Key numbers" });
    expect(tile("Feedback items")).toHaveTextContent("120");
    expect(tile("Feedback items")).toHaveAttribute(
      "href",
      "/feedback?channel=chat",
    );
    expect(tile("Negative")).toHaveTextContent("4033% of all");
    expect(tile("Negative")).toHaveAttribute(
      "href",
      "/feedback?channel=chat&sentiment=negative",
    );
    expect(tile("Tagged")).toHaveAttribute(
      "href",
      "/feedback?channel=chat&status=done",
    );
    expect(tile("High urgency")).toHaveAttribute(
      "href",
      "/feedback?channel=chat&urgency=high",
    );
    expect(tile("Stars and text disagree")).toHaveAttribute(
      "href",
      "/mismatch?channel=chat",
    );
    expect(tile("Reviewed by a person")).toHaveAttribute(
      "href",
      "/feedback?channel=chat&humanReviewed=true",
    );
  });

  it("sends the URL's filters to the stats, as UTC days", async () => {
    const sent = dashboardRequests();
    renderApp("/?from=2026-11-01&to=2026-11-30&product=Ohmora+Phone+X");
    await screen.findByRole("list", { name: "Key numbers" });
    const query = sent.stats.at(-1);
    expect(query?.get("from")).toBe("2026-11-01T00:00:00Z");
    expect(query?.get("to")).toBe("2026-12-01T00:00:00Z");
    expect(query?.getAll("product")).toEqual(["Ohmora Phone X"]);
    // The list's order and paging mean nothing to the stats.
    expect(query?.has("sort")).toBe(false);
    expect(query?.has("page")).toBe(false);
  });

  it("puts a chosen filter in the URL and asks again", async () => {
    const sent = dashboardRequests();
    const { user, router } = renderApp("/");
    await screen.findByRole("list", { name: "Key numbers" });

    await user.selectOptions(screen.getByLabelText("Channel"), "email");
    await waitFor(() => {
      expect(router.state.location.search).toBe("?channel=email");
    });
    await waitFor(() => {
      expect(sent.stats.at(-1)?.getAll("channel")).toEqual(["email"]);
    });

    await user.selectOptions(screen.getByLabelText("Range"), "30");
    const today = new Date().toISOString().slice(0, 10);
    await waitFor(() => {
      expect(router.state.location.search).toBe(
        `?from=${addDays(today, -29)}&to=${today}&channel=email`,
      );
    });
    expect(screen.getByLabelText("Range")).toHaveValue("30");
  });

  it("gives every number of the charts as a table of links", async () => {
    dashboardRequests();
    const { user } = renderApp("/?channel=chat");
    await screen.findByRole("list", { name: "Key numbers" });

    await user.click(
      required(screen.getAllByText("Show the numbers as a table")[0]),
    );
    expect(
      screen.getByRole("link", { name: /^20 negative, / }),
    ).toHaveAttribute(
      "href",
      "/feedback?from=2026-11-23&to=2026-11-23&channel=chat&sentiment=negative",
    );

    await user.click(
      required(screen.getAllByText("Show the numbers as a table")[1]),
    );
    expect(
      screen.getByRole("link", { name: "6 negative about Price" }),
    ).toHaveAttribute(
      "href",
      "/feedback?channel=chat&sentiment=negative&topic=price",
    );
    expect(
      screen.getByRole("link", { name: "30 items about Delivery" }),
    ).toHaveAttribute("href", "/feedback?channel=chat&topic=delivery");
  });

  it("lists the urgent items no one has reviewed, within the filters", async () => {
    const sent = dashboardRequests();
    renderApp("/?channel=chat");
    const urgent = await screen.findByRole("list", { name: "Urgent items" });
    expect(within(urgent).getAllByRole("listitem")).toHaveLength(1);
    const query = sent.urgent.at(-1);
    expect(query?.getAll("urgency")).toEqual(["high"]);
    expect(query?.get("humanReviewed")).toBe("false");
    expect(query?.getAll("channel")).toEqual(["chat"]);
    expect(query?.get("pageSize")).toBe("5");
    expect(screen.getByRole("link", { name: "All 9" })).toHaveAttribute(
      "href",
      "/feedback?channel=chat&urgency=high&humanReviewed=false",
    );
  });

  it("shows the latest digest", async () => {
    dashboardRequests();
    renderApp("/");
    expect(
      await screen.findByText(/Delivery complaints rose by a third/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Read the whole digest" }),
    ).toHaveAttribute("href", "/digests/2026-11-23");
  });

  it("says so when nothing matches", async () => {
    dashboardRequests(
      stats({
        kpis: {
          total: 0,
          tagged: 0,
          negative: 0,
          highUrgency: 0,
          mismatch: 0,
          humanReviewed: 0,
        },
        sentimentOverTime: [],
        topics: [],
      }),
    );
    renderApp("/");
    expect(
      await screen.findByText("No feedback in this range."),
    ).toBeInTheDocument();
  });

  it("shows the API's message for a range it refuses", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/stats", () =>
        apiError(
          422,
          "range_too_long",
          "Weekly points cover at most 520 weeks.",
        ),
      ),
      http.get("/api/feedback", () => HttpResponse.json(page([]))),
      http.get("/api/digests", () => HttpResponse.json([])),
      http.get("/api/tag-versions", () => HttpResponse.json([])),
    );
    renderApp("/?from=1990-01-01");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Weekly points cover at most 520 weeks.",
    );
  });
});

describe("the line on who tagged the items", () => {
  it("says locally that the fake provider is a demo, not AI", async () => {
    dashboardRequests();
    renderApp("/?channel=chat");
    const line = await screen.findByText(/Tagged by/);
    expect(line).toHaveTextContent(
      "Tagged by the fake provider (prompt fake-1): demo, no AI. 4,000 items.",
    );
  });

  it("names Bedrock, the model and the prompt, version by version", async () => {
    dashboardRequests();
    server.use(
      http.get("/api/tag-versions", () =>
        HttpResponse.json([
          {
            modelId: "eu.amazon.nova-lite-v1:0",
            promptVersion: "bedrock-3",
            items: 3990,
            reprocessable: 3980,
          },
          {
            modelId: "fake",
            promptVersion: "fake-1",
            items: 1,
            reprocessable: 1,
          },
        ]),
      ),
    );
    renderApp("/");
    const line = await screen.findByText(/Tagged by/);
    expect(line).toHaveTextContent(
      "Tagged by Amazon Bedrock, eu.amazon.nova-lite-v1:0, prompt bedrock-3. 3,990 items." +
        " Also by the fake provider (prompt fake-1): demo, no AI. 1 item.",
    );
  });

  it("says so before anything is tagged", async () => {
    dashboardRequests();
    server.use(http.get("/api/tag-versions", () => HttpResponse.json([])));
    renderApp("/");
    expect(
      await screen.findByText("No item has been tagged yet."),
    ).toBeInTheDocument();
  });
});

describe("a bar's days", () => {
  const point = {
    start: "2026-11-23",
    positive: 1,
    neutral: 0,
    negative: 0,
    untagged: 0,
  };

  it("are the whole week for a week bar", () => {
    expect(bucketDays(point, "week", EMPTY_FILTERS)).toEqual({
      from: "2026-11-23",
      to: "2026-11-29",
    });
  });

  it("are cut to the filter's range at its edges", () => {
    // The filter starts on a Wednesday: the first week bar counts from there.
    expect(
      bucketDays(point, "week", {
        ...EMPTY_FILTERS,
        from: "2026-11-25",
        to: "2026-11-27",
      }),
    ).toEqual({ from: "2026-11-25", to: "2026-11-27" });
  });

  it("are one day for a day bar", () => {
    expect(bucketDays(point, "day", EMPTY_FILTERS)).toEqual({
      from: "2026-11-23",
      to: "2026-11-23",
    });
  });
});
