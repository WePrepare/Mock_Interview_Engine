import { describe, expect, it } from "vitest";

import { startLabel, trackSubtitle, trackTitle } from "./planCopy";

const part = (kind: string, title: string, types: string[]) => ({ kind, title, rubric_round_types: types });

describe("trackTitle", () => {
  it("names the track by its own part, not by the warm-up that shares its round type", () => {
    const segments = [
      part("warmup", "Warm-up", ["dsa_verbal"]),
      part("technical", "DSA Verbal", ["dsa_verbal"]),
      part("closing", "Your questions", ["dsa_verbal"]),
    ];
    expect(trackTitle("dsa_verbal", segments)).toBe("DSA Verbal");
  });

  it("falls back to the track id, readable, when only the warm-up carries it", () => {
    expect(trackTitle("applied_ai_verbal", [part("warmup", "Warm-up", ["applied_ai_verbal"])])).toBe("applied ai");
  });
});

describe("trackSubtitle", () => {
  it("reads as one sentence with and without the resume part", () => {
    expect(trackSubtitle("DSA Verbal", false)).toBe("Every question comes from DSA Verbal, the track you picked.");
    expect(trackSubtitle("DSA Verbal", true)).toBe(
      "The questions come from DSA Verbal, the track you picked, plus a part on your resume.",
    );
  });
});

describe("startLabel", () => {
  it("follows the intensity the student set", () => {
    expect(startLabel("practice")).toBe("Start practice interview");
    expect(startLabel("mock")).toBe("Start mock interview");
    expect(startLabel("final_boss")).toBe("Start final boss interview");
    expect(startLabel("real_drive")).toBe("Start real-drive interview");
  });
});
