import { type ComponentType, type FormEvent, type ReactNode, useState } from "react";

import { Button, api, candidateIdOf, useSession as useIdentity } from "@ai/core";
import { useMutation, useQuery } from "@tanstack/react-query";

import { useSession } from "../api";
import { InterviewStage } from "./InterviewStage";

type IntegrityMode = "practice" | "self_assessed" | "proctored";

export type IntegrityWrapper = ComponentType<{
  candidateId: string;
  mode: IntegrityMode;
  scope: string;
  onDecline: () => void;
  children: (_end: () => Promise<unknown>, integritySessionId: string | null) => ReactNode;
}>;

function FollowupRoom({ sessionId, integritySessionId }: { sessionId: string; integritySessionId: string | null }) {
  const { data: interview } = useSession(sessionId);
  const [answer, setAnswer] = useState("");
  const [completedId, setCompletedId] = useState<string | null>(null);
  const { data: followup } = useQuery({
    queryKey: ["m06-integrity-followup", sessionId, integritySessionId, interview?.open_turn_id],
    queryFn: () => api.post<{ id: string; prompt: string } | null>(
      `/v1/interviews/${sessionId}/integrity-followup`, { integrity_session_id: integritySessionId },
    ),
    enabled: Boolean(integritySessionId && interview?.status === "live" && interview.open_turn_id),
    retry: false,
    refetchOnWindowFocus: false,
  });
  const submit = useMutation({
    mutationFn: (id: string) => api.post<void>(`/v1/interviews/${sessionId}/integrity-followup/answer`, {
      integrity_session_id: integritySessionId, followup_id: id, text: answer.trim(),
    }),
    onSuccess: (_, id) => {
      setCompletedId(id);
      setAnswer("");
    },
  });
  const active = interview?.status === "live" && followup && followup.id !== completedId ? followup : null;

  function send(event: FormEvent) {
    event.preventDefault();
    if (active && answer.trim()) submit.mutate(active.id);
  }

  return (
    <>
      {active && (
        <form onSubmit={send} className="mx-auto max-w-xl space-y-4 px-4 py-8">
          <h1 className="text-xl font-semibold text-ink">Follow-up question</h1>
          <p id="integrity-followup-prompt" className="text-ink">{active.prompt}</p>
          <label htmlFor="integrity-followup-answer" className="block text-sm font-medium text-ink">Your answer</label>
          <textarea id="integrity-followup-answer" aria-describedby="integrity-followup-prompt"
            className="block w-full rounded-md border border-line bg-surface p-3 text-ink"
            rows={4} value={answer} onChange={(event) => setAnswer(event.target.value)} />
          {submit.isError && <p role="alert" className="text-sm text-ink">The follow-up could not be completed.</p>}
          <Button type="submit" disabled={!answer.trim() || submit.isPending}>
            {submit.isPending ? "Saving…" : submit.isError ? "Try again" : "Continue interview"}
          </Button>
          {submit.isError && (
            <Button type="button" variant="secondary" onClick={() => setCompletedId(active.id)}>
              Return to interview
            </Button>
          )}
        </form>
      )}
      <div hidden={Boolean(active)}><InterviewStage sessionId={sessionId} supplementalActive={Boolean(active)} /></div>
    </>
  );
}

function RoomMode({ sessionId, candidateId, Wrapper }: {
  sessionId: string;
  candidateId: string;
  Wrapper: IntegrityWrapper;
}) {
  const key = `m06:integrity-mode:${candidateId}:${sessionId}`;
  const [mode, setMode] = useState<IntegrityMode | null>(() => {
    try {
      const saved = localStorage.getItem(key);
      if (saved === "practice" || saved === "self_assessed" || saved === "proctored") return saved;
    } catch {
      // The current tab can still use the room when storage is unavailable.
    }
    return null;
  });

  function choose(next: IntegrityMode | null) {
    try {
      if (next) localStorage.setItem(key, next);
      else localStorage.removeItem(key);
    } catch {
      // Keep the selection in memory for this visit.
    }
    setMode(next);
  }

  if (mode === "practice") return <InterviewStage sessionId={sessionId} />;
  if (mode) {
    return (
      <Wrapper candidateId={candidateId} mode={mode} scope={sessionId} onDecline={() => choose(null)}>
        {(_, integritySessionId) => <FollowupRoom sessionId={sessionId} integritySessionId={integritySessionId} />}
      </Wrapper>
    );
  }

  return (
    <section aria-labelledby="integrity-mode-title" className="mx-auto max-w-xl space-y-5 px-4 py-8">
      <h1 id="integrity-mode-title" className="text-xl font-semibold text-ink">Choose an integrity mode</h1>
      <div className="space-y-4">
        <div>
          <Button onClick={() => choose("practice")}>Practice</Button>
          <p className="mt-1 text-sm text-ink-soft">Nothing is noted about your window.</p>
        </div>
        <div>
          <Button onClick={() => choose("self_assessed")}>Self-assessed</Button>
          <p className="mt-1 text-sm text-ink-soft">Times you leave this window are noted, for your eyes only.</p>
        </div>
        <div>
          <Button onClick={() => choose("proctored")}>Proctored</Button>
          <p className="mt-1 text-sm text-ink-soft">Times you leave this window are noted, with your consent, and your placement cell can see them.</p>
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
