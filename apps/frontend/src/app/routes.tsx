import type { RouteObject } from "react-router";
import { ImportsPage } from "../admin/ImportsPage";
import { ReprocessPage } from "../admin/ReprocessPage";
import { UsersPage } from "../admin/UsersPage";
import { LoginPage } from "../auth/LoginPage";
import { PasswordPage } from "../auth/PasswordPage";
import { RequireAdmin } from "../auth/RequireAdmin";
import { PASSWORD_PATH, RequireAuth } from "../auth/RequireAuth";
import { DigestPage } from "../digests/DigestPage";
import { DigestsPage } from "../digests/DigestsPage";
import { FeedbackDetailPage } from "../feedback/FeedbackDetailPage";
import { FeedbackListPage } from "../feedback/FeedbackListPage";
import { AppLayout } from "../layout/AppLayout";
import { NotFound } from "../layout/NotFound";

/** The routes, shared by the browser router and the tests' memory router. */
export const routes: RouteObject[] = [
  { path: "/login", element: <LoginPage /> },
  {
    element: <RequireAuth />,
    children: [
      {
        element: <AppLayout />,
        children: [
          {
            index: true,
            // Loaded on first visit: the chart library stays out of the main
            // bundle, so the login and the list load without it.
            lazy: async () => {
              const { DashboardPage } =
                await import("../dashboard/DashboardPage");
              return { Component: DashboardPage };
            },
          },
          { path: PASSWORD_PATH, element: <PasswordPage /> },
          { path: "/feedback", element: <FeedbackListPage /> },
          { path: "/feedback/:id", element: <FeedbackDetailPage /> },
          { path: "/mismatch", element: <FeedbackListPage view="mismatch" /> },
          { path: "/digests", element: <DigestsPage /> },
          { path: "/digests/:week", element: <DigestPage /> },
          {
            element: <RequireAdmin />,
            children: [
              { path: "/imports", element: <ImportsPage /> },
              { path: "/reprocess", element: <ReprocessPage /> },
              { path: "/users", element: <UsersPage /> },
            ],
          },
          { path: "*", element: <NotFound /> },
        ],
      },
    ],
  },
];
