import { describe, expect, it } from "vitest";

import { homeOf, jobTitle, practisedLine, saidBy } from "./rounds";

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
});
