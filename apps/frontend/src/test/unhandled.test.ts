import { expect, it } from "vitest";
import { api } from "../api/client";

// The safety net of every other test: a request no handler answers must fail,
// not reach a network or hang.
it("fails a request that no handler answers", async () => {
  await expect(api("/nobody-mocks-this")).rejects.toThrow();
});
