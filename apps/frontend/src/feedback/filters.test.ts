import { describe, expect, it } from "vitest";
import {
  activeFilterCount,
  apiQuery,
  EMPTY_FILTERS,
  filtersToParams,
  isUtcDay,
  parseFilters,
  type FeedbackFilters,
} from "./filters";

const params = (s: string) => new URLSearchParams(s);

describe("parseFilters", () => {
  it("gives the defaults for an empty URL", () => {
    expect(parseFilters(params(""))).toEqual(EMPTY_FILTERS);
  });

  it("reads repeated keys and drops unknown or repeated values", () => {
    const f = parseFilters(
      params(
        "channel=email&channel=fax&channel=email&sentiment=negative&topic=delivery&topic=x",
      ),
    );
    expect(f.channel).toEqual(["email"]);
    expect(f.sentiment).toEqual(["negative"]);
    expect(f.topic).toEqual(["delivery"]);
  });

  it("refuses an impossible or malformed day", () => {
    const f = parseFilters(params("from=2026-02-31&to=26-1-1"));
    expect(f.from).toBeNull();
    expect(f.to).toBeNull();
    expect(isUtcDay("2024-02-29")).toBe(true);
    expect(isUtcDay("2025-02-29")).toBe(false);
  });

  it("falls back to the default page and order", () => {
    const f = parseFilters(params("page=-3&sort=bogus"));
    expect(f.page).toBe(1);
    expect(f.sort).toBe("-receivedAt");
    expect(parseFilters(params("page=abc")).page).toBe(1);
  });

  it("does not keep relevance without a search", () => {
    expect(parseFilters(params("sort=relevance")).sort).toBe("-receivedAt");
    expect(parseFilters(params("sort=relevance&q=battery")).sort).toBe(
      "relevance",
    );
  });

  it("reads the three states of humanReviewed", () => {
    expect(parseFilters(params("humanReviewed=true")).humanReviewed).toBe(true);
    expect(parseFilters(params("humanReviewed=false")).humanReviewed).toBe(
      false,
    );
    expect(
      parseFilters(params("humanReviewed=maybe")).humanReviewed,
    ).toBeNull();
  });

  it("caps the search at the API's limit", () => {
    expect(parseFilters(params(`q=${"a".repeat(300)}`)).q).toHaveLength(200);
  });
});

describe("filtersToParams", () => {
  it("writes nothing for the defaults", () => {
    expect(filtersToParams(EMPTY_FILTERS).toString()).toBe("");
  });

  it("round-trips every filter", () => {
    const f: FeedbackFilters = {
      from: "2026-01-01",
      to: "2026-01-31",
      channel: ["email", "chat"],
      product: ["Ohmora Phone X"],
      sentiment: ["negative"],
      urgency: ["high"],
      status: ["done"],
      topic: ["delivery", "price"],
      humanReviewed: false,
      mismatch: true,
      q: "late parcel",
      sort: "relevance",
      page: 3,
    };
    expect(parseFilters(filtersToParams(f))).toEqual(f);
  });
});

describe("apiQuery", () => {
  it("sends UTC day bounds with an exclusive end", () => {
    const query = apiQuery({
      ...EMPTY_FILTERS,
      from: "2026-12-30",
      to: "2026-12-31",
    });
    const sent = new URLSearchParams(query);
    expect(sent.get("from")).toBe("2026-12-30T00:00:00Z");
    // The last day is included: the API's `to` is the next midnight.
    expect(sent.get("to")).toBe("2027-01-01T00:00:00Z");
  });

  it("adds paging for the list, not for the export", () => {
    expect(new URLSearchParams(apiQuery(EMPTY_FILTERS)).get("pageSize")).toBe(
      "25",
    );
    const exported = new URLSearchParams(
      apiQuery({ ...EMPTY_FILTERS, page: 4 }, false),
    );
    expect(exported.has("page")).toBe(false);
    expect(exported.get("sort")).toBe("-receivedAt");
  });
});

it("counts the active filters", () => {
  expect(activeFilterCount(EMPTY_FILTERS)).toBe(0);
  expect(
    activeFilterCount({
      ...EMPTY_FILTERS,
      channel: ["email", "chat"],
      from: "2026-01-01",
      mismatch: true,
      humanReviewed: false,
      q: "not counted",
    }),
  ).toBe(4);
});
