import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { createQueryClient } from "../app/queryClient";
import { routes } from "../app/routes";
import { connectClient } from "../auth/session";

/** The whole app (its real routes, client and cache) at one address. */
export function renderApp(path: string) {
  const queryClient = createQueryClient();
  connectClient(queryClient);
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { user, router, queryClient };
}

/** The value, or a clear test failure when it is missing (instead of `!`). */
export function required<T>(value: T | null | undefined, what = "element"): T {
  if (value === null || value === undefined) throw new Error(`No ${what}`);
  return value;
}
