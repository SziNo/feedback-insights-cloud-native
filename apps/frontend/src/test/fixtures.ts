import { http, HttpResponse } from "msw";
import type {
  FeedbackDetail,
  FeedbackItem,
  FeedbackPage,
  SessionOut,
  Stats,
  TagVersion,
  Topic,
  User,
} from "../api/types";

export function user(overrides: Partial<User> = {}): User {
  return {
    id: 1,
    username: "my-user",
    role: "analyst",
    isActive: true,
    mustChangePassword: false,
    lastLoginAt: null,
    lockedUntil: null,
    createdAt: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

export function session(
  overrides: Partial<User> = {},
  csrfToken = "csrf-1",
): SessionOut {
  return { user: user(overrides), csrfToken };
}

export const TOPICS: Topic[] = [
  { code: "delivery", label: "Delivery" },
  { code: "price", label: "Price" },
  { code: "quality", label: "Product quality" },
  { code: "battery", label: "Battery" },
  { code: "customer_service", label: "Customer service" },
  { code: "returns", label: "Returns and refunds" },
  { code: "usability", label: "Ease of use" },
  { code: "payment", label: "Payment" },
  { code: "warranty", label: "Warranty and repair" },
  { code: "app_website", label: "App and website" },
];

export function item(overrides: Partial<FeedbackItem> = {}): FeedbackItem {
  return {
    id: 42,
    externalId: "ext-42",
    channel: "email",
    product: "Ohmora Phone X",
    receivedAt: "2026-11-20T10:00:00Z",
    rating: null,
    status: "done",
    sentiment: "negative",
    sentimentScore: -0.8,
    urgency: "high",
    summary: "The parcel came a week late.",
    humanReviewed: false,
    topics: ["delivery"],
    excerpt: "My parcel arrived a week late and nobody answered my e-mails.",
    ...overrides,
  };
}

export function page(
  items: FeedbackItem[],
  total = items.length,
  pageNo = 1,
): FeedbackPage {
  return { items, total, page: pageNo, pageSize: 25 };
}

export function detail(
  overrides: Partial<FeedbackDetail> = {},
): FeedbackDetail {
  return {
    id: 42,
    externalId: "ext-42",
    channel: "email",
    product: "Ohmora Phone X",
    language: "en",
    text: "My parcel arrived a week late and nobody answered my e-mails.",
    receivedAt: "2026-11-20T10:00:00Z",
    rating: null,
    status: "done",
    sentiment: "negative",
    sentimentScore: -0.8,
    urgency: "high",
    summary: "The parcel came a week late.",
    topics: [
      { code: "delivery", label: "Delivery", source: "ai", confidence: 0.93 },
    ],
    humanReviewed: false,
    processedAt: "2026-11-20T10:01:00Z",
    modelId: "fake",
    promptVersion: "fake-1",
    importJobId: 3,
    createdAt: "2026-11-20T10:00:30Z",
    ...overrides,
  };
}

/** A logged-in analyst with an empty list: the base most tests start from. */
export function loggedIn(s: SessionOut = session()) {
  return [
    http.get("/api/auth/me", () => HttpResponse.json(s)),
    http.get("/api/topics", () => HttpResponse.json(TOPICS)),
    http.get("/api/products", () =>
      HttpResponse.json(["Ohmora Phone X", "Ohmora Laptop 14"]),
    ),
  ];
}

export function loggedOut() {
  return [
    http.get("/api/auth/me", () =>
      HttpResponse.json(
        {
          error: {
            code: "not_authenticated",
            message: "Please log in.",
            requestId: "r",
          },
        },
        { status: 401 },
      ),
    ),
    http.get("/api/topics", () => HttpResponse.json(TOPICS)),
    http.get("/api/products", () => HttpResponse.json([])),
  ];
}

export function apiError(
  status: number,
  code: string,
  message: string,
  headers = {},
) {
  return HttpResponse.json(
    { error: { code, message, requestId: "req-t" } },
    { status, headers },
  );
}

export function stats(overrides: Partial<Stats> = {}): Stats {
  return {
    kpis: {
      total: 120,
      tagged: 100,
      negative: 40,
      highUrgency: 12,
      mismatch: 7,
      humanReviewed: 5,
    },
    bucket: "day",
    sentimentOverTime: [
      {
        start: "2026-11-23",
        positive: 10,
        neutral: 5,
        negative: 20,
        untagged: 2,
      },
      {
        start: "2026-11-24",
        positive: 0,
        neutral: 3,
        negative: 0,
        untagged: 0,
      },
    ],
    topics: [
      {
        code: "delivery",
        label: "Delivery",
        count: 30,
        positive: 5,
        neutral: 5,
        negative: 20,
      },
      {
        code: "price",
        label: "Price",
        count: 8,
        positive: 0,
        neutral: 2,
        negative: 6,
      },
    ],
    ...overrides,
  };
}

/** The local stack's answer: every item tagged by the fake provider. */
export const FAKE_TAG_VERSIONS: TagVersion[] = [
  {
    modelId: "fake",
    promptVersion: "fake-1",
    items: 4000,
    reprocessable: 3990,
  },
];

/** What the dashboard reads besides the session: its numbers, the urgent
 * items, the latest digest (none) and who tagged the items. */
export function dashboard(numbers: Stats = stats()) {
  return [
    http.get("/api/stats", () => HttpResponse.json(numbers)),
    http.get("/api/feedback", () => HttpResponse.json(page([]))),
    http.get("/api/digests", () => HttpResponse.json([])),
    http.get("/api/tag-versions", () => HttpResponse.json(FAKE_TAG_VERSIONS)),
  ];
}
