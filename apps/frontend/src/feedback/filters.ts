/**
 * The list's filters live in the URL: a filtered list can be bookmarked and
 * shared, and the back button and a reload keep it. This module turns the URL
 * into filters (checking every value: a URL is user input) and the filters
 * into the URL and into the API's query.
 */
import { toQuery, type QueryValue } from "../api/client";
import type {
  Channel,
  Sentiment,
  SortKey,
  Status,
  TopicCode,
  Urgency,
} from "../api/types";
import {
  CHANNELS,
  SENTIMENTS,
  SORT_KEYS,
  STATUSES,
  TOPIC_CODES,
  URGENCIES,
} from "../api/vocabulary";

export const PAGE_SIZE = 25;
export const DEFAULT_SORT: SortKey = "-receivedAt";

export interface FeedbackFilters {
  /** UTC days, YYYY-MM-DD; `to` is inclusive here (the API's is exclusive). */
  from: string | null;
  to: string | null;
  channel: Channel[];
  product: string[];
  sentiment: Sentiment[];
  urgency: Urgency[];
  status: Status[];
  topic: TopicCode[];
  humanReviewed: boolean | null;
  mismatch: boolean;
  q: string;
  sort: SortKey;
  page: number;
}

export const EMPTY_FILTERS: FeedbackFilters = {
  from: null,
  to: null,
  channel: [],
  product: [],
  sentiment: [],
  urgency: [],
  status: [],
  topic: [],
  humanReviewed: null,
  mismatch: false,
  q: "",
  sort: DEFAULT_SORT,
  page: 1,
};

/** The list filters a person can set (not the paging and the order). */
export type ListKey =
  "channel" | "product" | "sentiment" | "urgency" | "status" | "topic";

const MAX_SEARCH = 200; // the API's limit
const MAX_PRODUCT = 100;

function oneOf<T extends string>(allowed: readonly T[], values: string[]): T[] {
  const set = new Set<string>(allowed);
  // Unknown values are dropped, duplicates too: a hand-edited URL must never
  // turn into a 422 from the API.
  return [...new Set(values)].filter((v): v is T => set.has(v));
}

export function isUtcDay(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  // "2026-02-31" parses to 3 March: compare back to catch it.
  return !Number.isNaN(date.getTime()) && date.toISOString().startsWith(value);
}

function day(value: string | null): string | null {
  return value !== null && isUtcDay(value) ? value : null;
}

function nextDay(value: string): string {
  const date = new Date(`${value}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}

export function parseFilters(params: URLSearchParams): FeedbackFilters {
  const q = (params.get("q") ?? "").slice(0, MAX_SEARCH);
  const sortParam = params.get("sort") ?? "";
  let sort = oneOf(SORT_KEYS, [sortParam])[0] ?? DEFAULT_SORT;
  // The API refuses "relevance" without a search.
  if (sort === "relevance" && !q.trim()) sort = DEFAULT_SORT;
  const page = Number.parseInt(params.get("page") ?? "1", 10);
  const reviewed = params.get("humanReviewed");
  return {
    from: day(params.get("from")),
    to: day(params.get("to")),
    channel: oneOf(CHANNELS, params.getAll("channel")),
    product: [...new Set(params.getAll("product"))].filter(
      (p) => p !== "" && p.length <= MAX_PRODUCT,
    ),
    sentiment: oneOf(SENTIMENTS, params.getAll("sentiment")),
    urgency: oneOf(URGENCIES, params.getAll("urgency")),
    status: oneOf(STATUSES, params.getAll("status")),
    topic: oneOf(TOPIC_CODES, params.getAll("topic")),
    humanReviewed:
      reviewed === "true" ? true : reviewed === "false" ? false : null,
    mismatch: params.get("mismatch") === "true",
    q,
    sort,
    page: Number.isFinite(page) && page >= 1 ? page : 1,
  };
}

/** The URL's query: only what differs from the defaults, so links stay short. */
export function filtersToParams(f: FeedbackFilters): URLSearchParams {
  return new URLSearchParams(
    toQuery({
      from: f.from,
      to: f.to,
      channel: f.channel,
      product: f.product,
      sentiment: f.sentiment,
      urgency: f.urgency,
      status: f.status,
      topic: f.topic,
      humanReviewed: f.humanReviewed,
      mismatch: f.mismatch || null,
      q: f.q.trim(),
      sort: f.sort === DEFAULT_SORT ? null : f.sort,
      page: f.page === 1 ? null : f.page,
    }),
  );
}

/**
 * The filter part of the API's query, shared by the list, the export and the
 * dashboard's numbers. A day picked in the filter is a UTC day, as the digest
 * and the dashboard count them; the API's `to` is exclusive, so the day after
 * the last one is sent.
 */
export function apiFilterValues(
  f: FeedbackFilters,
): Record<string, QueryValue | readonly QueryValue[]> {
  return {
    from: f.from ? `${f.from}T00:00:00Z` : null,
    to: f.to ? `${nextDay(f.to)}T00:00:00Z` : null,
    channel: f.channel,
    product: f.product,
    sentiment: f.sentiment,
    urgency: f.urgency,
    status: f.status,
    topic: f.topic,
    humanReviewed: f.humanReviewed,
    mismatch: f.mismatch || null,
    q: f.q.trim(),
  };
}

/** The list's API query for these filters, with the order and the page. */
export function apiQuery(f: FeedbackFilters, paging = true): string {
  return toQuery({
    ...apiFilterValues(f),
    sort: f.sort,
    page: paging ? f.page : null,
    pageSize: paging ? PAGE_SIZE : null,
  });
}

/**
 * A link to the list showing these filters with a few more set: what the
 * dashboard links to, so the list's total is the number that was clicked.
 */
export function listHref(
  f: FeedbackFilters,
  patch: Partial<FeedbackFilters> = {},
  path = "/feedback",
): string {
  const params = filtersToParams({
    ...f,
    sort: DEFAULT_SORT,
    page: 1,
    ...patch,
  });
  const query = params.toString();
  return query ? `${path}?${query}` : path;
}

/** How many filters are set (paging, order and search not counted). */
export function activeFilterCount(f: FeedbackFilters): number {
  const lists: ListKey[] = [
    "channel",
    "product",
    "sentiment",
    "urgency",
    "status",
    "topic",
  ];
  return (
    lists.reduce((n, key) => n + (f[key].length > 0 ? 1 : 0), 0) +
    (f.from ? 1 : 0) +
    (f.to ? 1 : 0) +
    (f.humanReviewed === null ? 0 : 1) +
    (f.mismatch ? 1 : 0)
  );
}
