import { type ComponentType, type ReactNode, useState } from "react";

import { Button, candidateIdOf, useSession as useIdentity } from "@ai/core";

import { useSession } from "../api";
import { InterviewStage } from "./InterviewStage";

type IntegrityMode = "practice" | "self_assessed" | "proctored";

export type IntegrityWrapper = ComponentType<{
  candidateId: string;
  mode: IntegrityMode;
  scope: string;
  onDecline: () => void;
  children: ReactNode;
}>;

function RoomMode({ sessionId, candidateId, Wrapper }: {
  sessionId: string;
  candidateId: string;
  Wrapper: IntegrityWrapper;
}) {
  const key = `m06:integrity-mode:${candidateId}:${sessionId}`;
  const [mode, setMode] = useState<IntegrityMode | null>(() => {
    try {
      const saved = sessionStorage.getItem(key);
      if (saved === "practice" || saved === "self_assessed" || saved === "proctored") return saved;
    } catch {
      // The current tab can still use the room when storage is unavailable.
    }
    return null;
  });

  function choose(next: IntegrityMode | null) {
    try {
      if (next) sessionStorage.setItem(key, next);
      else sessionStorage.removeItem(key);
    } catch {
      // Keep the selection in memory for this visit.
    }
    setMode(next);
  }

  if (mode === "practice") return <InterviewStage sessionId={sessionId} />;
  if (mode) {
    return (
      <Wrapper candidateId={candidateId} mode={mode} scope={sessionId} onDecline={() => choose(null)}>
        <InterviewStage sessionId={sessionId} />
      </Wrapper>
    );
  }

  return (
    <section aria-labelledby="integrity-mode-title" className="mx-auto max-w-xl space-y-5 px-4 py-8">
      <h1 id="integrity-mode-title" className="text-xl font-semibold text-ink">Choose an integrity mode</h1>
      <div className="space-y-4">
        <div>
          <Button onClick={() => choose("practice")}>Practice</Button>
          <p className="mt-1 text-sm text-ink-soft">No integrity telemetry is collected.</p>
        </div>
        <div>
          <Button onClick={() => choose("self_assessed")}>Self-assessed</Button>
          <p className="mt-1 text-sm text-ink-soft">Window focus is recorded for your own review.</p>
        </div>
        <div>
          <Button onClick={() => choose("proctored")}>Proctored</Button>
          <p className="mt-1 text-sm text-ink-soft">Window focus is recorded with your consent. The institution can review the record.</p>
        </div>
      </div>
    </section>
  );
}

export function InterviewIntegrity({ sessionId, Wrapper }: { sessionId: string; Wrapper: IntegrityWrapper }) {
  const { data, isError } = useSession(sessionId);
  const candidateId = candidateIdOf(useIdentity());

  if (!data && !isError) return <p role="status" className="p-4 text-sm text-ink-soft">Loading interview…</p>;
  if (!data || !candidateId || data.candidate_id !== candidateId || data.status === "ended" || data.status === "aborted") {
    return <InterviewStage sessionId={sessionId} />;
  }
  return <RoomMode key={`${candidateId}:${sessionId}`} sessionId={sessionId} candidateId={candidateId} Wrapper={Wrapper} />;
}
