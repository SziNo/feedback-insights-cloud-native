/**
 * The session as the frontend sees it: the ["me"] query is the one source of
 * truth for who is logged in. null means "not logged in".
 */
import { useQuery, type QueryClient } from "@tanstack/react-query";
import { api, ApiError, configureClient, setCsrfToken } from "../api/client";
import type { SessionOut } from "../api/types";

export const SESSION_KEY = ["me"] as const;

export async function fetchSession(): Promise<SessionOut | null> {
  try {
    const session = await api<SessionOut>("/auth/me");
    setCsrfToken(session.csrfToken);
    return session;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      setCsrfToken(null);
      return null;
    }
    throw error;
  }
}

export function useSession() {
  return useQuery({
    queryKey: SESSION_KEY,
    queryFn: fetchSession,
    // Changed only by a login, a logout, a password change, or an API answer
    // that says the session ended: never refetched on a timer.
    staleTime: Infinity,
    retry: false,
  });
}

/** Stores a session a login or a password change returned. */
export function storeSession(
  queryClient: QueryClient,
  session: SessionOut,
): void {
  setCsrfToken(session.csrfToken);
  queryClient.setQueryData(SESSION_KEY, session);
}

/** Forgets the session and every piece of data read with it. */
export function clearSession(queryClient: QueryClient): void {
  setCsrfToken(null);
  queryClient.removeQueries({
    predicate: (q) => q.queryKey[0] !== SESSION_KEY[0],
  });
  queryClient.setQueryData(SESSION_KEY, null);
}

/** Connects the API client's session events to the query cache. */
export function connectClient(queryClient: QueryClient): void {
  configureClient({
    // RequireAuth sees null and sends the user to the login page.
    onUnauthenticated: () => {
      clearSession(queryClient);
    },
    // The session now says mustChangePassword; RequireAuth redirects.
    onPasswordChangeRequired: () => {
      void queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    },
    refreshCsrfToken: async () => {
      const session = await queryClient.query({
        queryKey: SESSION_KEY,
        queryFn: fetchSession,
        staleTime: 0,
      });
      return session?.csrfToken ?? null;
    },
  });
}

/**
 * Where to go after the login: only a path of this app. "//evil.example" or
 * "/\evil.example" would be read by the browser as another site.
 */
export function safeNext(next: string | null): string {
  if (!next?.startsWith("/") || next.startsWith("//") || next.startsWith("/\\"))
    return "/";
  return next;
}
