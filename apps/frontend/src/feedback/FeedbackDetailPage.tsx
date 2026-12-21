import { useState } from "react";
import { Link, useLocation, useParams } from "react-router";
import { ApiError } from "../api/client";
import type { Correction, FeedbackDetail } from "../api/types";
import { CHANNEL_LABELS } from "../api/vocabulary";
import { Alert } from "../ui/Alert";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { formatDateTime } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { useCorrections, useFeedbackItem, useTopicLabels } from "./queries";
import {
  SentimentBadge,
  Stars,
  StatusBadge,
  TagSourceBadge,
  UrgencyBadge,
} from "./TagBadges";
import { TagEditor } from "./TagEditor";

function Meta({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div>
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

function Tags({ item }: { item: FeedbackDetail }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <SentimentBadge value={item.sentiment} />
        {item.sentimentScore !== null && (
          <span className="text-xs text-muted">
            score {item.sentimentScore.toFixed(2)}
          </span>
        )}
        <UrgencyBadge value={item.urgency} />
        <TagSourceBadge
          status={item.status}
          humanReviewed={item.humanReviewed}
        />
      </div>
      {item.topics.length > 0 ? (
        <ul className="space-y-1 text-sm" aria-label="Topics">
          {item.topics.map((t) => (
            <li key={t.code} className="flex items-center gap-2">
              <span>{t.label}</span>
              <Badge tone={t.source === "human" ? "accent" : "plain"}>
                {t.source === "human"
                  ? "set by a person"
                  : `AI${t.confidence === null ? "" : `, ${Math.round(t.confidence * 100)}% sure`}`}
              </Badge>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">No topics.</p>
      )}
      {item.summary && (
        <div>
          <h3 className="text-xs text-muted">AI summary</h3>
          <p className="text-sm">{item.summary}</p>
        </div>
      )}
      {item.modelId && (
        <p className="text-xs text-muted">
          Tagged by {item.modelId}
          {item.promptVersion && `, prompt ${item.promptVersion}`}
          {item.processedAt && ` on ${formatDateTime(item.processedAt)}`}.
        </p>
      )}
    </div>
  );
}

function History({ id }: { id: number }) {
  const topicLabel = useTopicLabels();
  const corrections = useCorrections(id);
  if (corrections.isPending) return <Loading />;
  if (corrections.isError)
    return <Alert tone="error">{corrections.error.message}</Alert>;
  if (corrections.data.length === 0) {
    return (
      <p className="text-sm text-muted">Nobody has corrected this item.</p>
    );
  }
  const show = (c: Correction, value: string | null) =>
    value === null
      ? "—"
      : c.field === "topic"
        ? topicLabel(value as never)
        : value;
  return (
    <ol className="space-y-2 text-sm">
      {corrections.data.map((c) => (
        <li key={c.id}>
          <span className="font-medium">{c.username ?? "a deleted user"}</span>{" "}
          changed {c.field}: {show(c, c.oldValue)} → {show(c, c.newValue)}{" "}
          <span className="text-xs text-muted">
            ({formatDateTime(c.createdAt)}
            {c.modelId && `; replaced ${c.modelId}`})
          </span>
        </li>
      ))}
    </ol>
  );
}

export function FeedbackDetailPage() {
  const id = Number(useParams().id);
  const location = useLocation();
  const state = location.state as { listSearch?: string } | null;
  const backTo = `/feedback${state?.listSearch ?? ""}`;
  const [editing, setEditing] = useState(false);
  const item = useFeedbackItem(id);

  const back = (
    <Link to={backTo} className="text-sm text-accent hover:underline">
      ← Back to the list
    </Link>
  );

  if (!Number.isInteger(id) || id < 1) {
    return <Alert tone="error">This is not a feedback item's address.</Alert>;
  }
  if (item.isPending) return <Loading />;
  if (item.isError) {
    return (
      <div className="space-y-4">
        {back}
        <Alert tone="error">
          {item.error instanceof ApiError && item.error.status === 404
            ? "There is no feedback item with this number."
            : item.error.message}
        </Alert>
      </div>
    );
  }

  const data = item.data;
  return (
    <div className="space-y-6">
      {back}
      <PageHeader
        title={`Feedback #${data.id}`}
        description={`${CHANNEL_LABELS[data.channel]}${data.product ? ` · ${data.product}` : ""}`}
        actions={<StatusBadge value={data.status} />}
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_24rem]">
        <div className="space-y-6">
          <Card title="What the customer wrote">
            {/* Plain text, escaped by React: a customer's text is never markup. */}
            <p className="text-base leading-relaxed whitespace-pre-wrap">
              {data.text}
            </p>
            <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-line pt-4 sm:grid-cols-4">
              <Meta label="Received">{formatDateTime(data.receivedAt)}</Meta>
              <Meta label="Stars">
                {data.rating === null ? "—" : <Stars rating={data.rating} />}
              </Meta>
              <Meta label="Language">{data.language}</Meta>
              <Meta label="Import">
                {data.importJobId === null ? "—" : `#${data.importJobId}`}
              </Meta>
            </dl>
          </Card>
          <Card title="Corrections">
            <History id={data.id} />
          </Card>
        </div>
        <Card
          title="Tags"
          actions={
            !editing && (
              <Button
                size="sm"
                onClick={() => {
                  setEditing(true);
                }}
              >
                Correct
              </Button>
            )
          }
        >
          {editing ? (
            <TagEditor
              item={data}
              onDone={() => {
                setEditing(false);
              }}
            />
          ) : (
            <Tags item={data} />
          )}
        </Card>
      </div>
    </div>
  );
}
