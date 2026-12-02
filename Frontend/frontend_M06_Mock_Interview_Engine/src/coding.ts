/**
 * Live coding inside the interview (M07).
 *
 * The coding workspace is not a separate page, and the student cannot open it:
 * it appears only when the panel brings up a coding question (the round the
 * open question belongs to has `modality: "coding"`). It then takes the answer
 * box's place in the same room, with the panel's faces, the spoken question and
 * the conversation still on screen. This file is the seam — what M06 hands M07
 * to open it, and what comes back as the answer.
 *
 * What a spoken question carries today is its words. It has no tests, so the
 * editor opens without Run (M07 hides it when a question has none); tests
 * arrive when the question bank can attach them.
 *
 * AI assistance is a separate mode of the round, set per company or round
 * (`ai_assisted` on the segment). Only some companies interview that way, so
 * unless the round says so the workspace is the editor alone.
 */
import type { CodingRequest, Language } from "@ai/m07";

const STARTERS: Record<Language, string> = {
  python: "# Write your solution here.\n",
  javascript: "// Write your solution here.\n",
  java: "// Write your solution here.\n",
  cpp: "// Write your solution here.\n",
};

/**
 * One editor per coding round, not per question: the panel's follow-ups
 * ("now make it faster") are about the code already on screen, so the buffer
 * has to survive the next turn.
 */
export function codingBufferId(sessionId: string, segmentIndex: number): string {
  return `${sessionId}:segment-${segmentIndex}`;
}

export function codingRequestFromTurn(args: {
  bufferId: string;
  questionText: string;
  title: string;
  aiAssisted: boolean;
}): CodingRequest {
  return {
    origin: "interviewer",
    question: {
      id: args.bufferId,
      title: args.title,
      prompt: args.questionText,
      constraints: [],
      examples: [],
      entry: "solution",
      starters: STARTERS,
      tests: [],
    },
    language: "python",
    reason: "The panel asked you to code this one out.",
    mode: args.aiAssisted ? "ai_assisted" : "standard",
  };
}

/**
 * What goes to the panel as the answer. Fenced with its language so the
 * evaluator reads it as code rather than prose, and trailing blank lines trimmed.
 */
export function fencedAnswer(language: Language, code: string): string {
  return "```" + language + "\n" + code.replace(/\s+$/, "") + "\n```";
}

/**
 * Whether the question that was ASKED is a coding question. This, not the round it sits in, is what opens the
 * workspace: a round priced for coding that was served a behavioural question must not open an editor beside it.
 * (Today the engine asks the bank for verbal questions only and the bank has no coding ones, so nothing opens it;
 * that is the honest state, and it changes when a coding question is actually served.)
 */
export function isCodingQuestion(turn: { modality?: string | null; role?: string } | undefined): boolean {
  return Boolean(turn) && turn!.modality === "coding";
}

/**
 * The problem the panel set in this coding round: the first question the interviewer asked in it, not the follow-up
 * that is open now. The candidate keeps it in front of them while they code, as on a shared document.
 */
export function problemOf(
  transcript: {
    role: string;
    segment_index: number;
    question_id: string | null;
    probe_depth: number;
    retry?: boolean;
    question_text?: string | null;
    text: string;
  }[],
  segmentIndex: number | undefined,
): string {
  if (segmentIndex === undefined) return "";
  const turn = transcript.find(
    (t) => t.role === "interviewer" && t.segment_index === segmentIndex && t.question_id !== null && t.probe_depth === 0 && !t.retry,
  );
  return turn ? (turn.question_text || turn.text || "").trim() : "";
}
