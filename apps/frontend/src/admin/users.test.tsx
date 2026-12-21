import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { User } from "../api/types";
import {
  apiError,
  loggedIn,
  session,
  user as makeUser,
} from "../test/fixtures";
import { renderApp } from "../test/render";
import { server } from "../test/server";

const ME = makeUser({ id: 1, username: "my-user", role: "admin" });
const ANNA = makeUser({ id: 2, username: "anna", role: "analyst" });

interface Sent {
  method: string;
  path: string;
  body: unknown;
}

function usersServer() {
  const sent: Sent[] = [];
  let users: User[] = [ME, ANNA];
  const record = async (request: Request) => {
    const body: unknown = await request.json().catch(() => null);
    sent.push({
      method: request.method,
      path: new URL(request.url).pathname,
      body,
    });
    return body as Record<string, unknown>;
  };
  server.use(
    ...loggedIn(session({ id: 1, username: "my-user", role: "admin" })),
    http.get("/api/users", () => HttpResponse.json(users)),
    http.post("/api/users", async ({ request }) => {
      const body = await record(request);
      const created = makeUser({
        id: 3,
        username: String(body.username),
        role: body.role as User["role"],
        mustChangePassword: true,
      });
      users = [...users, created];
      return HttpResponse.json(created, { status: 201 });
    }),
    http.patch("/api/users/2", async ({ request }) => {
      const body = await record(request);
      users = users.map((u) => (u.id === 2 ? { ...u, ...body } : u));
      return HttpResponse.json(users.find((u) => u.id === 2));
    }),
    http.post("/api/users/2/password", async ({ request }) => {
      await record(request);
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return sent;
}

function row(name: string) {
  return screen.getByRole("row", { name: new RegExp(`^${name}`) });
}

describe("the user management", () => {
  it("lists the users with their role, and never offers to demote or disable yourself", async () => {
    usersServer();
    renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    expect(within(row("anna")).getByTitle("Role: analyst")).toBeInTheDocument();
    expect(
      within(row("anna")).getByRole("button", { name: "Disable anna" }),
    ).toBeInTheDocument();
    const mine = row("my-user");
    expect(within(mine).getByText("(you)")).toBeInTheDocument();
    expect(within(mine).queryByRole("button", { name: /Disable/ })).toBeNull();
    expect(within(mine).queryByRole("button", { name: /role/ })).toBeNull();
  });

  it("creates a user with a temporary password", async () => {
    const sent = usersServer();
    const { user } = renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    await user.type(screen.getByLabelText("Username"), "bela");
    await user.selectOptions(screen.getByLabelText("Role"), "admin");
    await user.type(
      screen.getByLabelText("Temporary password"),
      "a-long-temporary-one",
    );
    await user.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByText(/bela can log in now/)).toBeInTheDocument();
    expect(sent).toEqual([
      {
        method: "POST",
        path: "/api/users",
        body: {
          username: "bela",
          role: "admin",
          temporaryPassword: "a-long-temporary-one",
        },
      },
    ]);
    expect(
      await screen.findByRole("row", { name: /^bela/ }),
    ).toBeInTheDocument();
  });

  it("shows the server's password policy message", async () => {
    usersServer();
    server.use(
      http.post("/api/users", () =>
        apiError(
          422,
          "password_policy",
          "The password needs at least 12 characters.",
        ),
      ),
    );
    const { user } = renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    await user.type(screen.getByLabelText("Username"), "bela");
    await user.type(screen.getByLabelText("Temporary password"), "short");
    await user.click(screen.getByRole("button", { name: "Create" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The password needs at least 12 characters.",
    );
  });

  it("disables a user only after the question", async () => {
    const sent = usersServer();
    const { user } = renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    await user.click(screen.getByRole("button", { name: "Disable anna" }));
    const dialog = screen.getByRole("dialog", { name: "Disable anna?" });
    expect(sent).toEqual([]);
    await user.click(within(dialog).getByRole("button", { name: "Disable" }));
    expect(await screen.findByText("anna is disabled.")).toBeInTheDocument();
    expect(sent).toEqual([
      { method: "PATCH", path: "/api/users/2", body: { isActive: false } },
    ]);
    expect(
      await within(row("anna")).findByText("Disabled"),
    ).toBeInTheDocument();
  });

  it("changes a role after the question", async () => {
    const sent = usersServer();
    const { user } = renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    await user.click(
      screen.getByRole("button", { name: "Change anna's role to admin" }),
    );
    await user.click(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Confirm",
      }),
    );
    expect(
      await screen.findByText("anna is now an admin."),
    ).toBeInTheDocument();
    expect(sent[0]).toEqual({
      method: "PATCH",
      path: "/api/users/2",
      body: { role: "admin" },
    });
  });

  it("resets a password to a temporary one", async () => {
    const sent = usersServer();
    const { user } = renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    await user.click(
      screen.getByRole("button", { name: "Reset anna's password" }),
    );
    const dialog = screen.getByRole("dialog", {
      name: "Reset anna's password?",
    });
    await user.type(
      within(dialog).getByLabelText("Temporary password"),
      "another-temporary-one",
    );
    await user.click(
      within(dialog).getByRole("button", {
        name: "Set the temporary password",
      }),
    );
    expect(
      await screen.findByText(/anna has a new temporary password/),
    ).toBeInTheDocument();
    expect(sent).toEqual([
      {
        method: "POST",
        path: "/api/users/2/password",
        body: { temporaryPassword: "another-temporary-one" },
      },
    ]);
  });

  it("keeps the dialog open with the server's reason when a change is refused", async () => {
    usersServer();
    server.use(
      http.patch("/api/users/2", () =>
        apiError(409, "conflict", "Someone changed this user meanwhile."),
      ),
    );
    const { user } = renderApp("/users");
    await screen.findByRole("table", { name: "All users" });
    await user.click(screen.getByRole("button", { name: "Disable anna" }));
    const dialog = screen.getByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Disable" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Someone changed this user meanwhile.",
    );
  });
});
