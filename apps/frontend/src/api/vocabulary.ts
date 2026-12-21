/**
 * The enum values as runtime lists (the URL's filters are checked against them)
 * and their labels. The type checks below fail the build when the backend adds
 * or removes a value and these lists were not updated.
 */
import type {
  Channel,
  Sentiment,
  SortKey,
  Status,
  TopicCode,
  Urgency,
} from "./types";

/** Compiles only when the list holds every member of the union. */
type Exhaustive<Union, List extends readonly Union[]> =
  Exclude<Union, List[number]> extends never ? List : never;

function exhaustive<Union>() {
  return <const List extends readonly Union[]>(
    list: List & Exhaustive<Union, List>,
  ): List => list;
}

export const CHANNELS = exhaustive<Channel>()([
  "email",
  "app_review",
  "survey",
  "chat",
]);
export const SENTIMENTS = exhaustive<Sentiment>()([
  "negative",
  "neutral",
  "positive",
]);
export const URGENCIES = exhaustive<Urgency>()(["low", "medium", "high"]);
export const STATUSES = exhaustive<Status>()([
  "new",
  "queued",
  "processing",
  "done",
  "failed",
]);
export const TOPIC_CODES = exhaustive<TopicCode>()([
  "delivery",
  "price",
  "quality",
  "battery",
  "customer_service",
  "returns",
  "usability",
  "payment",
  "warranty",
  "app_website",
]);
export const SORT_KEYS = exhaustive<SortKey>()([
  "-receivedAt",
  "receivedAt",
  "-rating",
  "rating",
  "sentimentScore",
  "-sentimentScore",
  "relevance",
]);

export const CHANNEL_LABELS: Record<Channel, string> = {
  email: "E-mail",
  app_review: "App review",
  survey: "Survey",
  chat: "Chat",
};
export const SENTIMENT_LABELS: Record<Sentiment, string> = {
  negative: "Negative",
  neutral: "Neutral",
  positive: "Positive",
};
export const URGENCY_LABELS: Record<Urgency, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
};
export const STATUS_LABELS: Record<Status, string> = {
  new: "New",
  queued: "Queued",
  processing: "Processing",
  done: "Tagged",
  failed: "Failed",
};
export const SORT_LABELS: Record<SortKey, string> = {
  "-receivedAt": "Newest first",
  receivedAt: "Oldest first",
  "-rating": "Most stars first",
  rating: "Fewest stars first",
  sentimentScore: "Most negative first",
  "-sentimentScore": "Most positive first",
  relevance: "Best match",
};

/** The AI and a person may give at most this many topics (ai/schema.py). */
export const MAX_TOPICS = 3;
