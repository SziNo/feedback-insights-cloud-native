import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { api, ApiError } from "../api/client";
import type { Digest } from "../api/types";
import { longDay } from "../dashboard/chart";
import { Alert } from "../ui/Alert";
import { formatCount } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

/** Two years of weeks: as many as the API gives in one call. */
const WEEKS = 104;

export function DigestsPage() {
  const digests = useQuery({
    queryKey: ["digests", WEEKS],
    queryFn: ({ signal }) =>
      api<Digest[]>(`/digests?limit=${String(WEEKS)}`, { signal }),
  });

  return (
    <div>
      <PageHeader
        title="Weekly digests"
        description="One summary a week, Monday to Sunday (UTC), compared with the four weeks before."
      />
      {digests.isPending && <Loading />}
      {digests.isError && (
        <Alert tone="error">
          {digests.error instanceof ApiError
            ? digests.error.message
            : "The digests could not be loaded."}
        </Alert>
      )}
      {digests.data?.length === 0 && (
        <Alert>
          No digest yet. The <code>digest</code> command writes them, once a
          week on the platform; locally:{" "}
          <code>docker compose run --rm api digest</code>.
        </Alert>
      )}
      {digests.data && digests.data.length > 0 && (
        <table className="w-full rounded-lg border border-line bg-surface text-left text-sm tabular-nums">
          <caption className="sr-only">
            The weekly digests, newest first
          </caption>
          <thead className="text-xs text-muted">
            <tr>
              <th scope="col" className="px-4 py-2 font-medium">
                Week
              </th>
              <th scope="col" className="px-4 py-2 font-medium">
                Items
              </th>
              <th scope="col" className="px-4 py-2 font-medium">
                Tagged
              </th>
            </tr>
          </thead>
          <tbody>
            {digests.data.map((d) => (
              <tr key={d.weekStart} className="border-t border-line">
                <th scope="row" className="px-4 py-2 font-normal">
                  <Link
                    to={`/digests/${d.weekStart}`}
                    className="text-accent hover:text-accent-strong"
                  >
                    Week of {longDay(d.weekStart)}
                  </Link>
                </th>
                <td className="px-4 py-2">{formatCount(d.itemCount)}</td>
                <td className="px-4 py-2">{formatCount(d.taggedCount)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
