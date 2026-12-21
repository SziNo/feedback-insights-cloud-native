import { useState } from "react";
import { ApiError } from "../api/client";
import type { ReprocessIn, ReprocessOut, TagVersion } from "../api/types";
import { Alert } from "../ui/Alert";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Checkbox } from "../ui/Checkbox";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Field } from "../ui/Field";
import { formatCount } from "../ui/format";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { useTagVersions } from "../feedback/queries";
import { useReprocess } from "./queries";

const ANY = "any";

function versionKey(v: TagVersion): string {
  return `${v.modelId}\u0000${v.promptVersion ?? ""}`;
}

const usd = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 4,
});

function nextDay(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().slice(0, 10);
}

interface Choice {
  version: string;
  from: string;
  to: string;
  mismatch: boolean;
  failedOnly: boolean;
}

function requestBody(
  choice: Choice,
  versions: TagVersion[],
  confirm: boolean,
): ReprocessIn {
  const version = versions.find((v) => versionKey(v) === choice.version);
  return {
    // UTC days, the "to" day included: the API's "to" is exclusive.
    from: choice.from ? `${choice.from}T00:00:00Z` : null,
    to: choice.to ? `${nextDay(choice.to)}T00:00:00Z` : null,
    channels: [],
    products: [],
    sentiments: [],
    urgencies: [],
    statuses: choice.failedOnly ? ["failed"] : [],
    topics: [],
    mismatch: choice.mismatch,
    q: null,
    modelIds: version ? [version.modelId] : [],
    promptVersions: version?.promptVersion ? [version.promptVersion] : [],
    confirm,
  };
}

function Estimate({ plan }: { plan: ReprocessOut }) {
  if (!plan.estimate) return null;
  const e = plan.estimate;
  return (
    <p className="text-sm">
      Estimated: {formatCount(e.calls)} model call{e.calls === 1 ? "" : "s"},{" "}
      {formatCount(e.inputTokens)} input and {formatCount(e.outputTokens)}{" "}
      output tokens, about <strong>{usd.format(e.costUsd)}</strong> with{" "}
      <code>{e.modelId}</code>.
    </p>
  );
}

