import type { Sentiment } from "../api/types";

/** The order of a stack: negative at the baseline, as the eye reads it first. */
export const STACK: readonly Sentiment[] = ["negative", "neutral", "positive"];

export const SENTIMENT_COLOR: Record<Sentiment, string> = {
  negative: "var(--chart-negative)",
  neutral: "var(--chart-neutral)",
  positive: "var(--chart-positive)",
};

export const SENTIMENT_NAME: Record<Sentiment, string> = {
  negative: "Negative",
  neutral: "Neutral",
  positive: "Positive",
};

/** The chart's surface, drawn between stacked segments as a 2px gap. */
export const GAP = { stroke: "#ffffff", strokeWidth: 2 } as const;

export const AXIS = {
  stroke: "var(--chart-axis)",
  tick: { fill: "var(--chart-ink)", fontSize: 12 },
  tickLine: false,
} as const;

/** Bars never fill their slot: at most 24px thick. */
export const MAX_BAR = 24;

/** The last segment of a stack gets the rounded end, the baseline stays square. */
export function radius(
  sentiment: Sentiment,
  layout: "columns" | "rows",
): [number, number, number, number] {
  if (sentiment !== STACK.at(-1)) return [0, 0, 0, 0];
  return layout === "columns" ? [4, 4, 0, 0] : [0, 4, 4, 0];
}

const dayLabel = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});
const fullDay = new Intl.DateTimeFormat(undefined, {
  dateStyle: "medium",
  timeZone: "UTC",
});

/** A UTC day (YYYY-MM-DD) as a short label, read in UTC like the data. */
export function shortDay(day: string): string {
  return dayLabel.format(new Date(`${day}T00:00:00Z`));
}

export function longDay(day: string): string {
  return fullDay.format(new Date(`${day}T00:00:00Z`));
}

export function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}
