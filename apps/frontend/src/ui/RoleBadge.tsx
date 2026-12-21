import type { Role } from "../api/types";
import { cx } from "./cx";

const tones: Record<Role, string> = {
  admin: "border-accent bg-accent-soft text-accent-strong",
  analyst: "border-line bg-neutral-soft text-neutral",
};

/**
 * The user's role, shaped unlike any name (capitals, a square badge), so a user
 * called "admin" with the role admin never reads as one word twice. Screen
 * readers hear "role: admin".
 */
export function RoleBadge({ role }: { role: Role }) {
  return (
    <span
      title={`Role: ${role}`}
      className={cx(
        "inline-flex items-center rounded border px-1.5 py-0.5 text-[0.6875rem] font-semibold tracking-wide uppercase",
        tones[role],
      )}
    >
      <span className="sr-only">role: </span>
      {role}
    </span>
  );
}
