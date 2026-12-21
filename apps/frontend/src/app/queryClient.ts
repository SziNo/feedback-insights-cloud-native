import { QueryClient } from "@tanstack/react-query";
import { ApiError } from "../api/client";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        // A 4xx will not change on a retry (not found, forbidden, bad filter);
        // a network error or a 5xx might, once.
        retry: (failures, error) =>
          !(error instanceof ApiError && error.status < 500) && failures < 1,
        staleTime: 30_000,
        refetchOnWindowFocus: false,
      },
      mutations: { retry: false },
    },
  });
}
