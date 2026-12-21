/**
 * The one place that talks to the backend.
 *
 * - Relative /api paths: the same origin through Vite's proxy, the gateway and
 *   CloudFront, so the session cookie (HttpOnly, path /api) is sent by the
 *   browser and never touched by this code.
 * - The CSRF token is kept in memory only (localStorage would be readable by
 *   any injected script); a reloaded page gets it back from /api/auth/me.
 * - Every error becomes an ApiError with the backend's code, so a page can
 *   react to "csrf_failed" differently from "forbidden".
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  /** Seconds, from a 429's Retry-After header. */
  readonly retryAfter: number | null;

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string | null = null,
    retryAfter: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.retryAfter = retryAfter;
  }
}

export interface ClientHooks {
  /** The session ended (expired, logged out elsewhere, user disabled). */
  onUnauthenticated: () => void;
  /** The user still has a temporary password. */
  onPasswordChangeRequired: () => void;
  /** Reads the session again and returns its CSRF token (null: logged out). */
  refreshCsrfToken: () => Promise<string | null>;
}

const noHooks: ClientHooks = {
  onUnauthenticated: () => undefined,
  onPasswordChangeRequired: () => undefined,
  refreshCsrfToken: () => Promise.resolve(null),
};

let csrfToken: string | null = null;
let hooks: ClientHooks = noHooks;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function configureClient(next: ClientHooks): void {
  hooks = next;
}

export type QueryValue = string | number | boolean | null | undefined;

/** Repeated keys for lists (channel=email&channel=chat), as FastAPI reads them. */
export function toQuery(
  params: Record<string, QueryValue | readonly QueryValue[]>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    const values: readonly QueryValue[] = Array.isArray(value)
      ? value
      : [value as QueryValue];
    for (const v of values) {
      if (v !== null && v !== undefined && v !== "")
        search.append(key, String(v));
    }
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  /** Sent as JSON. */
  json?: unknown;
  /** Sent as it is, e.g. a CSV file, with its own content type. */
  body?: Blob | string;
  contentType?: string;
  signal?: AbortSignal | undefined;
}

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

async function toApiError(response: Response): Promise<ApiError> {
  const retryAfter = Number(response.headers.get("Retry-After")) || null;
  try {
    const data = (await response.json()) as {
      error?: { code?: string; message?: string; requestId?: string | null };
    };
    if (data.error?.code) {
      return new ApiError(
        response.status,
        data.error.code,
        data.error.message ?? response.statusText,
        data.error.requestId ?? null,
        retryAfter,
      );
    }
  } catch {
    // Not our JSON (e.g. a proxy's HTML error page): fall through.
  }
  return new ApiError(
    response.status,
    "http_error",
    `The server answered ${response.status} ${response.statusText}.`.trim(),
    null,
    retryAfter,
  );
}

async function send(path: string, options: RequestOptions): Promise<Response> {
  const method = options.method ?? "GET";
  const headers = new Headers({ Accept: "application/json" });
  let body: BodyInit | undefined;
  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.json);
  } else if (options.body !== undefined) {
    if (options.contentType) headers.set("Content-Type", options.contentType);
    body = options.body;
  }
  if (!SAFE_METHODS.has(method) && csrfToken)
    headers.set("X-CSRF-Token", csrfToken);
  return fetch(`/api${path}`, {
    method,
    headers,
    body: body ?? null,
    credentials: "same-origin",
    signal: options.signal ?? null,
  });
}

/** Calls the API and returns its JSON (undefined for 204). Throws ApiError. */
export async function api<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  let response = await send(path, options);
  let error = response.ok ? null : await toApiError(response);

  // The token may be stale: the password was changed in another tab, which
  // starts a new session. Read the session again and retry exactly once.
  if (error?.code === "csrf_failed") {
    const token = await hooks.refreshCsrfToken();
    if (token) {
      setCsrfToken(token);
      response = await send(path, options);
      error = response.ok ? null : await toApiError(response);
    }
  }

  if (error) {
    if (error.code === "not_authenticated") hooks.onUnauthenticated();
    if (error.code === "password_change_required")
      hooks.onPasswordChangeRequired();
    throw error;
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
