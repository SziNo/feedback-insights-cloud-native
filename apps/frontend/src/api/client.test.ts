import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { server } from "../test/server";
import {
  api,
  ApiError,
  configureClient,
  setCsrfToken,
  toQuery,
} from "./client";

function errorBody(code: string, message = "msg", requestId = "req-1") {
  return { error: { code, message, requestId } };
}

describe("toQuery", () => {
  it("repeats list keys and skips empty values", () => {
    expect(
      toQuery({
        channel: ["email", "chat"],
        q: "",
        page: 2,
        mismatch: false,
        to: undefined,
      }),
    ).toBe("?channel=email&channel=chat&page=2&mismatch=false");
  });

  it("is empty for no values", () => {
    expect(toQuery({ q: null })).toBe("");
  });
});

describe("api", () => {
  it("sends the CSRF token on a change, not on a read", async () => {
    const seen: (string | null)[] = [];
    server.use(
      http.get("/api/thing", ({ request }) => {
        seen.push(request.headers.get("X-CSRF-Token"));
        return HttpResponse.json({ ok: true });
      }),
      http.post("/api/thing", ({ request }) => {
        seen.push(request.headers.get("X-CSRF-Token"));
        return HttpResponse.json({ ok: true });
      }),
    );
    setCsrfToken("token-1");
    await api("/thing");
    await api("/thing", { method: "POST", json: {} });
    expect(seen).toEqual([null, "token-1"]);
  });

  it("sends JSON with its content type", async () => {
    let received: unknown;
    let type: string | null = null;
    server.use(
      http.put("/api/thing", async ({ request }) => {
        type = request.headers.get("Content-Type");
        received = await request.json();
        return HttpResponse.json({});
      }),
    );
    await api("/thing", { method: "PUT", json: { a: 1 } });
    expect(type).toBe("application/json");
    expect(received).toEqual({ a: 1 });
  });

  it("turns the error format into an ApiError", async () => {
    server.use(
      http.get("/api/thing", () =>
        HttpResponse.json(errorBody("not_found", "No such thing.", "req-9"), {
          status: 404,
        }),
      ),
    );
    const error = await api("/thing").catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({
      status: 404,
      code: "not_found",
      message: "No such thing.",
      requestId: "req-9",
    });
  });

  it("reads Retry-After from a 429", async () => {
    server.use(
      http.post("/api/thing", () =>
        HttpResponse.json(errorBody("too_many_attempts"), {
          status: 429,
          headers: { "Retry-After": "120" },
        }),
      ),
    );
    const error = await api("/thing", { method: "POST" }).catch(
      (e: unknown) => e,
    );
    expect(error).toMatchObject({ code: "too_many_attempts", retryAfter: 120 });
  });

  it("survives an error that is not our JSON", async () => {
    server.use(
      http.get(
        "/api/thing",
        () => new HttpResponse("<html>Bad gateway</html>", { status: 502 }),
      ),
    );
    const error = await api("/thing").catch((e: unknown) => e);
    expect(error).toMatchObject({ status: 502, code: "http_error" });
  });

  it("returns undefined for 204", async () => {
    server.use(
      http.post("/api/thing", () => new HttpResponse(null, { status: 204 })),
    );
    await expect(api("/thing", { method: "POST" })).resolves.toBeUndefined();
  });

  it("calls onUnauthenticated for an ended session", async () => {
    const onUnauthenticated = vi.fn();
    configureClient({
      onUnauthenticated,
      onPasswordChangeRequired: vi.fn(),
      refreshCsrfToken: vi.fn(),
    });
    server.use(
      http.get("/api/thing", () =>
        HttpResponse.json(errorBody("not_authenticated"), { status: 401 }),
      ),
    );
    await expect(api("/thing")).rejects.toThrow(ApiError);
    expect(onUnauthenticated).toHaveBeenCalledOnce();
  });

  it("does not treat wrong credentials as an ended session", async () => {
    const onUnauthenticated = vi.fn();
    configureClient({
      onUnauthenticated,
      onPasswordChangeRequired: vi.fn(),
      refreshCsrfToken: vi.fn(),
    });
    server.use(
      http.post("/api/auth/login", () =>
        HttpResponse.json(errorBody("invalid_credentials"), { status: 401 }),
      ),
    );
    await expect(
      api("/auth/login", { method: "POST", json: {} }),
    ).rejects.toThrow();
    expect(onUnauthenticated).not.toHaveBeenCalled();
  });

  it("calls onPasswordChangeRequired for a temporary password", async () => {
    const onPasswordChangeRequired = vi.fn();
    configureClient({
      onUnauthenticated: vi.fn(),
      onPasswordChangeRequired,
      refreshCsrfToken: vi.fn(),
    });
    server.use(
      http.get("/api/thing", () =>
        HttpResponse.json(errorBody("password_change_required"), {
          status: 403,
        }),
      ),
    );
    await expect(api("/thing")).rejects.toThrow();
    expect(onPasswordChangeRequired).toHaveBeenCalledOnce();
  });

  it("refreshes a stale CSRF token and retries exactly once", async () => {
    const tokens: (string | null)[] = [];
    server.use(
      http.post("/api/thing", ({ request }) => {
        const token = request.headers.get("X-CSRF-Token");
        tokens.push(token);
        return token === "fresh"
          ? HttpResponse.json({ done: true })
          : HttpResponse.json(errorBody("csrf_failed"), { status: 403 });
      }),
    );
    const refresh = vi.fn(() => Promise.resolve("fresh"));
    configureClient({
      onUnauthenticated: vi.fn(),
      onPasswordChangeRequired: vi.fn(),
      refreshCsrfToken: refresh,
    });
    setCsrfToken("stale");
    await expect(api("/thing", { method: "POST" })).resolves.toEqual({
      done: true,
    });
    expect(tokens).toEqual(["stale", "fresh"]);
    expect(refresh).toHaveBeenCalledOnce();
  });

  it("gives up after one retry if the token is still refused", async () => {
    let calls = 0;
    server.use(
      http.post("/api/thing", () => {
        calls += 1;
        return HttpResponse.json(errorBody("csrf_failed"), { status: 403 });
      }),
    );
    configureClient({
      onUnauthenticated: vi.fn(),
      onPasswordChangeRequired: vi.fn(),
      refreshCsrfToken: () => Promise.resolve("still-wrong"),
    });
    await expect(api("/thing", { method: "POST" })).rejects.toMatchObject({
      code: "csrf_failed",
    });
    expect(calls).toBe(2);
  });
});
