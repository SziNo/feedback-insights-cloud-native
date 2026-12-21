import { useState, type SubmitEvent } from "react";
import type {
  FeedbackDetail,
  Sentiment,
  TopicCode,
  Urgency,
} from "../api/types";
import {
  MAX_TOPICS,
  SENTIMENT_LABELS,
  SENTIMENTS,
  TOPIC_CODES,
  URGENCIES,
  URGENCY_LABELS,
} from "../api/vocabulary";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Checkbox } from "../ui/Checkbox";
import { Fieldset } from "../ui/Fieldset";
import { useCorrectTags, useTopicLabels } from "./queries";

/**
 * A person's correction. It sends the whole tag set as it should be (the API's
 * PUT); the backend writes only the differences and locks the item for the AI.
 */
export function TagEditor({
  item,
  onDone,
}: {
  item: FeedbackDetail;
  onDone: () => void;
}) {
  const topicLabel = useTopicLabels();
  const correct = useCorrectTags(item.id);
  const [sentiment, setSentiment] = useState<Sentiment | null>(item.sentiment);
  const [urgency, setUrgency] = useState<Urgency | null>(item.urgency);
  const [topics, setTopics] = useState<TopicCode[]>(
    item.topics.map((t) => t.code),
  );
  const full = topics.length >= MAX_TOPICS;

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!sentiment || !urgency) return;
    correct.mutate(
      { sentiment, urgency, topics },
      {
        onSuccess: onDone,
      },
    );
  }

  return (
    <form onSubmit={submit} className="space-y-5" aria-label="Correct the tags">
      {correct.isError && <Alert tone="error">{correct.error.message}</Alert>}
      <div className="grid gap-5 sm:grid-cols-2">
        <Fieldset legend="Sentiment">
          {SENTIMENTS.map((value) => (
            <Checkbox
              key={value}
              kind="radio"
              name="sentiment"
              label={SENTIMENT_LABELS[value]}
              checked={sentiment === value}
              onChange={() => {
                setSentiment(value);
              }}
            />
          ))}
        </Fieldset>
        <Fieldset legend="Urgency">
          {URGENCIES.map((value) => (
            <Checkbox
              key={value}
              kind="radio"
              name="urgency"
              label={URGENCY_LABELS[value]}
              checked={urgency === value}
              onChange={() => {
                setUrgency(value);
              }}
            />
          ))}
        </Fieldset>
      </div>
      <Fieldset legend={`Topics (at most ${MAX_TOPICS})`}>
        <div className="grid gap-1.5 sm:grid-cols-2">
          {TOPIC_CODES.map((code) => {
            const checked = topics.includes(code);
            return (
              <Checkbox
                key={code}
                label={topicLabel(code)}
                checked={checked}
                // A fourth topic cannot be ticked: the API would refuse it.
                disabled={!checked && full}
                onChange={(e) => {
                  setTopics(
                    e.target.checked
                      ? [...topics, code]
                      : topics.filter((t) => t !== code),
                  );
                }}
              />
            );
          })}
        </div>
      </Fieldset>
      <p className="text-xs text-muted">
        Once saved, the item is marked as reviewed by a person, and the AI never
        changes its tags again, not even in a reprocessing.
      </p>
      <div className="flex gap-2">
        <Button
          type="submit"
          variant="primary"
          disabled={!sentiment || !urgency || correct.isPending}
        >
          {correct.isPending ? "Saving…" : "Save the tags"}
        </Button>
        <Button onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}
