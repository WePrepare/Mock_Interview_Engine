import { describe, expect, it } from "vitest";

import { pastedIn } from "./pasted";

const REPLY =
  "It is overfitting because the tree has memorised the training rows.\n\n1. Limit how deep the tree can grow. 2. Ask for more samples in each leaf.";

describe("how much of an answer was pasted", () => {
  it("counts what was pasted and is still there", () => {
    expect(pastedIn(REPLY, [REPLY], "")).toBeGreaterThan(REPLY.length * 0.8);
  });

  it("does not count a paste that was deleted or rewritten", () => {
    expect(pastedIn("The tree fits noise, so I would prune it.", [REPLY], "")).toBe(0);
  });

  it("counts the part that stayed when the rest was edited", () => {
    const edited = REPLY.replace("Limit how deep the tree can grow.", "I would cap the depth.");
    const count = pastedIn(edited, [REPLY], "");
    expect(count).toBeGreaterThan(0);
    expect(count).toBeLessThan(pastedIn(REPLY, [REPLY], ""));
  });

  it("does not count the student's own notes, or the same text twice", () => {
    expect(pastedIn(REPLY, [REPLY], `my notes: ${REPLY}`)).toBe(0);
    expect(pastedIn(REPLY, [REPLY, REPLY], "")).toBe(pastedIn(REPLY, [REPLY], ""));
  });

  it("does not count a pasted term", () => {
    expect(pastedIn("I would tune max_depth first.", ["max_depth"], "")).toBe(0);
  });
});
