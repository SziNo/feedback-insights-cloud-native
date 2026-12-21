import { useId, type ReactNode, type SelectHTMLAttributes } from "react";
import { cx } from "./cx";
import { controlClass } from "./Field";

interface SelectProps extends Omit<
  SelectHTMLAttributes<HTMLSelectElement>,
  "id"
> {
  label: ReactNode;
  options: readonly { value: string; label: string }[];
}

/** A labelled native <select>: the browser's own keyboard handling and list. */
export function Select({ label, options, className, ...rest }: SelectProps) {
  const id = useId();
  return (
    <div className={cx("space-y-1", className)}>
      <label htmlFor={id} className="block text-sm font-medium">
        {label}
      </label>
      <select id={id} className={controlClass} {...rest}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}
