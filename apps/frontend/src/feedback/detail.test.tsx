import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { Correction, TagsIn } from "../api/types";
import { detail, loggedIn } from "../test/fixtures";
import { renderApp } from "../test/render";
import { server } from "../test/server";

function itemApi(initial = detail()) {
  let current = initial;
  let corrections: Correction[] = [];
  const puts: TagsIn[] = [];
  server.use(
    ...loggedIn(),
    http.get("/api/feedback/42", () => HttpResponse.json(current)),
    http.get("/api/feedback/42/corrections", () =>
      HttpResponse.json(corrections),
    ),
    http.put("/api/feedback/42/tags", async ({ request }) => {
      expect(request.headers.get("X-CSRF-Token")).toBe("csrf-1");
      const body = (await request.json()) as TagsIn;
      puts.push(body);
      current = {
        ...current,
        sentiment: body.sentiment,
        sentimentScore: null,
        urgency: body.urgency,
        humanReviewed: true,
        topics: body.topics.map((code) => ({
          code,
          label:
            code === "delivery"
              ? "Delivery"
              : code === "price"
                ? "Price"
                : code,
          source: code === "delivery" ? "ai" : "human",
          confidence: code === "delivery" ? 0.93 : null,
        })),
      };
      corrections = [
        {
          id: 1,
          field: "sentiment",
          oldValue: "negative",
          newValue: body.sentiment,
          modelId: "fake",
          promptVersion: "fake-1",
          username: "my-user",
          createdAt: "2026-12-01T09:00:00Z",
        },
      ];
      return HttpResponse.json(current);
    }),
  );
  return puts;
}

describe("the detail page", () => {
  it("shows the text, the tags and where they came from", async () => {
    itemApi();
    renderApp("/feedback/42");
    await screen.findByRole("heading", { name: "Feedback #42" });
    expect(screen.getByText(/nobody answered my e-mails/)).toBeInTheDocument();
    const topics = screen.getByRole("list", { name: "Topics" });
    expect(within(topics).getByText("AI, 93% sure")).toBeInTheDocument();
    expect(
      screen.getByText(/Tagged by fake, prompt fake-1/),
    ).toBeInTheDocument();
    expect(
      await screen.findByText("Nobody has corrected this item."),
    ).toBeInTheDocument();
  });

  it("renders a customer's markup as text, never as HTML", async () => {
    itemApi(detail({ text: '<img src=x onerror="alert(1)"><b>bold</b>' }));
    renderApp("/feedback/42");
    await screen.findByText('<img src=x onerror="alert(1)"><b>bold</b>');
    expect(document.querySelector("img")).toBeNull();
    expect(document.querySelector("b")).toBeNull();
  });

  it("saves a correction as the whole tag set", async () => {
    const puts = itemApi();
    const { user } = renderApp("/feedback/42");
    // Before the correction the tags are the model's.
    expect(await screen.findByText("AI")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Correct" }));

    const form = screen.getByRole("form", { name: "Correct the tags" });
    await user.click(within(form).getByRole("radio", { name: "Positive" }));
    await user.click(within(form).getByRole("radio", { name: "Low" }));
    await user.click(within(form).getByRole("checkbox", { name: "Price" }));
    await user.click(
      within(form).getByRole("button", { name: "Save the tags" }),
    );

    expect(await screen.findByText("Human")).toBeInTheDocument();
    expect(screen.queryByText("AI")).not.toBeInTheDocument();
    expect(puts).toEqual([
      { sentiment: "positive", urgency: "low", topics: ["delivery", "price"] },
    ]);
    expect(screen.getByText("set by a person")).toBeInTheDocument();
    // The history is read again after the save.
    expect(await screen.findByText(/changed sentiment/)).toHaveTextContent(
      "negative → positive",
    );
  });

  it("allows at most three topics", async () => {
    itemApi();
    const { user } = renderApp("/feedback/42");
    await user.click(await screen.findByRole("button", { name: "Correct" }));
    const form = screen.getByRole("form", { name: "Correct the tags" });
    await user.click(within(form).getByRole("checkbox", { name: "Price" }));
    await user.click(within(form).getByRole("checkbox", { name: "Battery" }));
    expect(
      within(form).getByRole("checkbox", { name: "Payment" }),
    ).toBeDisabled();
    // A ticked one can still be removed, which frees a place.
    await user.click(within(form).getByRole("checkbox", { name: "Battery" }));
    expect(
      within(form).getByRole("checkbox", { name: "Payment" }),
    ).toBeEnabled();
  });

  it("cannot save an untagged item without a sentiment and an urgency", async () => {
    itemApi(
      detail({ status: "failed", sentiment: null, urgency: null, topics: [] }),
    );
    const { user } = renderApp("/feedback/42");
    await user.click(await screen.findByRole("button", { name: "Correct" }));
    const save = screen.getByRole("button", { name: "Save the tags" });
    expect(save).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Neutral" }));
    expect(save).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: "Medium" }));
    expect(save).toBeEnabled();
  });

  it("says so for an item that does not exist", async () => {
    server.use(
      ...loggedIn(),
      http.get("/api/feedback/999", () =>
        HttpResponse.json(
          {
            error: {
              code: "not_found",
              message: "No such feedback item.",
              requestId: "r",
            },
          },
          { status: 404 },
        ),
      ),
    );
    renderApp("/feedback/999");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "There is no feedback item with this number.",
    );
  });
});
