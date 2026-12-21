import type { ReactNode } from "react";
import { cx } from "./cx";

/** A group of checkboxes or radios with its <legend>, read as one question. */
export function Fieldset({
  legend,
  children,
  className,
}: {
  legend: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <fieldset className={cx("space-y-1.5", className)}>
      <legend className="mb-1 text-sm font-medium">{legend}</legend>
      {children}
    </fieldset>
  );
}
