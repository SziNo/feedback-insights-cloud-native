import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { item, loggedIn, page } from "../test/fixtures";
import { renderApp, required } from "../test/render";
import { server } from "../test/server";

function listRequests() {
  const queries: URLSearchParams[] = [];
  server.use(
    ...loggedIn(),
    http.get("/api/feedback", ({ request }) => {
      queries.push(new URL(request.url).searchParams);
      return HttpResponse.json(
        page([item({ rating: 5, sentiment: "negative" })], 7),
      );
    }),
  );
  return queries;
}

describe("the mismatch view", () => {
  it("always asks for the items whose stars and text disagree", async () => {
    const queries = listRequests();
    renderApp("/mismatch");
    await screen.findByRole("heading", { name: "Stars and text disagree" });
    await screen.findByRole("list", { name: "Feedback items" });
    expect(queries.at(-1)?.get("mismatch")).toBe("true");
    expect(screen.getByText(/7 items match/)).toBeInTheDocument();
    // Fixed by the view: not offered as a filter to untick.
    expect(
      screen.queryByRole("checkbox", { name: "Stars and sentiment disagree" }),
    ).not.toBeInTheDocument();
  });

  it("puts the customer's stars next to the AI's sentiment", async () => {
    listRequests();
    renderApp("/mismatch");
    const list = await screen.findByRole("list", { name: "Feedback items" });
    const row = within(
      required(within(list).getByText("Customer:").parentElement),
    );
    expect(row.getByRole("img", { name: "5 of 5 stars" })).toBeInTheDocument();
    expect(row.getByText("Negative")).toBeInTheDocument();
  });

  it("keeps other filters, and the address stays short", async () => {
    const queries = listRequests();
    const { user, router } = renderApp("/mismatch?channel=email");
    await screen.findByRole("list", { name: "Feedback items" });
    expect(queries.at(-1)?.getAll("channel")).toEqual(["email"]);

    await user.click(screen.getByText("Sentiment", { selector: "summary" }));
    await user.click(screen.getByRole("checkbox", { name: "Positive" }));
    await waitFor(() => {
      expect(router.state.location.search).toBe(
        "?channel=email&sentiment=positive",
      );
    });
    await waitFor(() => {
      expect(queries.at(-1)?.getAll("sentiment")).toEqual(["positive"]);
    });
    expect(queries.at(-1)?.get("mismatch")).toBe("true");
    expect(router.state.location.pathname).toBe("/mismatch");
  });

  it("exports the same items", async () => {
    listRequests();
    renderApp("/mismatch");
    await screen.findByRole("list", { name: "Feedback items" });
    expect(screen.getByRole("link", { name: "Export CSV" })).toHaveAttribute(
      "href",
      expect.stringContaining("mismatch=true"),
    );
  });
});
