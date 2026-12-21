/** A loading line, announced politely; no spinner that a screen reader ignores. */
export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <p role="status" className="py-8 text-center text-sm text-muted">
      {label}
    </p>
  );
}
