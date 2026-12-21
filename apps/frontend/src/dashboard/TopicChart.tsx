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
import type { Sentiment, TopicCount } from "../api/types";
import { listHref, type FeedbackFilters } from "../feedback/filters";
import { formatCount } from "../ui/format";
import {
  AXIS,
  GAP,
  MAX_BAR,
  radius,
  SENTIMENT_COLOR,
  SENTIMENT_NAME,
  STACK,
} from "./chart";

const ROW_HEIGHT = 34;

/**
 * The topics, the most mentioned first, each split by sentiment: ranked
 * horizontal bars on one baseline compare better than a pie, and the long
 * topic names fit on the left.
 */
export function TopicChart({
  topics,
  filters,
}: {
  topics: TopicCount[];
  filters: FeedbackFilters;
}) {
  const navigate = useNavigate();
  const open = (topic: TopicCount, sentiment?: Sentiment) => {
    void navigate(
      listHref(filters, {
        topic: [topic.code],
        ...(sentiment ? { sentiment: [sentiment] } : {}),
      }),
    );
  };

  return (
    <div>
      <p className="mb-3 text-xs text-muted">
        An item can have up to three topics. Click a bar to see its items.
      </p>
      <div
        aria-hidden="true"
        style={{ height: topics.length * ROW_HEIGHT + 48 }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={topics}
            layout="vertical"
            margin={{ top: 0, right: 16, bottom: 0, left: 0 }}
            accessibilityLayer={false}
          >
            <CartesianGrid horizontal={false} stroke="var(--chart-grid)" />
            <XAxis type="number" allowDecimals={false} {...AXIS} />
            <YAxis
              type="category"
              dataKey="label"
              width={150}
              {...AXIS}
              axisLine={false}
            />
            <Tooltip
              cursor={{ fill: "var(--chart-grid)", opacity: 0.5 }}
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
                radius={radius(sentiment, "rows")}
                cursor="pointer"
                onClick={(_, index) => {
                  const topic = topics[index];
                  if (topic) open(topic, sentiment);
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
        <table className="mt-2 w-full text-left tabular-nums">
          <caption className="sr-only">Items per topic and sentiment</caption>
          <thead className="text-xs text-muted">
            <tr>
              <th scope="col" className="py-1 font-medium">
                Topic
              </th>
              <th scope="col" className="py-1 font-medium">
                All
              </th>
              {STACK.map((s) => (
                <th key={s} scope="col" className="py-1 font-medium">
                  {SENTIMENT_NAME[s]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {topics.map((topic) => (
              <tr key={topic.code} className="border-t border-line">
                <th scope="row" className="py-1 font-normal">
                  {topic.label}
                </th>
                <td className="py-1">
                  <Link
                    to={listHref(filters, { topic: [topic.code] })}
                    aria-label={`${formatCount(topic.count)} items about ${topic.label}`}
                    className="hover:text-accent-strong"
                  >
                    {formatCount(topic.count)}
                  </Link>
                </td>
                {STACK.map((s) => (
                  <td key={s} className="py-1">
                    {topic[s] > 0 ? (
                      <Link
                        to={listHref(filters, {
                          topic: [topic.code],
                          sentiment: [s],
                        })}
                        aria-label={`${formatCount(topic[s])} ${SENTIMENT_NAME[s].toLowerCase()} about ${topic.label}`}
                        className="hover:text-accent-strong"
                      >
                        {formatCount(topic[s])}
                      </Link>
                    ) : (
                      "0"
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  );
}
