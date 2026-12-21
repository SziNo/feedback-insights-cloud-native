import { screen, waitFor } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { expect, it } from "vitest";
import type { TagsIn } from "../api/types";
import { apiError, detail, item, page, session, TOPICS } from "./fixtures";
import { renderApp } from "./render";
import { server } from "./server";

/** Presses Tab until the wanted element has the focus, as a keyboard user would. */
async function tabTo(user: UserEvent, target: HTMLElement, limit = 80) {
  for (let i = 0; i < limit && document.activeElement !== target; i++) {
    await user.tab();
  }
  expect(document.activeElement).toBe(target);
}

it("works from the login to a saved correction with the keyboard alone", async () => {
  let loggedIn = false;
  let saved: TagsIn | null = null;
  server.use(
    http.get("/api/auth/me", () =>
      loggedIn
        ? HttpResponse.json(session())
        : apiError(401, "not_authenticated", "Log in."),
    ),
    http.post("/api/auth/login", () => {
      loggedIn = true;
      return HttpResponse.json(session());
    }),
    http.get("/api/topics", () => HttpResponse.json(TOPICS)),
    http.get("/api/products", () => HttpResponse.json([])),
    http.get("/api/feedback", () => HttpResponse.json(page([item()]))),
    http.get("/api/feedback/42", () =>
      HttpResponse.json(saved ? detail({ humanReviewed: true }) : detail()),
    ),
    http.get("/api/feedback/42/corrections", () => HttpResponse.json([])),
    http.put("/api/feedback/42/tags", async ({ request }) => {
      saved = (await request.json()) as TagsIn;
      return HttpResponse.json(detail({ humanReviewed: true }));
    }),
  );
  const { user } = renderApp("/feedback");

  // The login: Tab into the fields, Enter sends the form.
  await tabTo(user, await screen.findByLabelText("Username"));
  await user.keyboard("my-user");
  await user.tab();
  await user.keyboard("a-long-password{Enter}");

  // The list: Tab to the item, Enter opens it.
  const link = await screen.findByRole("link", {
    name: /parcel arrived a week late/,
  });
  await tabTo(user, link);
  await user.keyboard("{Enter}");

  // The detail: open the form, choose with arrows and Space, save with Enter.
  await tabTo(user, await screen.findByRole("button", { name: "Correct" }));
  await user.keyboard("{Enter}");
  await tabTo(user, screen.getByRole("radio", { name: "Negative" }));
  await user.keyboard("{ArrowDown}"); // negative -> neutral
  await tabTo(user, screen.getByRole("checkbox", { name: "Price" }));
  await user.keyboard(" ");
  await tabTo(user, screen.getByRole("button", { name: "Save the tags" }));
  await user.keyboard("{Enter}");

  await waitFor(() => {
    expect(saved).toEqual({
      sentiment: "neutral",
      urgency: "high",
      topics: ["delivery", "price"],
    });
  });
  expect(await screen.findByText("Human")).toBeInTheDocument();
});

it("offers a skip link as the first Tab stop", async () => {
  server.use(
    http.get("/api/auth/me", () => HttpResponse.json(session())),
    http.get("/api/topics", () => HttpResponse.json(TOPICS)),
    http.get("/api/products", () => HttpResponse.json([])),
    http.get("/api/feedback", () => HttpResponse.json(page([]))),
  );
  const { user } = renderApp("/feedback");
  await screen.findByRole("heading", { name: "Feedback" });
  await user.tab();
  expect(document.activeElement).toBe(
    screen.getByRole("link", { name: "Skip to content" }),
  );
});
