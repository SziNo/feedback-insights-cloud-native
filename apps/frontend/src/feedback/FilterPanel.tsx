import type { TopicCode } from "../api/types";
import {
  CHANNEL_LABELS,
  CHANNELS,
  SENTIMENT_LABELS,
  SENTIMENTS,
  STATUS_LABELS,
  STATUSES,
  TOPIC_CODES,
  URGENCIES,
  URGENCY_LABELS,
} from "../api/vocabulary";
import { Button } from "../ui/Button";
import { Checkbox } from "../ui/Checkbox";
import { Field } from "../ui/Field";
import { Fieldset } from "../ui/Fieldset";
import { Select } from "../ui/Select";
import {
  activeFilterCount,
  EMPTY_FILTERS,
  type FeedbackFilters,
} from "./filters";
import { useProducts, useTopicLabels } from "./queries";

type Change = (patch: Partial<FeedbackFilters>) => void;

/**
 * One multiple-choice filter: a native <details> (Enter or Space opens it)
 * around a <fieldset> of checkboxes. Open by default when something is chosen,
 * so a set filter is never hidden.
 */
function ChoiceGroup<T extends string>({
  legend,
  options,
  selected,
  label,
  onChange,
}: {
  legend: string;
  options: readonly T[];
  selected: readonly T[];
  label: (value: T) => string;
  onChange: (next: T[]) => void;
}) {
  return (
    <details
      open={selected.length > 0}
      className="group border-b border-line py-2"
    >
      <summary className="cursor-pointer rounded-sm py-1 text-sm font-medium">
        {legend}
        {selected.length > 0 && (
          <span className="text-muted"> ({selected.length})</span>
        )}
      </summary>
      <Fieldset
        legend={<span className="sr-only">{legend}</span>}
        className="mt-2 pl-1"
      >
        {options.map((option) => (
          <Checkbox
            key={option}
            label={label(option)}
            checked={selected.includes(option)}
            onChange={(e) => {
              onChange(
                e.target.checked
                  ? [...selected, option]
                  : selected.filter((v) => v !== option),
              );
            }}
          />
        ))}
      </Fieldset>
    </details>
  );
}

const REVIEWED_OPTIONS = [
  { value: "", label: "Any" },
  { value: "true", label: "Reviewed by a person" },
  { value: "false", label: "Not reviewed" },
] as const;

export function FilterPanel({
  filters,
  onChange,
  fixedMismatch = false,
}: {
  filters: FeedbackFilters;
  onChange: Change;
  /** The mismatch view: the filter is always on, so it is not offered. */
  fixedMismatch?: boolean;
}) {
  const products = useProducts();
  const topicLabel = useTopicLabels();
  const count = activeFilterCount(filters) - (fixedMismatch ? 1 : 0);

  return (
    <aside aria-label="Filters" className="space-y-1">
      <div className="flex items-center justify-between pb-2">
        <h2 className="text-sm font-semibold">
          Filters{count > 0 && ` (${count})`}
        </h2>
        {count > 0 && (
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              const { q, sort } = filters;
              onChange({ ...EMPTY_FILTERS, q, sort });
            }}
          >
            Clear
          </Button>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2 border-b border-line pb-3">
        <Field
          label="From"
          hint="UTC day"
          type="date"
          value={filters.from ?? ""}
          onChange={(e) => {
            onChange({ from: e.target.value || null });
          }}
        />
        <Field
          label="To"
          hint="UTC day, included"
          type="date"
          value={filters.to ?? ""}
          onChange={(e) => {
            onChange({ to: e.target.value || null });
          }}
        />
      </div>

      <ChoiceGroup
        legend="Sentiment"
        options={SENTIMENTS}
        selected={filters.sentiment}
        label={(v) => SENTIMENT_LABELS[v]}
        onChange={(sentiment) => {
          onChange({ sentiment });
        }}
      />
      <ChoiceGroup
        legend="Urgency"
        options={URGENCIES}
        selected={filters.urgency}
        label={(v) => URGENCY_LABELS[v]}
        onChange={(urgency) => {
          onChange({ urgency });
        }}
      />
      <ChoiceGroup<TopicCode>
        legend="Topic"
        options={TOPIC_CODES}
        selected={filters.topic}
        label={topicLabel}
        onChange={(topic) => {
          onChange({ topic });
        }}
      />
      <ChoiceGroup
        legend="Channel"
        options={CHANNELS}
        selected={filters.channel}
        label={(v) => CHANNEL_LABELS[v]}
        onChange={(channel) => {
          onChange({ channel });
        }}
      />
      <ChoiceGroup
        legend="Product"
        options={products.data ?? []}
        selected={filters.product}
        label={(v) => v}
        onChange={(product) => {
          onChange({ product });
        }}
      />
      <ChoiceGroup
        legend="Status"
        options={STATUSES}
        selected={filters.status}
        label={(v) => STATUS_LABELS[v]}
        onChange={(status) => {
          onChange({ status });
        }}
      />

      <div className="space-y-3 pt-3">
        <Select
          label="Human review"
          options={REVIEWED_OPTIONS}
          value={
            filters.humanReviewed === null ? "" : String(filters.humanReviewed)
          }
          onChange={(e) => {
            const v = e.target.value;
            onChange({ humanReviewed: v === "" ? null : v === "true" });
          }}
        />
        {!fixedMismatch && (
          <Checkbox
            label="Stars and sentiment disagree"
            checked={filters.mismatch}
            onChange={(e) => {
              onChange({ mismatch: e.target.checked });
            }}
          />
        )}
      </div>
    </aside>
  );
}
