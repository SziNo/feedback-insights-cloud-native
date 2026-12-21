import { useMutation, useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useNavigate } from "react-router";
import { api } from "../api/client";
import { clearSession, useSession } from "../auth/session";
import { RoleBadge } from "../ui/RoleBadge";
import { Button } from "../ui/Button";
import { cx } from "../ui/cx";

const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/feedback", label: "Feedback", end: false },
  { to: "/mismatch", label: "Mismatch", end: false },
  { to: "/digests", label: "Digests", end: false },
] as const;

// Hidden from analysts; the pages check the role too, and the API answers 403.
const ADMIN_NAV = [
  { to: "/imports", label: "Import", end: false },
  { to: "/reprocess", label: "Reprocess", end: false },
  { to: "/users", label: "Users", end: false },
] as const;

function navClass({ isActive }: { isActive: boolean }) {
  return cx(
    "rounded-md px-3 py-1.5 text-sm font-medium",
    isActive
      ? "bg-accent-soft text-accent-strong"
      : "text-muted hover:text-ink",
  );
}

export function AppLayout() {
  const session = useSession();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const user = session.data?.user;

  const logout = useMutation({
    mutationFn: () => api("/auth/logout", { method: "POST" }),
    // Forget the session locally even if the server could not be reached:
    // the user asked to leave.
    onSettled: () => {
      clearSession(queryClient);
      void navigate("/login", { replace: true });
    },
  });

  return (
    <div className="min-h-screen">
      {/* The first Tab stop: keyboard users skip the navigation. */}
      <a
        href="#main"
        className="sr-only rounded-md bg-surface px-3 py-2 focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-4 px-4 py-3">
          <span className="font-semibold">Feedback Insights</span>
          {user && !user.mustChangePassword && (
            <nav aria-label="Main" className="flex flex-wrap gap-1">
              {[...NAV, ...(user.role === "admin" ? ADMIN_NAV : [])].map(
                (item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    className={navClass}
                  >
                    {item.label}
                  </NavLink>
                ),
              )}
            </nav>
          )}
          <div className="ml-auto flex items-center gap-3 text-sm">
            {user && (
              <>
                {/* The name and the role look different on purpose: "admin
                    admin" read as one name when both were plain words. */}
                <span className="flex items-center gap-2">
                  <span className="text-muted">
                    Signed in as{" "}
                    <strong className="font-semibold text-ink">
                      {user.username}
                    </strong>
                  </span>
                  <RoleBadge role={user.role} />
                </span>
                {!user.mustChangePassword && (
                  <NavLink to="/password" className={navClass}>
                    Password
                  </NavLink>
                )}
              </>
            )}
            <Button
              size="sm"
              onClick={() => {
                logout.mutate();
              }}
              disabled={logout.isPending}
            >
              Log out
            </Button>
          </div>
        </div>
      </header>
      <main
        id="main"
        tabIndex={-1}
        className="mx-auto max-w-7xl px-4 py-6 focus:outline-none"
      >
        <Outlet />
      </main>
    </div>
  );
}
