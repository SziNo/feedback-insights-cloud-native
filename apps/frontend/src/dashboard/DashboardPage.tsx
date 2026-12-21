import { useCallback } from "react";
import { Link, useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import type { Kpis } from "../api/types";
import { CHANNEL_LABELS, CHANNELS } from "../api/vocabulary";
import {
  filtersToParams,
  listHref,
  parseFilters,
  type FeedbackFilters,
} from "../feedback/filters";
import { FeedbackRow } from "../feedback/FeedbackRow";
import { useProducts } from "../feedback/queries";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { cx } from "../ui/cx";
import { Field } from "../ui/Field";
import { formatCount } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { Select } from "../ui/Select";
import { addDays, longDay } from "./chart";
import {
  URGENT_COUNT,
  urgentFilters,
  useDigests,
  useStats,
  useUrgent,
} from "./queries";
import { TaggedBy } from "./TaggedBy";
import { SentimentChart } from "./SentimentChart";
import { TopicChart } from "./TopicChart";

const RANGES = [
  { value: "all", label: "All time", days: null },
  { value: "30", label: "Last 30 days", days: 30 },
  { value: "90", label: "Last 90 days", days: 90 },
  { value: "365", label: "Last 12 months", days: 365 },
  { value: "custom", label: "Custom", days: null },
] as const;

function todayUtc(): string {
  return new Date().toISOString().slice(0, 10);
}

/** The preset the range matches, or "custom". */
function rangeOf(f: FeedbackFilters, today: string): string {
  if (!f.from && !f.to) return "all";
  const preset = RANGES.find(
    (r) =>
      r.days !== null &&
      f.to === today &&
      f.from === addDays(today, 1 - r.days),
  );
  return preset?.value ?? "custom";
}

interface Tile {
  key: keyof Kpis;
  label: string;
  href: (f: FeedbackFilters) => string;
}

// Each tile opens the list that shows exactly its items (the backend counts
// them with the same conditions, and a test holds it to that).
const TILES: Tile[] = [
  { key: "total", label: "Feedback items", href: (f) => listHref(f) },
  {
    key: "tagged",
    label: "Tagged",
    href: (f) => listHref(f, { status: ["done"] }),
  },
  {
    key: "negative",
    label: "Negative",
    href: (f) => listHref(f, { sentiment: ["negative"] }),
  },
  {
    key: "highUrgency",
    label: "High urgency",
    href: (f) => listHref(f, { urgency: ["high"] }),
  },
  {
    key: "mismatch",
    label: "Stars and text disagree",
    href: (f) => listHref(f, {}, "/mismatch"),
  },
  {
    key: "humanReviewed",
    label: "Reviewed by a person",
    href: (f) => listHref(f, { humanReviewed: true }),
  },
];

function share(part: number, whole: number): string | null {
  return whole > 0 ? `${Math.round((part / whole) * 100)}% of all` : null;
}

export function DashboardPage() {
  const [params, setParams] = useSearchParams();
  const filters = parseFilters(params);
  const stats = useStats(filters);
  const urgent = useUrgent(filters);
  const digests = useDigests(1);
  const products = useProducts();
  const today = todayUtc();

  const change = useCallback(
    (patch: Partial<FeedbackFilters>) => {
      setParams((current) =>
        filtersToParams({ ...parseFilters(current), page: 1, ...patch }),
      );
    },
    [setParams],
  );

  const range = rangeOf(filters, today);
  const latest = digests.data?.[0];

  return (
    <div>
      <PageHeader
        title="Dashboard"
        description="What customers wrote about, and how they felt. Every number opens the items behind it."
      />
      <TaggedBy />

      {/* One row of filters above everything they scope. */}
      <form
        aria-label="Dashboard filters"
        className="mb-6 flex flex-wrap items-start gap-3 rounded-lg border border-line bg-surface p-4"
        onSubmit={(e) => {
          e.preventDefault();
        }}
      >
        <Select
          label="Range"
          className="w-40"
          options={RANGES}
          value={range}
          onChange={(e) => {
            const preset = RANGES.find((r) => r.value === e.target.value);
            if (!preset || preset.value === "custom") return;
            change(
              preset.days === null
                ? { from: null, to: null }
                : { from: addDays(today, 1 - preset.days), to: today },
            );
          }}
        />
        <Field
          label="From"
          hint="UTC day"
          type="date"
          className="w-40"
          value={filters.from ?? ""}
          onChange={(e) => {
            change({ from: e.target.value || null });
          }}
        />
        <Field
          label="To"
          hint="UTC day, included"
          type="date"
          className="w-40"
          value={filters.to ?? ""}
          onChange={(e) => {
            change({ to: e.target.value || null });
          }}
        />
        <Select
          label="Channel"
          className="w-40"
          options={[
            { value: "", label: "All channels" },
            ...CHANNELS.map((c) => ({ value: c, label: CHANNEL_LABELS[c] })),
          ]}
          value={filters.channel.length === 1 ? (filters.channel[0] ?? "") : ""}
          onChange={(e) => {
            const value = e.target.value as
              FeedbackFilters["channel"][number] | "";
            change({ channel: value ? [value] : [] });
          }}
        />
        <Select
          label="Product"
          className="w-48"
          options={[
            { value: "", label: "All products" },
            ...(products.data ?? []).map((p) => ({ value: p, label: p })),
          ]}
          value={filters.product.length === 1 ? (filters.product[0] ?? "") : ""}
          onChange={(e) => {
            change({ product: e.target.value ? [e.target.value] : [] });
          }}
        />
        {params.size > 0 && (
          <Button
            variant="ghost"
            className="mt-6"
            onClick={() => {
              setParams(new URLSearchParams());
            }}
          >
            Clear
          </Button>
        )}
      </form>

      {stats.isPending && <Loading />}
      {stats.isError && (
        <Alert tone="error">
          {stats.error instanceof ApiError
            ? stats.error.message
            : "The numbers could not be loaded."}
        </Alert>
      )}
      {stats.data && (
        <div
          aria-busy={stats.isFetching}
          className={cx(
            "space-y-6 transition-opacity",
            stats.isPlaceholderData && "opacity-60",
          )}
        >
          <ul
            aria-label="Key numbers"
            className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6"
          >
            {TILES.map((tile) => {
              const value = stats.data.kpis[tile.key];
              const of =
                tile.key === "total"
                  ? null
                  : share(value, stats.data.kpis.total);
              return (
                <li key={tile.key}>
                  <Link
                    to={tile.href(filters)}
                    className="block h-full rounded-lg border border-line bg-surface p-4 hover:border-accent"
                  >
                    <span className="block text-sm text-muted">
                      {tile.label}
                    </span>
                    <span className="mt-1 block text-2xl font-semibold">
                      {formatCount(value)}
                    </span>
                    {of && <span className="text-xs text-muted">{of}</span>}
                  </Link>
                </li>
              );
            })}
          </ul>

          {stats.data.kpis.total === 0 ? (
            <Alert>No feedback in this range.</Alert>
          ) : (
            <div className="grid gap-6 xl:grid-cols-2">
              <Card title="Sentiment over time">
                <SentimentChart stats={stats.data} filters={filters} />
              </Card>
              <Card title="Topics">
                {stats.data.topics.length > 0 ? (
                  <TopicChart topics={stats.data.topics} filters={filters} />
                ) : (
                  <p className="text-sm text-muted">No topics tagged yet.</p>
                )}
              </Card>
            </div>
          )}
        </div>
      )}

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card
          title="Urgent, not reviewed yet"
          actions={
            urgent.data && urgent.data.total > URGENT_COUNT ? (
              <Link
                to={listHref(urgentFilters(filters))}
                className="text-sm text-accent hover:text-accent-strong"
              >
                All {formatCount(urgent.data.total)}
              </Link>
            ) : null
          }
        >
          {urgent.isPending && <Loading />}
          {urgent.isError && (
            <Alert tone="error">The urgent items could not be loaded.</Alert>
          )}
          {urgent.data?.items.length === 0 && (
            <p className="text-sm text-muted">
              Nothing urgent waits for a person.
            </p>
          )}
          {urgent.data && urgent.data.items.length > 0 && (
            <ol aria-label="Urgent items" className="space-y-3">
              {urgent.data.items.map((item) => (
                <FeedbackRow key={item.id} item={item} listSearch="" />
              ))}
            </ol>
          )}
        </Card>
        <Card
          title="Latest weekly digest"
          actions={
            <Link
              to="/digests"
              className="text-sm text-accent hover:text-accent-strong"
            >
              All digests
            </Link>
          }
        >
          {digests.isPending && <Loading />}
          {digests.isError && (
            <Alert tone="error">The digest could not be loaded.</Alert>
          )}
          {digests.data?.length === 0 && (
            <p className="text-sm text-muted">
              No digest yet. The <code>digest</code> command writes one a week.
            </p>
          )}
          {latest && (
            <div className="text-sm">
              <p className="mb-2 text-xs text-muted">
                Week of {longDay(latest.weekStart)}, all feedback (the filters
                above do not apply)
              </p>
              <p className="line-clamp-6 whitespace-pre-line">{latest.text}</p>
              <Link
                to={`/digests/${latest.weekStart}`}
                className="mt-2 inline-block text-accent hover:text-accent-strong"
              >
                Read the whole digest
              </Link>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
