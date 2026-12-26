import { describe, expect, it } from "vitest";

import { homeOf, jobTitle, offersCode, practisedLine, saidBy, seated } from "./rounds";

describe("the words on a job's practice page", () => {
  it("counts in words a person would use", () => {
    expect([0, 1, 2, 7].map(practisedLine)).toEqual([
      "Not practised yet",
      "Practised once",
      "Practised twice",
      "Practised 7 times",
    ]);
  });

  it("names the job with whatever the posting gave", () => {
    expect(jobTitle({ role: "Analyst", company: "Freshcart" })).toBe("Analyst at Freshcart");
    expect(jobTitle({ role: null, company: "Freshcart" })).toBe("Freshcart");
    expect(jobTitle({ role: null, company: null })).toBe("This job");
  });

  it("shows the server's sentence, not its status", () => {
    expect(saidBy(new Error("503: Try again in a minute."))).toBe("Try again in a minute.");
    expect(saidBy(new Error(""))).toBeNull();
    expect(saidBy("nothing")).toBeNull();
  });

  it("goes back to the job for its rounds, and to the setup page for the rest", () => {
    expect(homeOf({ round: "hr", jd_id: "j1" })).toBe("/mock/for/j1");
    expect(homeOf({ round: null, jd_id: "j1" })).toBe("/mock");
    expect(homeOf(undefined)).toBe("/mock");
  });

  it("introduces people in a discussion by their part in it, and by their job everywhere else", () => {
    const cards = [
      { id: "a", title: "Site Reliability Engineer" },
      { id: "b", title: "Senior Java Developer" },
    ];
    const titles = (round: string | null) => seated(cards, { round, plan: { panel: ["a", "b"] } }).map((c) => c.title);
    expect(titles("discussion")).toEqual(["Moderator", "In the discussion"]);
    expect(titles("hr")).toEqual(["Site Reliability Engineer", "Senior Java Developer"]);
    expect(seated(cards, undefined)).toEqual(cards);
  });

  it("offers a code box wherever a question could want code, and not in a round that is only talk", () => {
    expect(["hr", "roleplay", "discussion"].map((round) => offersCode({ round }))).toEqual([false, false, false]);
    expect(["work", "case", "resume", null].map((round) => offersCode({ round }))).toEqual([true, true, true, true]);
    expect(offersCode(undefined)).toBe(true);
  });
});
