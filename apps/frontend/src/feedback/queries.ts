import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../api/client";
import type {
  Correction,
  FeedbackDetail,
  FeedbackPage,
  TagsIn,
  TagVersion,
  Topic,
  TopicCode,
} from "../api/types";
import { apiQuery, type FeedbackFilters } from "./filters";

export const feedbackKeys = {
  all: ["feedback"] as const,
  list: (query: string) => ["feedback", "list", query] as const,
  item: (id: number) => ["feedback", "item", id] as const,
  corrections: (id: number) => ["feedback", "corrections", id] as const,
};

export function useFeedbackList(filters: FeedbackFilters) {
  const query = apiQuery(filters);
  return useQuery({
    queryKey: feedbackKeys.list(query),
    queryFn: ({ signal }) => api<FeedbackPage>(`/feedback${query}`, { signal }),
    // The old page stays on screen while the next one loads: no flicker.
    placeholderData: keepPreviousData,
  });
}

export function useFeedbackItem(id: number) {
  return useQuery({
    queryKey: feedbackKeys.item(id),
    queryFn: ({ signal }) => api<FeedbackDetail>(`/feedback/${id}`, { signal }),
  });
}

export function useCorrections(id: number) {
  return useQuery({
    queryKey: feedbackKeys.corrections(id),
    queryFn: ({ signal }) =>
      api<Correction[]>(`/feedback/${id}/corrections`, { signal }),
  });
}

export function useCorrectTags(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (tags: TagsIn) =>
      api<FeedbackDetail>(`/feedback/${id}/tags`, {
        method: "PUT",
        json: tags,
      }),
    onSuccess: (item) => {
      // The answer is the item as stored: no second request for it.
      queryClient.setQueryData(feedbackKeys.item(id), item);
      void queryClient.invalidateQueries({
        queryKey: feedbackKeys.corrections(id),
      });
      void queryClient.invalidateQueries({ queryKey: ["feedback", "list"] });
    },
  });
}

/** The fixed topic list, with the labels people read. Never changes at run time. */
export function useTopics() {
  return useQuery({
    queryKey: ["topics"],
    queryFn: () => api<Topic[]>("/topics"),
    staleTime: Infinity,
  });
}

export function useTopicLabels(): (code: TopicCode) => string {
  const topics = useTopics();
  const labels = new Map(topics.data?.map((t) => [t.code, t.label]));
  return (code) => labels.get(code) ?? code;
}

export function useProducts() {
  return useQuery({
    queryKey: ["products"],
    queryFn: () => api<string[]>("/products"),
    staleTime: 5 * 60_000,
  });
}

/**
 * Which model and prompt versions tagged the items. Here, not with the admin
 * queries, because the dashboard shows it to analysts too.
 */
export function useTagVersions() {
  return useQuery({
    queryKey: ["tag-versions"],
    queryFn: ({ signal }) => api<TagVersion[]>("/tag-versions", { signal }),
  });
}
