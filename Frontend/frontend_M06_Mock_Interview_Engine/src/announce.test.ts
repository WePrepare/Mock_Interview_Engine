/** What a screen reader hears when the interviewer speaks (announce.ts): each voice under its own name. */
import { describe, expect, it } from "vitest";

import { announcement } from "./announce";

const names: Record<string, string> = { sanjay: "Sanjay", priya: "Priya" };
const nameOf = (id: string) => names[id] ?? "Interviewer";

describe("announcement", () => {
  it("is nothing before the interviewer has said anything", () => {
    expect(announcement(undefined, nameOf, "Priya")).toBe("");
    expect(announcement({ text: "", speaker_id: "priya", parts: [] }, nameOf, "Priya")).toBe("");
  });

  it("names one person once when one person asked", () => {
    expect(announcement({ text: "Walk me through a hash map.", speaker_id: "priya", question_id: "q1" }, nameOf, "x")).toBe(
      "Priya asks: Walk me through a hash map.",
    );
    expect(
      announcement(
        { text: "Walk me through it.", speaker_id: "sanjay", question_id: "q2", parts: [{ speaker_id: "sanjay", text: "Walk me through it." }] },
        nameOf,
        "x",
      ),
    ).toBe("Sanjay asks: Walk me through it.");
  });

  it("gives a hand-over to the people who said it, not all to the last speaker", () => {
    const turn = {
      text: "Priya, over to you. Thanks, Sanjay.",
      speaker_id: "priya",
      parts: [
        { speaker_id: "sanjay", text: "Priya, over to you." },
        { speaker_id: "priya", text: "Thanks, Sanjay." },
      ],
    };
    expect(announcement(turn, nameOf, "x")).toBe("Sanjay says: Priya, over to you. Priya says: Thanks, Sanjay.");
  });

  it("joins a voice that spoke twice in a row", () => {
    const turn = {
      text: "Thanks. Next one.",
      speaker_id: "priya",
      parts: [
        { speaker_id: "priya", text: "Thanks." },
        { speaker_id: "priya", text: "Next one." },
      ],
    };
    expect(announcement(turn, nameOf, "x")).toBe("Priya says: Thanks. Next one.");
  });

  it("falls back to the interviewer's own name when the line names no speaker", () => {
    expect(announcement({ text: "Tell me about yourself." }, nameOf, "Priya")).toBe("Priya says: Tell me about yourself.");
  });

  it("says a goodbye, and asks only a question (21 Dec live run, #133)", () => {
    expect(announcement({ text: "That's time. Report's being prepared.", speaker_id: "priya" }, nameOf, "x")).toBe(
      "Priya says: That's time. Report's being prepared.",
    );
    expect(announcement({ text: "Any questions for us?", speaker_id: "priya" }, nameOf, "x")).toBe(
      "Priya asks: Any questions for us?",
    );
  });
});
