/**
 * The system-design canvas in the interview (M08).
 *
 * Like the coding workspace (`coding.ts`), it is not a page the student can open: it appears when the
 * panel asks a design question (the open question's own `modality` is `design`, and the turn carries
 * the room M06 opened for it). It stays through the follow-ups. The student draws and talks; what is
 * sent to the panel is their words plus the design as it stands, as text, so the panel probes
 * what is actually on the canvas and not only what was said about it.
 *
 * This file is the seam: pure functions, so it can be tested without a browser.
 */
import type { TurnView } from "./types";

export interface DesignWorkspace {
  kind: "design";
  problem_id: string;
  session_id: string;
  embed_url: string;
}

/** The room a turn opens, or null when it opens none (a spoken question, or a malformed workspace). */
export function designWorkspaceOf(turn: Pick<TurnView, "modality" | "workspace"> | undefined | null): DesignWorkspace | null {
  const w = turn?.workspace as Partial<DesignWorkspace> | null | undefined;
  if (!turn || turn.modality !== "design" || !w || w.kind !== "design") return null;
  if (typeof w.embed_url !== "string" || typeof w.session_id !== "string") return null;
  return w as DesignWorkspace;
}

/** Only an http(s) URL is ever put in a frame: a workspace value is data from another service. */
export function frameUrl(embedUrl: string): string | null {
  try {
    const u = new URL(embedUrl);
    return u.protocol === "http:" || u.protocol === "https:" ? u.toString() : null;
  } catch {
    return null;
  }
}

/** The origin messages from the canvas must come from. */
export function canvasOrigin(embedUrl: string): string | null {
  const url = frameUrl(embedUrl);
  return url ? new URL(url).origin : null;
}

export interface CanvasSaved {
  nodes: number;
  edges: number;
}

/** A canvas "saved" message, if `data` is one from the canvas for this room (M08 posts `{source:"sdc", ...}`). */
export function savedMessage(data: unknown, sessionId: string): CanvasSaved | null {
  const m = data as { source?: unknown; type?: unknown; sessionId?: unknown; nodes?: unknown; edges?: unknown } | null;
  if (!m || m.source !== "sdc" || m.type !== "design-saved" || m.sessionId !== sessionId) return null;
  if (typeof m.nodes !== "number" || typeof m.edges !== "number") return null;
  return { nodes: m.nodes, edges: m.edges };
}

/** The most that is added to one answer; the design text of a very large drawing is cut, not the student's words. */
export const MAX_DESIGN_CHARS = 6000;

/**
 * M08 prints every heading of its design text, "WRITTEN ANSWERS" included, even when the student wrote
 * nothing under it. A heading at the very end with nothing after it tells the panel nothing, so it goes.
 */
export function withoutEmptyTail(text: string): string {
  return text.replace(/\n+[A-Z][A-Z ]{2,}\s*$/, "").trimEnd();
}

/**
 * What goes to the panel as the answer: the student's own words, then the design. Marked so the
 * evaluator can tell what was said from what was drawn.
 */
export function designAnswer(spoken: string, designText: string | null): string {
  const said = spoken.trim();
  const drawn = withoutEmptyTail((designText ?? "").trim());
  if (!drawn) return `${said}\n\n(Nothing is drawn on the canvas yet.)`;
  const body = drawn.length > MAX_DESIGN_CHARS ? `${drawn.slice(0, MAX_DESIGN_CHARS)}\n… (the rest of the design is cut)` : drawn;
  return `${said}\n\n---\nMy design, as drawn on the canvas:\n${body}`;
}

/** When the design cannot be read at the moment of sending, the answer still goes, and says so. */
export function designUnavailableAnswer(spoken: string): string {
  return `${spoken.trim()}\n\n(The canvas could not be read just now.)`;
}
