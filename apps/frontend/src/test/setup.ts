import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach } from "vitest";
import { configureClient, setCsrfToken } from "../api/client";
import { MAX_REQUESTS_PER_TEST } from "./limits";
import { server } from "./server";

let requests = 0;

// jsdom has no <dialog> methods. These do the part the tests rely on: the
// open attribute and the close event (focus trapping is the browser's job).
if (typeof HTMLDialogElement.prototype.showModal !== "function") {
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close() {
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}

// An unmocked request is a test bug: fail loudly instead of reaching a network.
beforeAll(() => {
  server.listen({ onUnhandledFrame: "error" });
  // MSW answers within the same turn of the event loop, so a request loop
  // never lets a timer run, and Vitest's testTimeout cannot fire: in A8a such a
  // loop hung the run until it was killed. Counting the requests here, after
  // MSW has patched fetch, ends the loop with an error and the test fails.
  const mockedFetch = globalThis.fetch;
  globalThis.fetch = (input, init) => {
    requests += 1;
    if (requests > MAX_REQUESTS_PER_TEST) {
      return Promise.reject(
        new Error(
          `More than ${String(MAX_REQUESTS_PER_TEST)} requests in one test: a request loop?`,
        ),
      );
    }
    // Vitest cannot read a jsdom Blob (a chosen file) as a fetch body, which
    // a browser can; the bytes are handed over instead. Tests only: the app
    // sends the File itself, so the browser streams it from disk.
    const body = init?.body;
    if (body instanceof Blob) {
      return body
        .arrayBuffer()
        .then((bytes) => mockedFetch(input, { ...init, body: bytes }));
    }
    return mockedFetch(input, init);
  };
});
beforeEach(() => {
  requests = 0;
});
afterEach(() => {
  cleanup();
  server.resetHandlers();
  setCsrfToken(null);
  // The client's hooks are module state: one test's spies must not leak over.
  configureClient({
    onUnauthenticated: () => undefined,
    onPasswordChangeRequired: () => undefined,
    refreshCsrfToken: () => Promise.resolve(null),
  });
});
afterAll(() => {
  server.close();
});
