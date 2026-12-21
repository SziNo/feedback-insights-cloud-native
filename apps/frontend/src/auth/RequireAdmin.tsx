import { Outlet } from "react-router";
import { PageHeader } from "../ui/PageHeader";
import { useSession } from "./session";

/**
 * The admin pages' gate. The menu hides them from analysts, and the backend
 * answers 403 anyway; this covers a typed or bookmarked address.
 */
export function RequireAdmin() {
  const session = useSession();
  if (session.data?.user.role !== "admin") {
    return (
      <PageHeader
        title="Not allowed"
        description="This page is for admins. Ask an admin if you need it."
      />
    );
  }
  return <Outlet />;
}
