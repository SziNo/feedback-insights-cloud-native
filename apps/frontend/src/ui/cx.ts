/** Joins class names, skipping the false ones: cx("a", isOn && "b"). */
export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}
