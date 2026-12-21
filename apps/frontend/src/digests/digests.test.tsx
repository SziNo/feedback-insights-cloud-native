import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Digest } from "../api/types";
import { apiError, loggedIn } from "../test/fixtures";
import { renderApp } from "../test/render";
import { server } from "../test/server";
import { formatChange, readDigestData } from "./digestData";

function digest(overrides: Partial<Digest> = {}): Digest {
  return {
    weekStart: "2026-11-23",
    itemCount: 52,
    taggedCount: 50,
    data: {
      weekEnd: "2026-11-29",
      baselineWeeks: 4,
      sentiment: {
        negative: { count: 20, share: 0.4, changePoints: 5.5 },
        neutral: { count: 10, share: 0.2, changePoints: null },
        positive: { count: 20, share: 0.4, changePoints: -5.5 },
      },
      topics: [
        {
          code: "delivery",
          label: "Delivery",
          count: 18,
          baselineAverage: 12,
          changePct: 50,
          negativeShare: 0.75,
        },
      ],
      highUrgency: { count: 6, baselineAverage: 4, changePct: 50 },
      mismatch: 3,
      corrections: 2,
    },
    text: "52 items this week.\nDelivery complaints rose by half.",
    updatedAt: "2026-11-30T06:00:00Z",
    ...overrides,
  };
}

describe("the digests", () => {
  it("lists the weeks, each a link to its digest", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/digests", ({ request }) => {
        expect(new URL(request.url).searchParams.get("limit")).toBe("104");
        return HttpResponse.json([digest()]);
      }),
    );
    renderApp("/digests");
    const link = await screen.findByRole("link", { name: /^Week of / });
    expect(link).toHaveAttribute("href", "/digests/2026-11-23");
  });

  it("says how to write the first one", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/digests", () => HttpResponse.json([])),
    );
    renderApp("/digests");
    expect(await screen.findByText(/No digest yet/)).toBeInTheDocument();
  });

  it("shows one week's text and numbers, with the weeks around it", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/digests/2026-11-25", () => HttpResponse.json(digest())),
    );
    renderApp("/digests/2026-11-25");
    expect(
      await screen.findByText(/Delivery complaints rose by half/),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("row", { name: /Delivery 18 \+50% 75%/ }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("row", { name: /negative 20 40% \+5\.5 points/ }),
    ).toBeInTheDocument();
    // From the week's Monday, whatever day the address named.
    expect(screen.getByRole("link", { name: "Previous week" })).toHaveAttribute(
      "href",
      "/digests/2026-11-16",
    );
    expect(screen.getByRole("link", { name: "Next week" })).toHaveAttribute(
      "href",
      "/digests/2026-11-30",
    );
  });

  it("renders the text as text, never as HTML", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/digests/2026-11-23", () =>
        HttpResponse.json(digest({ text: '<img src=x onerror="alert(1)">' })),
      ),
    );
    renderApp("/digests/2026-11-23");
    expect(
      await screen.findByText('<img src=x onerror="alert(1)">'),
    ).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("says when a week has no digest, and still offers the weeks around it", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/digests/2027-01-04", () =>
        apiError(404, "not_found", "No digest for that week."),
      ),
    );
    renderApp("/digests/2027-01-04");
    expect(
      await screen.findByText("No digest for that week."),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Previous week" })).toHaveAttribute(
      "href",
      "/digests/2026-12-28",
    );
  });

  it("does not ask the API about an address that is not a day", async () => {
    server.use(...loggedIn());
    renderApp("/digests/2026-02-31");
    expect(
      await screen.findByRole("heading", { name: "Not a day" }),
    ).toBeInTheDocument();
  });
});

describe("the digest's numbers", () => {
  it("are read defensively: a missing or odd field is left out", () => {
    const numbers = readDigestData({
      sentiment: { negative: { count: "many" } },
      topics: [
        { code: "x" },
        "nonsense",
        { code: "price", label: "Price", count: 2 },
      ],
      mismatch: "3",
    });
    expect(numbers.sentiment).toEqual([
      { name: "negative", count: 0, share: null, changePoints: null },
    ]);
    expect(numbers.topics.map((t) => t.code)).toEqual(["price"]);
    expect(numbers.mismatch).toBeNull();
    expect(numbers.highUrgency).toBeNull();
  });

  it("show a change with its sign", () => {
    expect(formatChange(12, "%")).toBe("+12%");
    expect(formatChange(-3, " points")).toBe("−3 points");
    expect(formatChange(0, "%")).toBe("±0%");
    expect(formatChange(null, "%")).toBe("–");
  });
});