export function ReprocessPage() {
  const versions = useTagVersions();
  const reprocess = useReprocess();
  const [choice, setChoice] = useState<Choice>({
    version: ANY,
    from: "",
    to: "",
    mismatch: false,
    failedOnly: false,
  });
  const [plan, setPlan] = useState<ReprocessOut | null>(null);
  const [result, setResult] = useState<ReprocessOut | null>(null);
  const [confirming, setConfirming] = useState(false);

  const change = (patch: Partial<Choice>) => {
    setChoice((c) => ({ ...c, ...patch }));
    // Another selection: the earlier count no longer applies.
    setPlan(null);
    reprocess.reset();
  };
  const list = versions.data ?? [];

  const count = () => {
    setResult(null);
    reprocess.mutate(requestBody(choice, list, false), {
      onSuccess: setPlan,
    });
  };
  const run = () => {
    reprocess.mutate(requestBody(choice, list, true), {
      onSuccess: (out) => {
        setResult(out);
        setPlan(null);
        setConfirming(false);
      },
      onError: () => {
        setConfirming(false);
      },
    });
  };
  const tooMany = plan !== null && plan.count > plan.maxItems;

  return (
    <div className="space-y-6">
      <PageHeader
        title="Reprocess"
        description="Put tagged items back in the queue, for example after a prompt or model change. Items a person corrected are never taken: their tags stay as the person set them."
      />

      <Card title="1. Which items">
        {versions.isPending && <Loading />}
        {versions.isError && (
          <Alert tone="error">The tag versions could not be loaded.</Alert>
        )}
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            count();
          }}
        >
          <fieldset>
            <legend className="mb-2 text-sm font-medium">
              Tagged by this model and prompt
            </legend>
            <table className="w-full text-left text-sm tabular-nums">
              <thead className="text-xs text-muted">
                <tr>
                  <th scope="col" className="w-8 py-1">
                    <span className="sr-only">Choose</span>
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Model
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Prompt
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Items
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Can be reprocessed
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr className="border-t border-line">
                  <td className="py-1">
                    <input
                      type="radio"
                      name="version"
                      id="version-any"
                      checked={choice.version === ANY}
                      onChange={() => {
                        change({ version: ANY });
                      }}
                    />
                  </td>
                  <td colSpan={4} className="py-1">
                    <label htmlFor="version-any">Any version</label>
                  </td>
                </tr>
                {list.map((v) => {
                  const key = versionKey(v);
                  const id = `version-${key.replace(/\W/g, "-")}`;
                  return (
                    <tr key={key} className="border-t border-line">
                      <td className="py-1">
                        <input
                          type="radio"
                          name="version"
                          id={id}
                          checked={choice.version === key}
                          onChange={() => {
                            change({ version: key });
                          }}
                        />
                      </td>
                      <td className="py-1">
                        <label htmlFor={id}>
                          <code>{v.modelId}</code>
                        </label>
                      </td>
                      <td className="py-1">{v.promptVersion ?? "–"}</td>
                      <td className="py-1">{formatCount(v.items)}</td>
                      <td className="py-1">{formatCount(v.reprocessable)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </fieldset>
          <div className="flex flex-wrap gap-3">
            <Field
              label="Received from"
              hint="UTC day"
              type="date"
              className="w-44"
              value={choice.from}
              onChange={(e) => {
                change({ from: e.target.value });
              }}
            />
            <Field
              label="Received to"
              hint="UTC day, included"
              type="date"
              className="w-44"
              value={choice.to}
              onChange={(e) => {
                change({ to: e.target.value });
              }}
            />
          </div>
          <div className="space-y-1">
            <Checkbox
              label="Only items whose stars and text disagree"
              checked={choice.mismatch}
              onChange={(e) => {
                change({ mismatch: e.target.checked });
              }}
            />
            <Checkbox
              label="Only items the AI failed to tag"
              checked={choice.failedOnly}
              onChange={(e) => {
                change({ failedOnly: e.target.checked });
              }}
            />
          </div>
          <Button
            type="submit"
            variant="primary"
            disabled={reprocess.isPending}
          >
            Count the items and estimate the cost
          </Button>
        </form>
      </Card>

      {reprocess.isError && (
        <Alert tone="error">
          {reprocess.error instanceof ApiError
            ? reprocess.error.message
            : "The request failed."}
        </Alert>
      )}

      {plan && (
        <Card title="2. Check and confirm">
          <div className="space-y-3">
            <p className="text-sm">
              <strong>{formatCount(plan.count)}</strong> item
              {plan.count === 1 ? "" : "s"} would go back to the queue. Nothing
              has changed yet.
            </p>
            <Estimate plan={plan} />
            {tooMany && (
              <Alert tone="warning">
                At most {formatCount(plan.maxItems)} items can be reprocessed at
                once. Narrow the selection.
              </Alert>
            )}
            <Button
              variant="danger"
              disabled={plan.count === 0 || tooMany || reprocess.isPending}
              onClick={() => {
                setConfirming(true);
              }}
            >
              Reprocess {formatCount(plan.count)} item
              {plan.count === 1 ? "" : "s"}…
            </Button>
          </div>
        </Card>
      )}

      {plan && (
        <ConfirmDialog
          open={confirming}
          title="Reprocess these items?"
          confirmLabel="Reprocess"
          confirmVariant="danger"
          busy={reprocess.isPending}
          onConfirm={run}
          onCancel={() => {
            setConfirming(false);
          }}
        >
          <p>
            {formatCount(plan.count)} item{plan.count === 1 ? "" : "s"} go back
            to the queue. The worker tags them again and replaces the AI's tags;
            a person's corrections are never touched.
          </p>
          <Estimate plan={plan} />
          <p>The count is taken again when you confirm.</p>
        </ConfirmDialog>
      )}

      {result && (
        <Alert tone="success">
          {formatCount(result.count)} item{result.count === 1 ? "" : "s"} put
          back in the queue. The worker tags them in the background.
        </Alert>
      )}
    </div>
  );
}
