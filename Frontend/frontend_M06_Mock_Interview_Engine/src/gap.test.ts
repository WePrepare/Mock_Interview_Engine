import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { beforeNextLine, heldUntil, LONGEST_GAP_MS, notBeforeFor, nowMs, useGap } from "./spokenRoom";
import type { Session, TurnView } from "./types";

/** One turn, with only what the gap reads. */
function turn(id: string, role: TurnView["role"], gap_ms = 0): TurnView {
  return { turn_id: id, role, text: id, gap_ms, probe_move: null, question_source: "m05_bank" } as unknown as TurnView;
}

function session(open: string | null, transcript: TurnView[], extra: Partial<Session> = {}): Session {
  return { status: "live", open_turn_id: open, transcript, questions_asked: 1, ...extra } as unknown as Session;
}

const q1 = turn("q1", "interviewer", 3000);
const a1 = turn("a1", "candidate");
const asked = session("q1", [q1]);
const next = (gap_ms: number) => session("q2", [q1, a1, turn("q2", "interviewer", gap_ms)], { questions_asked: 2 });

describe("notBeforeFor", () => {
  it("is never sooner than the line's own gap", () => {
    expect(notBeforeFor(10_000, turn("q2", "interviewer", 3000), undefined, "mock")).toBe(13_000);
    expect(notBeforeFor(10_000, turn("q2", "interviewer", 1500), undefined, "mock")).toBe(11_500);
  });
  it("is the interviewer's own silence when the line has no gap", () => {
    const at = notBeforeFor(10_000, turn("q2", "interviewer"), undefined, "mock") - 10_000;
    expect(at).toBeGreaterThanOrEqual(300);
    expect(at).toBeLessThanOrEqual(900);
  });
  it("is nothing when nothing was just answered", () => {
    expect(notBeforeFor(null, turn("q2", "interviewer", 3000), undefined, "mock")).toBe(0);
  });
});

describe("heldUntil and beforeNextLine", () => {
  it("counts from the student's last word", () => {
    expect(heldUntil(next(3000), 5_000)).toEqual({ turnId: "q2", until: 8_000 });
  });
  it("holds nothing without a gap, before any answer, or once it is over", () => {
    expect(heldUntil(next(0), 5_000)).toBeNull();
    expect(heldUntil(next(3000), null)).toBeNull();
    expect(heldUntil({ ...next(3000), status: "ended" } as Session, 5_000)).toBeNull();
  });
  it("shows the room as it was, with the answer in it", () => {
    const room = beforeNextLine(next(3000), asked);
    expect(room.transcript.map((t) => t.turn_id)).toEqual(["q1", "a1"]);
    expect(room.open_turn_id).toBe("q1");
    expect(room.questions_asked).toBe(1);
  });
});

describe("useGap", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });
  const room = () => renderHook(({ latest }) => useGap(latest), { initialProps: { latest: asked } });
  const pass = (ms: number) => act(() => void vi.advanceTimersByTime(ms));

  it.each([3000, 2500, 2000, 1500])("shows the next question %i ms after the last word, not before", (gap) => {
    const { result, rerender } = room();
    act(() => result.current.answered(nowMs()));
    pass(400); // the interviewer thought for 0.4 s: part of the gap, not on top of it
    rerender({ latest: next(gap) });
    expect(result.current.holding).toBe(true);
    pass(gap - 400 - 20);
    expect(result.current.shown?.transcript.map((t) => t.turn_id)).toEqual(["q1", "a1"]);
    expect(result.current.shown?.questions_asked).toBe(1);
    pass(40);
    expect(result.current.holding).toBe(false);
    expect(result.current.shown?.open_turn_id).toBe("q2");
    expect(result.current.openedAt()).toBeGreaterThan(0);
  });

  it("adds nothing when the interviewer took longer than the gap", () => {
    const { result, rerender } = room();
    act(() => result.current.answered(nowMs()));
    pass(3_200);
    rerender({ latest: next(3000) });
    expect(result.current.holding).toBe(false);
    expect(result.current.shown?.open_turn_id).toBe("q2");
  });

  it("never hides the question being answered", () => {
    const { result } = room();
    act(() => result.current.answered(nowMs()));
    expect(result.current.holding).toBe(false);
    expect(result.current.shown).toBe(asked);
  });

  it("holds a question once: the answer to it does not hide it again", () => {
    const { result, rerender } = room();
    act(() => result.current.answered(nowMs()));
    const second = next(1500);
    rerender({ latest: second });
    pass(1_600);
    expect(result.current.shown).toBe(second);
    act(() => result.current.answered(nowMs()));
    expect(result.current.holding).toBe(false);
    expect(result.current.shown).toBe(second);
  });

  it("shows a reloaded room at once", () => {
    const { result } = renderHook(() => useGap(next(3000)));
    expect(result.current.holding).toBe(false);
    expect(result.current.shown?.open_turn_id).toBe("q2");
  });

  it("does not show a line as it is written until the longest gap has passed", () => {
    const { result } = room();
    expect(result.current.mayPreview).toBe(true);
    act(() => result.current.answered(nowMs()));
    expect(result.current.mayPreview).toBe(false);
    pass(LONGEST_GAP_MS + 10);
    expect(result.current.mayPreview).toBe(true);
  });
});
