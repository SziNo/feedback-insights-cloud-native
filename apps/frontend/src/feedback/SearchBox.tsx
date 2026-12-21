import { useEffect, useId, useState, type SubmitEvent } from "react";
import { Button } from "../ui/Button";
import { controlClass } from "../ui/Field";

const DELAY_MS = 400;

/**
 * The free-text search. It applies itself after a short pause in typing, so
 * the list follows without a request per key; Enter applies it at once.
 */
export function SearchBox({
  value,
  onSearch,
}: {
  value: string;
  onSearch: (q: string) => void;
}) {
  const id = useId();
  const [text, setText] = useState(value);
  const [shown, setShown] = useState(value);

  // The URL changed from outside (back button, "Clear"): show its value.
  // Adjusted while rendering, not in an effect, so there is no extra render
  // with the old text (React's "storing information from previous renders").
  if (value !== shown) {
    setShown(value);
    setText(value);
  }

  useEffect(() => {
    if (text.trim() === value.trim()) return;
    const timer = setTimeout(() => {
      onSearch(text);
    }, DELAY_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [text, value, onSearch]);

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    onSearch(text);
  }

  return (
    <form role="search" onSubmit={submit} className="flex grow items-end gap-2">
      <div className="grow space-y-1">
        <label htmlFor={id} className="block text-sm font-medium">
          Search the texts
        </label>
        <input
          id={id}
          type="search"
          className={controlClass}
          placeholder="e.g. battery drain"
          aria-describedby={`${id}-hint`}
          maxLength={200}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
          }}
        />
        <p id={`${id}-hint`} className="text-xs text-muted">
          Every word must appear; the start of a word is enough (batter finds
          battery).
        </p>
      </div>
      <Button type="submit" className="mb-5">
        Search
      </Button>
    </form>
  );
}
