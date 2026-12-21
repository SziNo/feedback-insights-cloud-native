import { Link } from "react-router";
import { buttonClass } from "../ui/Button";
import { cx } from "../ui/cx";
import { formatCount } from "../ui/format";

/** Previous and next as links: they are navigation, and work with the URL. */
export function Pagination({
  page,
  pageSize,
  total,
  hrefFor,
}: {
  page: number;
  pageSize: number;
  total: number;
  hrefFor: (page: number) => string;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const disabled = cx(
    buttonClass("secondary", "sm"),
    "pointer-events-none opacity-50",
  );
  return (
    <nav
      aria-label="Pages"
      className="flex items-center justify-between gap-4 pt-4 text-sm"
    >
      {page > 1 ? (
        <Link to={hrefFor(page - 1)} className={buttonClass("secondary", "sm")}>
          ← Previous
        </Link>
      ) : (
        <span aria-disabled="true" className={disabled}>
          ← Previous
        </span>
      )}
      <span className="text-muted">
        Page {formatCount(page)} of {formatCount(pages)}
      </span>
      {page < pages ? (
        <Link to={hrefFor(page + 1)} className={buttonClass("secondary", "sm")}>
          Next →
        </Link>
      ) : (
        <span aria-disabled="true" className={disabled}>
          Next →
        </span>
      )}
    </nav>
  );
}
