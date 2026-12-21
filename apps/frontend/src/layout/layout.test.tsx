import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { dashboard, loggedIn, page, session } from "../test/fixtures";
import { renderApp } from "../test/render";
import { server } from "../test/server";

function header() {
  return screen.getByRole("banner");
}

describe("the header", () => {
  it("shows the name and the role as two different things", async () => {
    // The case that read badly: a user called "admin" with the role admin.
    server.use(
      ...loggedIn(session({ username: "admin", role: "admin" })),
      ...dashboard(),
    );
    renderApp("/");
    await screen.findByRole("heading", { name: "Dashboard" });
    const name = within(header()).getByText("admin", { selector: "strong" });
    expect(name.parentElement).toHaveTextContent("Signed in as admin");
    const role = within(header()).getByTitle("Role: admin");
    expect(role).toHaveTextContent("role: admin");
    expect(role).not.toContainElement(name);
    expect(role.className).toContain("uppercase");
  });
});

describe("the navigation", () => {
  it("offers an analyst the reading pages only", async () => {
    server.use(...loggedIn(), ...dashboard());
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    const links = within(nav)
      .getAllByRole("link")
      .map((a) => a.textContent);
    expect(links).toEqual(["Dashboard", "Feedback", "Mismatch", "Digests"]);
  });

  it("adds the admin pages for an admin", async () => {
    server.use(...loggedIn(session({ role: "admin" })), ...dashboard());
    renderApp("/");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    const links = within(nav)
      .getAllByRole("link")
      .map((a) => a.textContent);
    expect(links).toEqual([
      "Dashboard",
      "Feedback",
      "Mismatch",
      "Digests",
      "Import",
      "Reprocess",
      "Users",
    ]);
  });

  it.each(["/imports", "/reprocess", "/users"])(
    "tells an analyst who types %s that it is for admins, without asking the API",
    async (path) => {
      const asked: string[] = [];
      server.use(
        ...loggedIn(),
        http.all("/api/*", ({ request }) => {
          asked.push(new URL(request.url).pathname);
          return HttpResponse.json(page([]));
        }),
      );
      renderApp(path);
      await screen.findByRole("heading", { name: "Not allowed" });
      expect(asked).toEqual([]);
    },
  );

  it("marks the dashboard current only on the start page", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/feedback", () => HttpResponse.json(page([]))),
    );
    renderApp("/feedback");
    const nav = await screen.findByRole("navigation", { name: "Main" });
    expect(within(nav).getByRole("link", { name: "Feedback" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(
      within(nav).getByRole("link", { name: "Dashboard" }),
    ).not.toHaveAttribute("aria-current");
  });
});
