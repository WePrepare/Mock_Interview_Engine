import { describe, expect, it } from "vitest";

import { waitBeforeFirstWord, wordTimings } from "./spokenRoom";

describe("waitBeforeFirstWord", () => {
  it("is the time from the question's end to the first word", () => {
    expect(waitBeforeFirstWord(10_000, 12_400)).toBe(2400);
  });
  it("is zero, a real measurement, when they began at once", () => {
    expect(waitBeforeFirstWord(10_000, 10_000)).toBe(0);
  });
  it("is zero when they spoke over the end of the question", () => {
    expect(waitBeforeFirstWord(10_000, 9_000)).toBe(0);
  });
  it("is absent when the room does not know when listening began", () => {
    expect(waitBeforeFirstWord(null, 12_400)).toBeUndefined();
  });
});

describe("wordTimings", () => {
  it("keeps the word and its times, and drops the confidence", () => {
    const heard = [{ word: "I", start_ms: 900, end_ms: 1000, confidence: 0.9 }];
    expect(wordTimings(heard)).toEqual([
      { word: "I", start_ms: 900, end_ms: 1000 },
    ]);
  });
  it("is absent when there are no words", () => {
    expect(wordTimings([])).toBeUndefined();
    expect(wordTimings(undefined)).toBeUndefined();
  });
  it("sends at most what M06 accepts", () => {
    const many = Array.from({ length: 6000 }, (_, i) => ({ word: "w", start_ms: i, end_ms: i + 1, confidence: 1 }));
    expect(wordTimings(many)).toBeUndefined();
  });
});
