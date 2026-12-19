import { describe, expect, it } from "vitest";

import { keyRefusal } from "./startRefusal";

const apiError = (status: number, detail: string) =>
  Object.assign(new Error(`${status}: ${detail}`), { status });

describe("a start refused for want of a key", () => {
  it("is read as the sentence itself, without the status", () => {
    const said = "Interviews run on your own free Groq key, and none is saved yet. Add it in Settings.";
    expect(keyRefusal(apiError(409, said))).toBe(said);
  });

  it("is not any other conflict or failure", () => {
    expect(keyRefusal(apiError(409, "Another interview is already live."))).toBeNull();
    expect(keyRefusal(apiError(503, "The Groq key service is down"))).toBeNull();
    expect(keyRefusal(new Error("network"))).toBeNull();
    expect(keyRefusal(undefined)).toBeNull();
  });
});
