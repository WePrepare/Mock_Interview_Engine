/**
 * One send record per answered turn (24 Dec audit, A80, P0; Codex CX2).
 *
 * An answer that couldn't go (offline) is held with the question it was for and a submission id made once. Every
 * later try sends the same id, so the server can tell a retry from a second answer, and a reconnect decides here,
 * before anything is sent: the same question still open and the same words in the box sends once; a question that
 * moved on sends nothing; words edited since are left for the student to send.
 */

export interface SendRecord {
  /** Made once when the answer is first held; every retry carries it (`client_submission_id`). */
  submissionId: string;
  /** The question the answer was for. */
  turnId: string;
  text: string;
}

export type ReplayDecision = "send" | "moved" | "edited";

/** A new record. `makeId` is injected for tests; the browser's random UUID otherwise. */
export function newSendRecord(
  turnId: string,
  text: string,
  makeId: () => string = () =>
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `s-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`,
): SendRecord {
  return { submissionId: makeId(), turnId, text };
}

/** What a reconnect may do with a held answer. */
export function replayDecision(record: SendRecord, openTurnId: string | null, boxText: string): ReplayDecision {
  if (!openTurnId || openTurnId !== record.turnId) return "moved";
  const box = boxText.trim();
  if (box && box !== record.text.trim()) return "edited";
  return "send";
}
