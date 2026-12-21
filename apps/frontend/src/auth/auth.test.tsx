import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import {
  apiError,
  dashboard,
  loggedIn,
  loggedOut,
  page,
  session,
  TOPICS,
} from "../test/fixtures";
import { renderApp } from "../test/render";
import { server } from "../test/server";
import { safeNext } from "./session";

describe("safeNext", () => {
  it.each([
    [null, "/"],
    ["", "/"],
    ["https://evil.example", "/"],
    ["//evil.example", "/"],
    ["/\\evil.example", "/"],
    ["/feedback?channel=email", "/feedback?channel=email"],
  ])("%s -> %s", (next, expected) => {
    expect(safeNext(next)).toBe(expected);
  });
});

describe("login", () => {
  it("sends a logged-out visitor to the login, then back where they wanted to go", async () => {
    let loggedInNow = false;
    let sent: unknown;
    server.use(
      http.get("/api/auth/me", () =>
        loggedInNow
          ? HttpResponse.json(session())
          : apiError(401, "not_authenticated", "Please log in."),
      ),
      http.post("/api/auth/login", async ({ request }) => {
        sent = await request.json();
        loggedInNow = true;
        return HttpResponse.json(session());
      }),
      http.get("/api/topics", () => HttpResponse.json(TOPICS)),
      http.get("/api/products", () => HttpResponse.json([])),
      http.get("/api/feedback", () => HttpResponse.json(page([]))),
    );
    const { user, router } = renderApp("/feedback?channel=chat");

    await screen.findByRole("heading", { name: "Feedback Insights" });
    expect(router.state.location.pathname).toBe("/login");

    await user.type(screen.getByLabelText("Username"), "my-user");
    await user.type(screen.getByLabelText("Password"), "a-long-password");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    await screen.findByRole("heading", { name: "Feedback" });
    expect(router.state.location.pathname + router.state.location.search).toBe(
      "/feedback?channel=chat",
    );
    expect(sent).toEqual({ username: "my-user", password: "a-long-password" });
  });

  it("shows the backend's message for wrong credentials", async () => {
    server.use(
      ...loggedOut(),
      http.post("/api/auth/login", () =>
        apiError(401, "invalid_credentials", "Invalid username or password."),
      ),
    );
    const { user } = renderApp("/login");
    await user.type(await screen.findByLabelText("Username"), "my-user");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid username or password.",
    );
  });

  it("says how long to wait after too many attempts", async () => {
    server.use(
      ...loggedOut(),
      http.post("/api/auth/login", () =>
        apiError(429, "too_many_attempts", "Too many.", {
          "Retry-After": "900",
        }),
      ),
    );
    const { user } = renderApp("/login");
    await user.type(await screen.findByLabelText("Username"), "my-user");
    await user.type(screen.getByLabelText("Password"), "x");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "try again in 15 minutes",
    );
  });
});

describe("a temporary password", () => {
  it("must be changed before anything else", async () => {
    let sent: unknown;
    server.use(
      ...loggedIn(session({ mustChangePassword: true })),
      http.post("/api/auth/password", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(
          session({ mustChangePassword: false }, "csrf-2"),
        );
      }),
      ...dashboard(),
    );
    const { user, router } = renderApp("/feedback");

    await screen.findByRole("heading", { name: "Change password" });
    expect(router.state.location.pathname).toBe("/password");
    // No way around it: the navigation is hidden.
    expect(
      screen.queryByRole("navigation", { name: "Main" }),
    ).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Current password"), "temporary-1");
    await user.type(screen.getByLabelText("New password"), "my-own-password");
    await user.type(
      screen.getByLabelText("New password again"),
      "my-own-passwor",
    );
    expect(
      screen.getByText("The two new passwords differ."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Change password" }),
    ).toBeDisabled();

    await user.type(screen.getByLabelText("New password again"), "d");
    await user.click(screen.getByRole("button", { name: "Change password" }));

    // Then the start page, the dashboard.
    await screen.findByRole("heading", { name: "Dashboard" });
    expect(sent).toEqual({
      currentPassword: "temporary-1",
      newPassword: "my-own-password",
    });
  });

  it("shows the backend's policy message", async () => {
    server.use(
      ...loggedIn(session({ mustChangePassword: true })),
      http.post("/api/auth/password", () =>
        apiError(422, "password_policy", "Use at least 12 characters."),
      ),
    );
    const { user } = renderApp("/password");
    await user.type(
      await screen.findByLabelText("Current password"),
      "temporary-1",
    );
    await user.type(screen.getByLabelText("New password"), "short");
    await user.type(screen.getByLabelText("New password again"), "short");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Use at least 12 characters.",
    );
  });
});

describe("the session", () => {
  it("logs out and forgets the user", async () => {
    let loggedOutNow = false;
    server.use(
      ...loggedIn(),
      http.get("/api/feedback", () => HttpResponse.json(page([]))),
      http.post("/api/auth/logout", ({ request }) => {
        // A change, so the CSRF token must be there.
        expect(request.headers.get("X-CSRF-Token")).toBe("csrf-1");
        loggedOutNow = true;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const { user, router } = renderApp("/feedback");
    await user.click(await screen.findByRole("button", { name: "Log out" }));
    await screen.findByRole("button", { name: "Sign in" });
    expect(loggedOutNow).toBe(true);
    expect(router.state.location.pathname).toBe("/login");
  });

  it("goes to the login when the session ends while the user works", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/feedback", () =>
        apiError(401, "not_authenticated", "Please log in."),
      ),
    );
    const { router } = renderApp("/feedback");
    await screen.findByRole("button", { name: "Sign in" });
    await waitFor(() => {
      expect(router.state.location.pathname).toBe("/login");
    });
  });
});
