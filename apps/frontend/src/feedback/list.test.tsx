import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { apiError, item, loggedIn, page } from "../test/fixtures";
import { renderApp, required } from "../test/render";
import { server } from "../test/server";

/** Records the query of every list request. */
function listRequests(respond = () => HttpResponse.json(page([item()], 60))) {
  const queries: URLSearchParams[] = [];
  server.use(
    ...loggedIn(),
    http.get("/api/feedback", ({ request }) => {
      queries.push(new URL(request.url).searchParams);
      return respond();
    }),
  );
  return queries;
}

describe("the feedback list", () => {
  it("shows the items, the total and the tags", async () => {
    listRequests();
    renderApp("/feedback");
    const list = await screen.findByRole("list", { name: "Feedback items" });
    expect(
      within(list).getByRole("link", { name: /parcel arrived a week late/ }),
    ).toHaveAttribute("href", "/feedback/42");
    expect(within(list).getByText("Negative")).toBeInTheDocument();
    expect(within(list).getByText("High urgency")).toBeInTheDocument();
    expect(within(list).getByText("Delivery")).toBeInTheDocument();
    expect(screen.getByText("60 items match.")).toBeInTheDocument();
    expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
  });

  it("says next to the tags who set them: the AI or a person", async () => {
    listRequests(() =>
      HttpResponse.json(
        page([
          item({ id: 1, excerpt: "Tagged by the model." }),
          item({ id: 2, excerpt: "Corrected.", humanReviewed: true }),
          item({
            id: 3,
            excerpt: "Not tagged yet.",
            status: "new",
            sentiment: null,
            urgency: null,
            topics: [],
          }),
        ]),
      ),
    );
    renderApp("/feedback");
    const list = await screen.findByRole("list", { name: "Feedback items" });
    const [ai, human, untagged] = within(list).getAllByRole("listitem");
    expect(within(required(ai)).getByText("AI")).toBeInTheDocument();
    expect(within(required(ai)).queryByText("Human")).not.toBeInTheDocument();
    expect(within(required(human)).getByText("Human")).toBeInTheDocument();
    expect(within(required(human)).queryByText("AI")).not.toBeInTheDocument();
    expect(
      within(required(untagged)).queryByText("AI"),
    ).not.toBeInTheDocument();
    expect(
      within(required(untagged)).queryByText("Human"),
    ).not.toBeInTheDocument();
  });

  it("sends the URL's filters to the API", async () => {
    const queries = listRequests();
    renderApp("/feedback?channel=chat&to=2026-11-30&sort=rating&page=2");
    await screen.findByRole("list", { name: "Feedback items" });
    const sent = queries.at(-1);
    expect(sent?.getAll("channel")).toEqual(["chat"]);
    expect(sent?.get("to")).toBe("2026-12-01T00:00:00Z");
    expect(sent?.get("sort")).toBe("rating");
    expect(sent?.get("page")).toBe("2");
    expect(sent?.get("pageSize")).toBe("25");
  });

  it("puts a ticked filter in the URL and starts again at page 1", async () => {
    const queries = listRequests();
    const { user, router } = renderApp("/feedback?page=2");
    await screen.findByRole("list", { name: "Feedback items" });

    await user.click(screen.getByText("Sentiment", { selector: "summary" }));
    await user.click(screen.getByRole("checkbox", { name: "Negative" }));

    await waitFor(() => {
      expect(router.state.location.search).toBe("?sentiment=negative");
    });
    await waitFor(() => {
      expect(queries.at(-1)?.getAll("sentiment")).toEqual(["negative"]);
    });
    expect(queries.at(-1)?.get("page")).toBe("1");
  });

  it("searches after a pause in typing, and offers the relevance order", async () => {
    const queries = listRequests();
    const { user, router } = renderApp("/feedback");
    await screen.findByRole("list", { name: "Feedback items" });
    expect(
      screen.queryByRole("option", { name: "Best match" }),
    ).not.toBeInTheDocument();

    await user.type(
      screen.getByRole("searchbox", { name: "Search the texts" }),
      "battery",
    );
    await waitFor(() => {
      expect(router.state.location.search).toBe("?q=battery");
    });
    await waitFor(() => {
      expect(queries.at(-1)?.get("q")).toBe("battery");
    });
    // Typing sent one search, not one per letter.
    expect(queries.filter((q) => q.has("q"))).toHaveLength(1);
    expect(
      screen.getByRole("option", { name: "Best match" }),
    ).toBeInTheDocument();
  });

  it("shows the API's message for a search it cannot run", async () => {
    listRequests(() =>
      apiError(
        422,
        "bad_search",
        "Search for at least one word of three or more letters.",
      ),
    );
    renderApp("/feedback?q=a");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "three or more letters",
    );
  });

  it("exports exactly the filtered list", async () => {
    listRequests();
    renderApp("/feedback?topic=battery&q=drain&page=3");
    const link = await screen.findByRole("link", { name: "Export CSV" });
    const href = new URL(link.getAttribute("href") ?? "", "http://localhost");
    expect(href.pathname).toBe("/api/feedback/export.csv");
    expect(href.searchParams.get("topic")).toBe("battery");
    expect(href.searchParams.get("q")).toBe("drain");
    expect(href.searchParams.has("page")).toBe(false);
  });

  it("says so when nothing matches", async () => {
    listRequests(() => HttpResponse.json(page([], 0)));
    renderApp("/feedback?mismatch=true");
    expect(
      await screen.findByText("No feedback matches these filters."),
    ).toBeInTheDocument();
  });

  it("links to the next page with the same filters", async () => {
    listRequests();
    renderApp("/feedback?urgency=high");
    const next = await screen.findByRole("link", { name: "Next →" });
    expect(next).toHaveAttribute("href", "/feedback?urgency=high&page=2");
  });
});
