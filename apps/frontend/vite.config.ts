/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // The browser talks to one origin, as it will through the gateway (A9) and
    // CloudFront later: the session cookie (path /api, SameSite=Lax) and the
    // relative /api paths then work unchanged. The api runs in compose.
    proxy: {
      "/api": "http://127.0.0.1:8080",
    },
  },
  build: {
    // Source maps help a reviewer read a stack trace; the code is public anyway.
    sourcemap: true,
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // Each test file starts with fresh mocks: no request handler leaks over.
    restoreMocks: true,
    // Written out, not left to defaults that a Vitest upgrade may change.
    // Every test here finishes in well under a second.
    testTimeout: 5_000,
    hookTimeout: 5_000,
    teardownTimeout: 5_000,
    // Vitest 5's default: each test file in a child process, which the main
    // process can kill at the end. It did not stop A8a's hang alone (the
    // loop never yielded, so no timeout fired); the request limit in
    // src/test/setup.ts does, and the CI step's own time limit is the last stop.
    pool: "forks",
  },
});
