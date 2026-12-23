import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { SessionStatus } from "../types";
import { InterviewIntegrity, type IntegrityWrapper } from "./InterviewIntegrity";

const interview = vi.hoisted(() => ({ status: "live" as SessionStatus, post: vi.fn() }));
vi.mock("../api", () => ({
  useSession: () => ({ data: { candidate_id: "student", status: interview.status, open_turn_id: "turn" } }),
}));
vi.mock("@ai/core", () => ({
  Button: "button",
  api: { post: interview.post },
  candidateIdOf: () => "student",
  useSession: () => ({}),
}));
vi.mock("./InterviewStage", () => ({ InterviewStage: () => <div>Interview stage</div> }));

const Wrapper: IntegrityWrapper = ({ mode, scope, children, onDecline }) => (
  <div>
    <span>{mode} in {scope}</span>
    <button onClick={onDecline}>Decline</button>
    {children(async () => null, "integrity-session")}
  </div>
);

function show(sessionId: string) {
  const client = new QueryClient();
  const room = () => (
    <QueryClientProvider client={client}>
      <InterviewIntegrity sessionId={sessionId} Wrapper={Wrapper} />
    </QueryClientProvider>
  );
  const result = render(room());
  return () => result.rerender(room());
}

beforeEach(() => interview.post.mockReset().mockResolvedValue(null));

afterEach(() => {
  cleanup();
  localStorage.clear();
  interview.status = "live";
});

it("opens in Practice, and only mounts Integrity after tracking is chosen; unmounts it when the interview ends", () => {
  const rerender = show("interview-1");
  // A23 (24 Dec audit): Practice by default, nothing between Start and the first question.
  expect(screen.getByText("Interview stage")).toBeTruthy();
  expect(screen.getByText(/What we note: nothing about your window/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  fireEvent.click(screen.getByRole("button", { name: "Proctored" }));
  expect(screen.getByText("proctored in interview-1")).toBeTruthy();
  interview.status = "ended";
  rerender();
  expect(screen.queryByText("proctored in interview-1")).toBeNull();
  expect(screen.getByText("Interview stage")).toBeTruthy();
});

it("returns to Practice after declining tracking, and bypasses Integrity there", () => {
  show("interview-2");
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  fireEvent.click(screen.getByRole("button", { name: "Proctored" }));
  fireEvent.click(screen.getByRole("button", { name: "Decline" }));
  expect(screen.queryByText("proctored in interview-2")).toBeNull();
  expect(screen.getByText("Interview stage")).toBeTruthy();
});

it("asks a due follow-up and sends the answer through the separate Integrity endpoint", async () => {
  interview.post.mockResolvedValueOnce({ id: "flag", prompt: "Walk through a collision." })
    .mockResolvedValueOnce(undefined);
  show("interview-3");
  fireEvent.click(screen.getByRole("button", { name: "Change" }));
  fireEvent.click(screen.getByRole("button", { name: "Proctored" }));
  expect(await screen.findByText("Walk through a collision.")).toBeTruthy();
  fireEvent.change(screen.getByRole("textbox", { name: "Your answer" }), { target: { value: "Compare the keys." } });
  fireEvent.click(screen.getByRole("button", { name: "Continue interview" }));
  await waitFor(() => expect(interview.post).toHaveBeenLastCalledWith("/v1/interviews/interview-3/integrity-followup/answer", {
    integrity_session_id: "integrity-session", followup_id: "flag", text: "Compare the keys.",
  }));
});
