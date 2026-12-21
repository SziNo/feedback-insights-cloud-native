import { useCallback } from "react";
import { useLocation, useSearchParams } from "react-router";
import { ApiError } from "../api/client";
import { SORT_KEYS, SORT_LABELS } from "../api/vocabulary";
import { Alert } from "../ui/Alert";
import { buttonClass } from "../ui/Button";
import { formatCount } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { Select } from "../ui/Select";
import { FeedbackRow } from "./FeedbackRow";
import { FilterPanel } from "./FilterPanel";
import {
  apiQuery,
  filtersToParams,
  PAGE_SIZE,
  parseFilters,
  type FeedbackFilters,
} from "./filters";
import { Pagination } from "./Pagination";
import { useFeedbackList } from "./queries";
import { SearchBox } from "./SearchBox";

/**
 * The list. The mismatch view is the same page with one filter fixed: the
 * stars and the AI's sentiment disagree (4-5 stars with a negative text, or
 * 1-2 stars with a positive one).
 */
export function FeedbackListPage({
  view = "all",
}: {
  view?: "all" | "mismatch";
}) {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const mismatchView = view === "mismatch";
  const filters = {
    ...parseFilters(params),
    ...(mismatchView ? { mismatch: true } : {}),
  };
  const list = useFeedbackList(filters);

  // Any change but paging starts again at page 1: page 7 of the old filter
  // may not exist in the new one.
  const change = useCallback(
    (patch: Partial<FeedbackFilters>) => {
      setParams((current) => {
        const next = { ...parseFilters(current), page: 1, ...patch };
        // The view fixes it; the address need not say it again.
        return filtersToParams(
          mismatchView ? { ...next, mismatch: false } : next,
        );
      });
    },
    [setParams, mismatchView],
  );
  const search = useCallback(
    (q: string) => {
      change(
        q.trim()
          ? { q }
          : {
              q: "",
              sort: filters.sort === "relevance" ? "-receivedAt" : filters.sort,
            },
      );
    },
    [change, filters.sort],
  );

  const sortOptions = SORT_KEYS.filter(
    (key) => key !== "relevance" || filters.q.trim(),
  ).map((key) => ({ value: key, label: SORT_LABELS[key] }));
  const hrefFor = (page: number) =>
    `?${filtersToParams({ ...filters, mismatch: !mismatchView && filters.mismatch, page }).toString()}`;
  const exportHref = `/api/feedback/export.csv${apiQuery(filters, false)}`;

  return (
    <div>
      <PageHeader
        title={mismatchView ? "Stars and text disagree" : "Feedback"}
        description={
          <>
            {mismatchView &&
              "4 or 5 stars with a negative text, or 1 or 2 stars with a positive one: the AI may be wrong, or the customer chose the stars carelessly. "}
            {list.data
              ? `${formatCount(list.data.total)} item${list.data.total === 1 ? "" : "s"} match.`
              : !mismatchView && "Every imported item, with the AI's tags."}
          </>
        }
        actions={
          // A plain link: a GET with the session cookie, so the browser
          // downloads the file itself, however large.
          <a href={exportHref} className={buttonClass("secondary")} download>
            Export CSV
          </a>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[16rem_1fr]">
        <FilterPanel
          filters={filters}
          onChange={change}
          fixedMismatch={mismatchView}
        />
        <div className="min-w-0">
          <div className="mb-4 flex flex-wrap items-end gap-3">
            <SearchBox value={filters.q} onSearch={search} />
            <Select
              label="Order"
              className="mb-5 w-48"
              options={sortOptions}
              value={filters.sort}
              onChange={(e) => {
                change({ sort: e.target.value as FeedbackFilters["sort"] });
              }}
            />
          </div>
          {list.isPending && <Loading />}
          {list.isError && (
            <Alert tone="error">
              {list.error instanceof ApiError
                ? list.error.message
                : "The list could not be loaded."}
            </Alert>
          )}
          {list.data?.items.length === 0 && (
            <Alert>No feedback matches these filters.</Alert>
          )}
          {list.data && list.data.items.length > 0 && (
            <>
              <ol
                aria-label="Feedback items"
                aria-busy={list.isFetching}
                className="space-y-3"
              >
                {list.data.items.map((item) => (
                  <FeedbackRow
                    key={item.id}
                    item={item}
                    listSearch={location.search}
                    showMismatch={mismatchView}
                  />
                ))}
              </ol>
              <Pagination
                page={filters.page}
                pageSize={PAGE_SIZE}
                total={list.data.total}
                hrefFor={hrefFor}
              />
            </>
          )}
        </div>
      </div>
    </div>
  );
}
