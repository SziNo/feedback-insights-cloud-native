import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router";
import { api, ApiError } from "../api/client";
import type { Digest } from "../api/types";
import { addDays, longDay } from "../dashboard/chart";
import { isUtcDay } from "../feedback/filters";
import { Alert } from "../ui/Alert";
import { buttonClass } from "../ui/Button";
import { Card } from "../ui/Card";
import { formatCount, formatDateTime } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { formatChange, formatShare, readDigestData } from "./digestData";

function WeekNav({ monday }: { monday: string }) {
  return (
    <nav aria-label="Weeks" className="flex gap-2">
      <Link to={`/digests/${addDays(monday, -7)}`} className={buttonClass()}>
        Previous week
      </Link>
      <Link to={`/digests/${addDays(monday, 7)}`} className={buttonClass()}>
        Next week
      </Link>
    </nav>
  );
}

/** Any day of the week will do: the API finds its Monday. */
export function DigestPage() {
  const { week = "" } = useParams();
  const valid = isUtcDay(week);
  const digest = useQuery({
    queryKey: ["digest", week],
    queryFn: ({ signal }) => api<Digest>(`/digests/${week}`, { signal }),
    enabled: valid,
  });

  if (!valid) {
    return (
      <PageHeader
        title="Not a day"
        description="The address should end in a day, such as /digests/2026-11-23."
      />
    );
  }
  const notFound =
    digest.error instanceof ApiError && digest.error.status === 404;
  const d = digest.data;
  const numbers = d ? readDigestData(d.data) : null;

  return (
    <div>
      <PageHeader
        title={d ? `Week of ${longDay(d.weekStart)}` : "Weekly digest"}
        description={
          numbers?.weekEnd && d
            ? `${longDay(d.weekStart)} to ${longDay(numbers.weekEnd)}, UTC. Written ${formatDateTime(d.updatedAt)}.`
            : undefined
        }
        actions={
          <>
            <Link to="/digests" className={buttonClass("ghost")}>
              All digests
            </Link>
            {d && <WeekNav monday={d.weekStart} />}
            {notFound && <WeekNav monday={week} />}
          </>
        }
      />
      {digest.isPending && <Loading />}
      {notFound && <Alert>No digest for that week.</Alert>}
      {digest.isError && !notFound && (
        <Alert tone="error">
          {digest.error instanceof ApiError
            ? digest.error.message
            : "The digest could not be loaded."}
        </Alert>
      )}
      {d && numbers && (
        <div className="grid gap-6 lg:grid-cols-[3fr_2fr]">
          <Card title="Summary">
            {/* Text from the backend: rendered as text, never as HTML. */}
            <p className="text-sm whitespace-pre-line">{d.text}</p>
          </Card>
          <Card title="The numbers">
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm tabular-nums">
              <dt className="text-muted">Items</dt>
              <dd>{formatCount(d.itemCount)}</dd>
              <dt className="text-muted">Tagged</dt>
              <dd>{formatCount(d.taggedCount)}</dd>
              {numbers.highUrgency !== null && (
                <>
                  <dt className="text-muted">High urgency</dt>
                  <dd>
                    {formatCount(numbers.highUrgency)} (
                    {formatChange(numbers.highUrgencyChangePct, "%")})
                  </dd>
                </>
              )}
              {numbers.mismatch !== null && (
                <>
                  <dt className="text-muted">Stars and text disagree</dt>
                  <dd>{formatCount(numbers.mismatch)}</dd>
                </>
              )}
              {numbers.corrections !== null && (
                <>
                  <dt className="text-muted">Corrections that week</dt>
                  <dd>{formatCount(numbers.corrections)}</dd>
                </>
              )}
            </dl>
            {numbers.baselineWeeks !== null && (
              <p className="mt-3 text-xs text-muted">
                Changes compare with the average of the {numbers.baselineWeeks}{" "}
                week
                {numbers.baselineWeeks === 1 ? "" : "s"} before.
              </p>
            )}
          </Card>
          {numbers.sentiment.length > 0 && (
            <Card title="Sentiment">
              <table className="w-full text-left text-sm tabular-nums">
                <thead className="text-xs text-muted">
                  <tr>
                    <th scope="col" className="py-1 font-medium">
                      Sentiment
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      Items
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      Share
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      Change
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {numbers.sentiment.map((s) => (
                    <tr key={s.name} className="border-t border-line">
                      <th scope="row" className="py-1 font-normal capitalize">
                        {s.name}
                      </th>
                      <td className="py-1">{formatCount(s.count)}</td>
                      <td className="py-1">{formatShare(s.share)}</td>
                      <td className="py-1">
                        {formatChange(s.changePoints, " points")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          {numbers.topics.length > 0 && (
            <Card title="Topics">
              <table className="w-full text-left text-sm tabular-nums">
                <thead className="text-xs text-muted">
                  <tr>
                    <th scope="col" className="py-1 font-medium">
                      Topic
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      Items
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      Change
                    </th>
                    <th scope="col" className="py-1 font-medium">
                      Negative
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {numbers.topics.map((t) => (
                    <tr key={t.code} className="border-t border-line">
                      <th scope="row" className="py-1 font-normal">
                        {t.label}
                      </th>
                      <td className="py-1">{formatCount(t.count)}</td>
                      <td className="py-1">{formatChange(t.changePct, "%")}</td>
                      <td className="py-1">{formatShare(t.negativeShare)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
