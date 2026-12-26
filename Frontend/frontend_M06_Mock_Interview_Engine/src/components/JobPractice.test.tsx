/**
 * A job's practice page (2026-12-26) against the real API client, with `fetch`
 * answered here: every round with its count, starting one, one already open,
 * and what the host adds from the other modules.
 */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

import { OtherPracticeContext, type OtherPractice } from "../targets";
import type { SessionSummary } from "../types";
import { JobPractice } from "./JobPractice";

const JD = "11111111-1111-4111-8111-111111111111";
const ROUNDS = {
  jd_id: JD,
  company: "Learnly",
  role: "Inside Sales Associate",
  practised: 3,
  measured_by: ["communication"],
  rounds: [
    { id: "full", title: "Full interview", about: "A panel.", minutes: 30, practised: 1, last_at: null, last_session_id: null },
    { id: "hr", title: "HR round", about: "Why this job.", minutes: 10, practised: 2, last_at: new Date().toISOString(), last_session_id: "s9" },
    { id: "roleplay", title: "Role play", about: "They play someone.", minutes: 10, practised: 0, last_at: null, last_session_id: null },
  ],
};

function serve(history: Partial<SessionSummary>[] = [], create: { status: number; body: unknown } = { status: 201, body: { id: "new1", candidate_id: "c" } }) {
  const sent: { method: string; url: string; body: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      sent.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : null });
      const answer = url.includes("/interviews/rounds")
        ? { status: 200, body: ROUNDS as unknown }
        : url.includes("/by-candidate/")
          ? { status: 200, body: history as unknown }
          : url.endsWith("/v1/interviews") && method === "POST"
            ? create
            : { status: 200, body: {} };
      return Promise.resolve(
        new Response(JSON.stringify(answer.body), { status: answer.status, headers: { "Content-Type": "application/json" } }),
      );
    }),
  );
  return sent;
}

function show(others: OtherPractice[] = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <OtherPracticeContext.Provider value={others}>
        <MemoryRouter initialEntries={[`/mock/for/${JD}`]}>
          <Routes>
            <Route path="/mock/for/:jdId" element={<JobPractice jdId={JD} />} />
            <Route path="/mock/:sessionId/plan" element={<p>the plan page</p>} />
          </Routes>
        </MemoryRouter>
      </OtherPracticeContext.Provider>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows every round and how often each was done", async () => {
  serve();
  show();
  expect(await screen.findByText("Inside Sales Associate at Learnly")).toBeTruthy();
  expect(screen.getByText(/You've practised for it 3 times/)).toBeTruthy();
  expect(screen.getByText("Practised twice")).toBeTruthy();
  expect(screen.getByText("Not practised yet")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Last notes, today" }).getAttribute("href")).toBe("/mock/s9/report");
});

it("starts the round it says, for this job", async () => {
  const sent = serve();
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Start: Role play" }));
  expect(await screen.findByText("the plan page")).toBeTruthy();
  const made = sent.find((s) => s.method === "POST" && s.url.endsWith("/v1/interviews"));
  expect(made?.body).toEqual({ minutes: 10, mode: "practice", jd_id: JD, round: "roleplay" });
});

it("plans the full interview as it always was", async () => {
  const sent = serve();
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Like the real one" }));
  fireEvent.click(screen.getByRole("button", { name: "Practise again: Full interview" }));
  await screen.findByText("the plan page");
  expect(sent.find((s) => s.method === "POST" && s.url.endsWith("/v1/interviews"))?.body).toEqual({ minutes: 30, mode: "mock", jd_id: JD });
});

it("asks before ending an interview that is open", async () => {
  const sent = serve([{ id: "live1", status: "live", kind: "mock" }]);
  show();
  await waitFor(() => expect(sent.some((s) => s.url.includes("/by-candidate/"))).toBe(true));
  fireEvent.click(await screen.findByRole("button", { name: "Start: Role play" }));
  expect(sent.some((s) => s.method === "POST")).toBe(false);
  fireEvent.click(await screen.findByRole("button", { name: "End it and start this" }));
  await screen.findByText("the plan page");
  expect(sent.filter((s) => s.method === "POST").map((s) => s.url.replace(/^.*\/v1/, ""))).toEqual([
    "/interviews/live1/end",
    "/interviews",
  ]);
});

it("says why a round didn't start", async () => {
  serve([], { status: 409, body: { detail: "Add your own Groq key in Settings first." } });
  show();
  fireEvent.click(await screen.findByRole("button", { name: "Start: Role play" }));
  expect(await screen.findByText("Add your own Groq key in Settings first.")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Start: Role play" }).hasAttribute("disabled")).toBe(false);
});

it("counts what the other modules hold, from the host", async () => {
  serve();
  show([
    { key: "aptitude", label: "Aptitude", about: "Timed sets.", done: 4, to: "/aptitude" },
    { key: "comms", label: "Communication", about: "Drills.", done: null, to: "/communication", when: "communication" },
    { key: "code", label: "Live coding", about: "Problems.", done: 2, to: "/code", when: "coding" },
  ]);
  expect(await screen.findByText("Practised 4 times")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Communication" }).getAttribute("href")).toBe("/communication");
  expect(screen.queryByText("Live coding"), "this job tests no coding").toBeNull();
});
