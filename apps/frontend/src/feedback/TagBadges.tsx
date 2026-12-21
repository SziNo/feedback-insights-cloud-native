/**
 * The colours of the tags, in one place: every page shows a negative item,
 * a high urgency or a failed status the same way.
 */
import type { Sentiment, Status, Urgency } from "../api/types";
import {
  SENTIMENT_LABELS,
  STATUS_LABELS,
  URGENCY_LABELS,
} from "../api/vocabulary";
import { Badge, type BadgeTone } from "../ui/Badge";

const SENTIMENT_TONES: Record<Sentiment, BadgeTone> = {
  negative: "negative",
  neutral: "neutral",
  positive: "positive",
};

const URGENCY_TONES: Record<Urgency, BadgeTone> = {
  high: "negative",
  medium: "warning",
  low: "neutral",
};

const STATUS_TONES: Record<Status, BadgeTone> = {
  new: "accent",
  queued: "accent",
  processing: "accent",
  done: "plain",
  failed: "negative",
};

export function SentimentBadge({ value }: { value: Sentiment | null }) {
  if (!value) return <Badge>No sentiment</Badge>;
  return <Badge tone={SENTIMENT_TONES[value]}>{SENTIMENT_LABELS[value]}</Badge>;
}

export function UrgencyBadge({ value }: { value: Urgency | null }) {
  if (!value) return null;
  return (
    <Badge tone={URGENCY_TONES[value]}>{URGENCY_LABELS[value]} urgency</Badge>
  );
}

export function StatusBadge({ value }: { value: Status }) {
  return <Badge tone={STATUS_TONES[value]}>{STATUS_LABELS[value]}</Badge>;
}

/**
 * Who set an item's tags: "Human" once a person corrected them, "AI" while
 * they are the model's own, nothing before the item is tagged. It sits next to
 * the tags, so nobody mistakes a model's guess for a person's judgement.
 */
export function TagSourceBadge({
  status,
  humanReviewed,
}: {
  status: Status;
  humanReviewed: boolean;
}) {
  // A correction is checked first: the AI never overwrites it, so a person's
  // tags stay the item's tags whatever its status says.
  if (humanReviewed) {
    return (
      <Badge
        tone="accent"
        title="A person set these tags; the AI never overwrites them."
      >
        Human
      </Badge>
    );
  }
  if (status !== "done") return null;
  return (
    <Badge title="Set by the AI model; a person can correct them.">AI</Badge>
  );
}

/** Stars as text, with a label a screen reader reads as a number. */
export function Stars({ rating }: { rating: number | null }) {
  if (rating === null) return null;
  return (
    <span
      role="img"
      aria-label={`${rating} of 5 stars`}
      className="text-warning"
    >
      {"★".repeat(rating)}
      <span className="text-line">{"★".repeat(5 - rating)}</span>
    </span>
  );
}
