import { Link, useNavigate } from "react-router";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Sentiment, SentimentPoint, Stats } from "../api/types";
import { listHref, type FeedbackFilters } from "../feedback/filters";
import { formatCount } from "../ui/format";
import {
  addDays,
  AXIS,
  GAP,
  longDay,
  MAX_BAR,
  radius,
  SENTIMENT_COLOR,
  SENTIMENT_NAME,
  shortDay,
  STACK,
} from "./chart";

/**
 * The days a bar stands for, cut to the filter's own range: a week bar at the
 * edge of the range counts only the filtered days, and its link must too.
 */
export function bucketDays(
  point: SentimentPoint,
  bucket: Stats["bucket"],
  filters: FeedbackFilters,
): { from: string; to: string } {
  let from = point.start;
  let to = bucket === "week" ? addDays(point.start, 6) : point.start;
  if (filters.from && filters.from > from) from = filters.from;
  if (filters.to && filters.to < to) to = filters.to;
  return { from, to };
}

function bucketName(point: SentimentPoint, bucket: Stats["bucket"]): string {
  return bucket === "week"
    ? `Week of ${longDay(point.start)}`
    : longDay(point.start);
}

/** Sentiment per day or week: stacked columns, one stack per bucket. */
export function SentimentChart({
  stats,
  filters,
}: {
  stats: Stats;
  filters: FeedbackFilters;
}) {
  const navigate = useNavigate();
  const points = stats.sentimentOverTime;
  const untagged = points.reduce((n, p) => n + p.untagged, 0);
  const open = (point: SentimentPoint, sentiment?: Sentiment) => {
    const days = bucketDays(point, stats.bucket, filters);
    void navigate(
      listHref(filters, {
        ...days,
        ...(sentiment ? { sentiment: [sentiment] } : {}),
      }),
    );
  };

  return (
    <div>
      <p className="mb-3 text-xs text-muted">
        Tagged items per{" "}
        {stats.bucket === "week" ? "week (from Monday)" : "day"}, UTC. Click a
        bar to see its items.
        {untagged > 0 &&
          ` ${formatCount(untagged)} not tagged yet are not shown.`}
      </p>
      {/* The picture is for the eye; the table below carries every number. */}
      <div aria-hidden="true" className="h-64">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={points}
            margin={{ top: 4, right: 8, bottom: 0, left: -12 }}
            accessibilityLayer={false}
          >
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis
              dataKey="start"
              tickFormatter={shortDay}
              minTickGap={24}
              {...AXIS}
            />
            <YAxis allowDecimals={false} {...AXIS} axisLine={false} />
            <Tooltip
              cursor={{ fill: "var(--chart-grid)", opacity: 0.5 }}
              // The label is the bar's "start" day, a YYYY-MM-DD string.
              labelFormatter={(label) =>
                typeof label === "string" && label
                  ? stats.bucket === "week"
                    ? `Week of ${longDay(label)}`
                    : longDay(label)
                  : ""
              }
              formatter={(value, name) => [formatCount(Number(value)), name]}
            />
            <Legend iconType="square" wrapperStyle={{ fontSize: 12 }} />
            {STACK.map((sentiment) => (
              <Bar
                key={sentiment}
                dataKey={sentiment}
                name={SENTIMENT_NAME[sentiment]}
                stackId="sentiment"
                fill={SENTIMENT_COLOR[sentiment]}
                maxBarSize={MAX_BAR}
                radius={radius(sentiment, "columns")}
                cursor="pointer"
                onClick={(_, index) => {
                  const point = points[index];
                  if (point) open(point, sentiment);
                }}
                {...GAP}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-accent">
          Show the numbers as a table
        </summary>
        <div className="mt-2 max-h-80 overflow-auto">
          <table className="w-full text-left tabular-nums">
            <caption className="sr-only">
              Items per {stats.bucket} and sentiment
            </caption>
            <thead className="text-xs text-muted">
              <tr>
                <th scope="col" className="py-1 font-medium">
                  {stats.bucket === "week" ? "Week" : "Day"}
                </th>
                {STACK.map((s) => (
                  <th key={s} scope="col" className="py-1 font-medium">
                    {SENTIMENT_NAME[s]}
                  </th>
                ))}
                <th scope="col" className="py-1 font-medium">
                  Not tagged
                </th>
              </tr>
            </thead>
            <tbody>
              {points.map((point) => (
                <tr key={point.start} className="border-t border-line">
                  <th scope="row" className="py-1 font-normal">
                    <Link
                      to={listHref(
                        filters,
                        bucketDays(point, stats.bucket, filters),
                      )}
                      className="hover:text-accent-strong"
                    >
                      {bucketName(point, stats.bucket)}
                    </Link>
                  </th>
                  {STACK.map((s) => (
                    <td key={s} className="py-1">
                      {point[s] > 0 ? (
                        <Link
                          to={listHref(filters, {
                            ...bucketDays(point, stats.bucket, filters),
                            sentiment: [s],
                          })}
                          aria-label={`${formatCount(point[s])} ${SENTIMENT_NAME[s].toLowerCase()}, ${bucketName(point, stats.bucket)}`}
                          className="hover:text-accent-strong"
                        >
                          {formatCount(point[s])}
                        </Link>
                      ) : (
                        "0"
                      )}
                    </td>
                  ))}
                  <td className="py-1 text-muted">
                    {formatCount(point.untagged)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
