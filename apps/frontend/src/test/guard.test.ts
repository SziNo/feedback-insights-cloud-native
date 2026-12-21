import { http, HttpResponse } from "msw";
import { expect, it } from "vitest";
import { api } from "../api/client";
import { server } from "./server";
import { MAX_REQUESTS_PER_TEST } from "./limits";

// The safety net against a request loop (see setup.ts): past the limit a
// request fails instead of letting the loop run forever.
it("fails the requests of a test past the limit", async () => {
  server.use(http.get("/api/ping", () => HttpResponse.json({ ok: true })));
  for (let i = 0; i < MAX_REQUESTS_PER_TEST; i += 1) {
    await api("/ping");
  }
  await expect(api("/ping")).rejects.toThrow(/request loop/);
});

it("starts counting again in every test", async () => {
  server.use(http.get("/api/ping", () => HttpResponse.json({ ok: true })));
  await expect(api("/ping")).resolves.toEqual({ ok: true });
});
