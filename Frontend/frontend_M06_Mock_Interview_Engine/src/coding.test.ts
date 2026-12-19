/**
 * The seam between the interview and M07's coding workspace (`coding.ts`),
 * pinned without a browser: when the panel is asking for code, what the editor
 * is handed, and what goes back as the answer.
 */
import { describe, expect, it } from "vitest";

import { codingBufferId, codingRequestFromTurn, fencedAnswer, isCodingQuestion, problemOf } from "./coding";

describe("isCodingQuestion", () => {
  it("opens for a question that is itself a coding question", () => {
    expect(isCodingQuestion({ modality: "coding", role: "interviewer" })).toBe(true);
  });

  it("does not open for a verbal question, whatever round it sits in", () => {
    // The bug this pins: a coding round that was served a behavioural question opened an editor beside it.
    expect(isCodingQuestion({ modality: "verbal", role: "interviewer" })).toBe(false);
    expect(isCodingQuestion({ modality: "design" })).toBe(false);
  });

  it("does not open when nothing is asked, or the modality is not stated", () => {
    expect(isCodingQuestion(undefined)).toBe(false);
    expect(isCodingQuestion({})).toBe(false);
    expect(isCodingQuestion({ modality: null })).toBe(false);
  });
});

describe("codingBufferId", () => {
  it("is one editor per coding round, so a follow-up still sees the code on screen", () => {
    expect(codingBufferId("s1", 3)).toBe("s1:segment-3");
    expect(codingBufferId("s1", 3)).toBe(codingBufferId("s1", 3));
    expect(codingBufferId("s1", 4)).not.toBe(codingBufferId("s1", 3));
  });
});

describe("codingRequestFromTurn", () => {
  const base = { bufferId: "s1:segment-3", questionText: "Reverse a linked list.", title: "Linked lists" };

  it("carries the spoken question and no tests, so the editor opens without Run", () => {
    const r = codingRequestFromTurn({ ...base, aiAssisted: false });
    expect(r.question.prompt).toBe("Reverse a linked list.");
    expect(r.question.id).toBe("s1:segment-3");
    expect(r.question.tests).toEqual([]);
    expect(r.origin).toBe("interviewer");
    expect(r.reason).toMatch(/panel/i);
  });

  it("is a standard round unless the round is AI-assisted: assistance is a separate mode", () => {
    expect(codingRequestFromTurn({ ...base, aiAssisted: false }).mode).toBe("standard");
    expect(codingRequestFromTurn({ ...base, aiAssisted: true }).mode).toBe("ai_assisted");
  });
});

describe("fencedAnswer", () => {
  it("fences the code with its language so the evaluator reads code as code", () => {
    expect(fencedAnswer("python", "def f():\n    pass\n\n")).toBe("```python\ndef f():\n    pass\n```");
  });
});

describe("problemOf", () => {
  const turn = (over: Partial<Parameters<typeof problemOf>[0][number]>) => ({
    role: "interviewer",
    segment_index: 2,
    question_id: "q1",
    probe_depth: 0,
    text: "Intro. Reverse a linked list.",
    question_text: "Reverse a linked list.",
    ...over,
  });

  it("is the first question the panel asked in the round, not the follow-up open now", () => {
    const transcript = [
      turn({ segment_index: 1, question_text: "Something from an earlier round." }),
      turn({}),
      turn({ question_id: "q1", probe_depth: 1, question_text: "Now make it recursive." }),
    ];
    expect(problemOf(transcript, 2)).toBe("Reverse a linked list.");
  });

  it("is empty when there is no such question, or no round", () => {
    expect(problemOf([], 2)).toBe("");
    expect(problemOf([turn({})], undefined)).toBe("");
    expect(problemOf([turn({ role: "candidate" })], 2)).toBe("");
  });

  it("skips a practice retry of the question", () => {
    expect(problemOf([turn({ retry: true, question_text: "retry" }), turn({})], 2)).toBe("Reverse a linked list.");
  });
});
