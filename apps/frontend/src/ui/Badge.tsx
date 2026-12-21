import type { ReactNode } from "react";
import { cx } from "./cx";

export type BadgeTone =
  "negative" | "neutral" | "positive" | "warning" | "accent" | "plain";

const tones: Record<BadgeTone, string> = {
  negative: "bg-negative-soft text-negative",
  neutral: "bg-neutral-soft text-neutral",
  positive: "bg-positive-soft text-positive",
  warning: "bg-warning-soft text-warning",
  accent: "bg-accent-soft text-accent-strong",
  plain: "border border-line text-muted",
};

/** A small label. The colour is never the only signal: the text says it too. */
export function Badge({
  tone = "plain",
  children,
  title,
}: {
  tone?: BadgeTone;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        tones[tone],
      )}
    >
      {children}
    </span>
  );
}
