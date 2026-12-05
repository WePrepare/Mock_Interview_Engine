/**
 * `/v1/deps` as this screen reads it (`asOwnDeps` in api.ts).
 *
 * The bug this file exists for: served another module's answer, as the
 * production build's routing does, the interview screen called `.filter` on an
 * object and went blank, menu and all (Deployment_Analysis e2e, 2026-12-05).
 */
import { describe, expect, it } from "vitest";

import { asOwnDeps } from "./api";

const row = {
  module_id: "M02",
  name: "JD Parser & Coverage Planner",
  available: false,
  required: false,
  reason: "the coverage plan",
  on_missing: "This session isn't tailored to a job description",
};

describe("asOwnDeps", () => {
  it("keeps M06's own list as it is", () => {
    expect(asOwnDeps([row])).toEqual([row]);
  });

  it("reads another module's answer as no rows, not as its list", () => {
    const m13 = { module: "M13", dependencies: [{ ...row, module_id: "M05" }] };
    expect(asOwnDeps(m13)).toEqual([]);
  });

  it("takes M06's list from M06's own envelope", () => {
    expect(asOwnDeps({ module: "M06", dependencies: [row] })).toEqual([row]);
  });

  it("never throws on anything else", () => {
    for (const odd of [null, undefined, "down", 42, {}, { module: "M06" }]) {
      expect(asOwnDeps(odd)).toEqual([]);
    }
  });
});
