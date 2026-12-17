import { describe, expect, it } from "vitest";
import { MAX_DESIGN_CHARS, canvasOrigin, designAnswer, designUnavailableAnswer, designWorkspaceOf, frameUrl, savedMessage } from "./design";

const ws = { kind: "design", problem_id: "url-shortener", session_id: "s1", embed_url: "http://127.0.0.1:8108/#/s/s1?embed=1" };

describe("designWorkspaceOf", () => {
  it("opens for a design question that carries a room", () => {
    expect(designWorkspaceOf({ modality: "design", workspace: ws })?.session_id).toBe("s1");
  });
  it("does not open for a spoken question, a missing room or a malformed one", () => {
    expect(designWorkspaceOf({ modality: "verbal", workspace: ws })).toBeNull();
    expect(designWorkspaceOf({ modality: "design", workspace: null })).toBeNull();
    expect(designWorkspaceOf({ modality: "design", workspace: { kind: "design" } })).toBeNull();
    expect(designWorkspaceOf({ modality: "design", workspace: { ...ws, kind: "coding" } })).toBeNull();
    expect(designWorkspaceOf(undefined)).toBeNull();
  });
});

describe("frameUrl and canvasOrigin", () => {
  it("accepts http and https only", () => {
    expect(frameUrl("https://m08.example.com/#/s/1?embed=1")).toMatch(/^https:/);
    expect(frameUrl("javascript:alert(1)")).toBeNull();
    expect(frameUrl("data:text/html,<script>1</script>")).toBeNull();
    expect(frameUrl("not a url")).toBeNull();
  });
  it("gives the origin messages must come from", () => {
    expect(canvasOrigin(ws.embed_url)).toBe("http://127.0.0.1:8108");
    expect(canvasOrigin("javascript:1")).toBeNull();
  });
});

describe("savedMessage", () => {
  const ok = { source: "sdc", type: "design-saved", sessionId: "s1", nodes: 4, edges: 3 };
  it("reads a save message for this room", () => expect(savedMessage(ok, "s1")).toEqual({ nodes: 4, edges: 3 }));
  it("ignores other rooms, other senders and junk", () => {
    expect(savedMessage(ok, "s2")).toBeNull();
    expect(savedMessage({ ...ok, source: "other" }, "s1")).toBeNull();
    expect(savedMessage({ ...ok, nodes: "4" }, "s1")).toBeNull();
    expect(savedMessage(null, "s1")).toBeNull();
    expect(savedMessage("hello", "s1")).toBeNull();
  });
});

describe("designAnswer", () => {
  it("puts the student's words first and marks the design", () => {
    const a = designAnswer("  I would start with a cache.  ", "Client -> API -> DB");
    expect(a.startsWith("I would start with a cache.")).toBe(true);
    expect(a).toContain("My design, as drawn on the canvas:\nClient -> API -> DB");
  });
  it("says so when nothing is drawn", () => {
    expect(designAnswer("Talking first.", "  ")).toMatch(/Nothing is drawn on the canvas yet/);
    expect(designAnswer("Talking first.", null)).toMatch(/Nothing is drawn/);
  });
  it("cuts a huge design, never the student's words", () => {
    const a = designAnswer("my words", "x".repeat(MAX_DESIGN_CHARS + 500));
    expect(a.startsWith("my words")).toBe(true);
    expect(a).toContain("the rest of the design is cut");
    expect(a.length).toBeLessThan(MAX_DESIGN_CHARS + 200);
  });
  it("still sends the answer when the canvas cannot be read", () => {
    expect(designUnavailableAnswer("my words ")).toBe("my words\n\n(The canvas could not be read just now.)");
  });
});
