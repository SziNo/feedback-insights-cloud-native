import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, toQuery } from "../api/client";
import type { Digest, FeedbackPage, Stats } from "../api/types";
import { apiFilterValues, type FeedbackFilters } from "../feedback/filters";

export function useStats(filters: FeedbackFilters) {
  const query = toQuery(apiFilterValues(filters));
  return useQuery({
    queryKey: ["stats", query],
    queryFn: ({ signal }) => api<Stats>(`/stats${query}`, { signal }),
    // The charts keep their last picture while new numbers load: no jump.
    placeholderData: keepPreviousData,
  });
}

export const URGENT_COUNT = 5;

/** The newest high-urgency items no person has looked at, within the filters. */
export function urgentFilters(filters: FeedbackFilters): FeedbackFilters {
  return { ...filters, urgency: ["high"], humanReviewed: false };
}

export function useUrgent(filters: FeedbackFilters) {
  const query = toQuery({
    ...apiFilterValues(urgentFilters(filters)),
    sort: "-receivedAt",
    pageSize: URGENT_COUNT,
  });
  return useQuery({
    queryKey: ["feedback", "list", query],
    queryFn: ({ signal }) => api<FeedbackPage>(`/feedback${query}`, { signal }),
    placeholderData: keepPreviousData,
  });
}

export function useDigests(limit: number) {
  return useQuery({
    queryKey: ["digests", limit],
    queryFn: ({ signal }) =>
      api<Digest[]>(`/digests?limit=${String(limit)}`, { signal }),
  });
}
