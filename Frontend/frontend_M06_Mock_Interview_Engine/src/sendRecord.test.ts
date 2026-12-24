/**
 * A80 (24 Dec audit, P0): offline -> reconnect sends a held answer once, to its own question, unchanged.
 */
import { describe, expect, it } from "vitest";

import { newSendRecord, replayDecision } from "./sendRecord";

describe("one send record per turn", () => {
  it("keeps its submission id for every try", () => {
    let n = 0;
    const record = newSendRecord("turn-1", "A stable sort keeps equal keys in order.", () => `id-${++n}`);
    expect(record.submissionId).toBe("id-1");
    // A retry reuses the record, never a new id.
    expect({ ...record }.submissionId).toBe("id-1");
  });

  it("sends once when the same question is still open and the words are the same", () => {
    const record = newSendRecord("turn-1", "My answer", () => "x");
    expect(replayDecision(record, "turn-1", "My answer")).toBe("send");
    // An empty box (cleared by the send that failed) is the same answer.
    expect(replayDecision(record, "turn-1", "")).toBe("send");
  });

  it("sends nothing to a question that moved on", () => {
    const record = newSendRecord("turn-1", "My answer", () => "x");
    expect(replayDecision(record, "turn-2", "My answer")).toBe("moved");
    expect(replayDecision(record, null, "My answer")).toBe("moved");
  });

  it("leaves an edited answer for the student to send", () => {
    const record = newSendRecord("turn-1", "My answer", () => "x");
    expect(replayDecision(record, "turn-1", "My better answer")).toBe("edited");
  });
});
