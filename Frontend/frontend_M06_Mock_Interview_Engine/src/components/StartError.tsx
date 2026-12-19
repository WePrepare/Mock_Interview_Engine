import { Link } from "react-router-dom";

import { ErrorNote } from "@ai/core";

import { keyRefusal } from "../startRefusal";

/** Why an interview did not start, in words the student can act on (R4 B4, 2026-12-20). */
export function StartError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const needsKey = keyRefusal(error);
  if (needsKey) {
    return (
      <div role="alert" className="rounded-xl border border-contested-line bg-contested-soft p-4">
        <p className="text-sm font-medium text-ink">Add your free Groq key first</p>
        <p className="mt-1 text-sm leading-relaxed text-ink-soft">{needsKey}</p>
        <Link
          to="/settings#ai-key"
          className="mt-3 inline-flex rounded-lg border border-line bg-surface px-3 py-1.5 text-sm font-medium text-ink hover:border-line-strong"
        >
          Open Settings
        </Link>
      </div>
    );
  }
  return (
    <ErrorNote
      message="That didn't start."
      detail={error instanceof Error ? error.message : undefined}
      onRetry={onRetry}
    />
  );
}
