import { Link } from "react-router";
import { buttonClass } from "../ui/Button";
import { PageHeader } from "../ui/PageHeader";

export function NotFound() {
  return (
    <div>
      <PageHeader
        title="Page not found"
        description="There is nothing at this address."
      />
      <Link to="/" className={buttonClass()}>
        Go to the start page
      </Link>
    </div>
  );
}
