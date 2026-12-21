import { Navigate, Outlet, useLocation } from "react-router";
import { Alert } from "../ui/Alert";
import { Loading } from "../ui/Loading";
import { useSession } from "./session";

export const PASSWORD_PATH = "/password";

/**
 * The gate in front of every page but the login. The backend checks every
 * request anyway; this only spares the user pages that would answer 401/403.
 */
export function RequireAuth() {
  const session = useSession();
  const location = useLocation();

  if (session.isPending) return <Loading label="Checking your session…" />;
  if (session.isError) {
    return (
      <div className="mx-auto max-w-md p-8">
        <Alert tone="error">
          The server cannot be reached. Please try again in a moment.
        </Alert>
      </div>
    );
  }
  if (session.data === null) {
    const next = location.pathname + location.search;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }
  // A temporary password must be replaced before anything else (the backend
  // refuses every other call with password_change_required).
  if (
    session.data.user.mustChangePassword &&
    location.pathname !== PASSWORD_PATH
  ) {
    return <Navigate to={PASSWORD_PATH} replace />;
  }
  return <Outlet />;
}
