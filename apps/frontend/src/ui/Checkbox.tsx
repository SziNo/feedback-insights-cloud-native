import type { InputHTMLAttributes, ReactNode } from "react";
import { cx } from "./cx";

interface CheckboxProps extends Omit<
  InputHTMLAttributes<HTMLInputElement>,
  "type"
> {
  label: ReactNode;
  /** "radio" for one-of-many groups: the same look, the browser's own arrows. */
  kind?: "checkbox" | "radio";
}

/** A native checkbox (or radio) inside its <label>: the whole row is clickable. */
export function Checkbox({
  label,
  kind = "checkbox",
  className,
  ...rest
}: CheckboxProps) {
  return (
    <label
      className={cx(
        "flex items-center gap-2 text-sm has-disabled:cursor-not-allowed has-disabled:opacity-50",
        className,
      )}
    >
      <input type={kind} className="size-4 accent-accent" {...rest} />
      <span>{label}</span>
    </label>
  );
}
