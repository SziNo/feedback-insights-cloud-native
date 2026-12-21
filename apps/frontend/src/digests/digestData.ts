/**
 * The numbers behind a digest's text. The API sends them as a free-form object
 * (`data`, written by the backend's digest/compute.py), so OpenAPI has no shape
 * for them: they are read here defensively, and a field that is missing or of
 * another type is simply not shown.
 */

export interface DigestSentiment {
  name: string;
  count: number;
  share: number | null;
  changePoints: number | null;
}

export interface DigestTopic {
  code: string;
  label: string;
  count: number;
  baselineAverage: number | null;
  changePct: number | null;
  negativeShare: number | null;
}

export interface DigestNumbers {
  weekEnd: string | null;
  baselineWeeks: number | null;
  highUrgency: number | null;
  highUrgencyChangePct: number | null;
  mismatch: number | null;
  corrections: number | null;
  sentiment: DigestSentiment[];
  topics: DigestTopic[];
}

type Obj = Record<string, unknown>;

function isObj(value: unknown): value is Obj {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function str(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

export function readDigestData(data: Obj): DigestNumbers {
  const sentiment: DigestSentiment[] = [];
  if (isObj(data.sentiment)) {
    for (const name of ["negative", "neutral", "positive"]) {
      const s = data.sentiment[name];
      if (isObj(s)) {
        sentiment.push({
          name,
          count: num(s.count) ?? 0,
          share: num(s.share),
          changePoints: num(s.changePoints),
        });
      }
    }
  }
  const topics: DigestTopic[] = [];
  if (Array.isArray(data.topics)) {
    for (const t of data.topics as unknown[]) {
      if (!isObj(t)) continue;
      const code = str(t.code);
      const label = str(t.label);
      if (code === null || label === null) continue;
      topics.push({
        code,
        label,
        count: num(t.count) ?? 0,
        baselineAverage: num(t.baselineAverage),
        changePct: num(t.changePct),
        negativeShare: num(t.negativeShare),
      });
    }
  }
  const high = isObj(data.highUrgency) ? data.highUrgency : {};
  return {
    weekEnd: str(data.weekEnd),
    baselineWeeks: num(data.baselineWeeks),
    highUrgency: num(high.count),
    highUrgencyChangePct: num(high.changePct),
    mismatch: num(data.mismatch),
    corrections: num(data.corrections),
    sentiment,
    topics,
  };
}

const percent = new Intl.NumberFormat(undefined, {
  style: "percent",
  maximumFractionDigits: 0,
});

export function formatShare(value: number | null): string {
  return value === null ? "–" : percent.format(value);
}

/** A signed change, "+12%" or "−3 points"; "–" when there is no baseline. */
export function formatChange(
  value: number | null,
  unit: "%" | " points",
): string {
  if (value === null) return "–";
  const sign = value > 0 ? "+" : value < 0 ? "−" : "±";
  return `${sign}${String(Math.abs(value))}${unit}`;
}
