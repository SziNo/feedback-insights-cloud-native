import type { TagVersion } from "../api/types";
import { useTagVersions } from "../feedback/queries";
import { formatCount } from "../ui/format";

/** The fake provider's model ID (`ai/estimate.py`, FAKE_MODEL_ID). */
const FAKE_MODEL_ID = "fake";

function Version({ version }: { version: TagVersion }) {
  const prompt = version.promptVersion ? `prompt ${version.promptVersion}` : "";
  const items = `${formatCount(version.items)} ${version.items === 1 ? "item" : "items"}`;
  // Locally every tag comes from keyword rules. Saying so here, once, keeps a
  // demo from being read as the model's work.
  if (version.modelId === FAKE_MODEL_ID) {
    return (
      <>
        the <strong>fake provider</strong> ({prompt}): demo, no AI. {items}.
      </>
    );
  }
  return (
    <>
      <strong>Amazon Bedrock</strong>, <code>{version.modelId}</code>
      {prompt && `, ${prompt}`}. {items}.
    </>
  );
}

/**
 * One line on who tagged the items: the provider, the model and the prompt
 * version, from `/api/tag-versions`. It counts every item, so it stands above
 * the filters, which do not apply to it.
 */
export function TaggedBy() {
  const versions = useTagVersions();
  if (versions.isPending) return null;

  let body;
  if (versions.isError) {
    body = <>Which model tagged the items could not be loaded.</>;
  } else if (versions.data.length === 0) {
    body = <>No item has been tagged yet.</>;
  } else {
    body = (
      <>
        Tagged by{" "}
        {versions.data.map((v, i) => (
          <span key={`${v.modelId}\u0000${v.promptVersion ?? ""}`}>
            {i > 0 && " Also by "}
            <Version version={v} />
          </span>
        ))}
      </>
    );
  }
  return <p className="mb-4 text-sm text-muted">{body}</p>;
}
