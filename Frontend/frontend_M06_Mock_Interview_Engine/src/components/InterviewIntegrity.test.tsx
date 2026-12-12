import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import type { SessionStatus } from "../types";
import { InterviewIntegrity, type IntegrityWrapper } from "./InterviewIntegrity";

const interview = vi.hoisted(() => ({ status: "live" as SessionStatus }));
vi.mock("../api", () => ({
  useSession: () => ({ data: { candidate_id: "student", status: interview.status } }),
}));
vi.mock("@ai/core", () => ({
  Button: "button",
  candidateIdOf: () => "student",
  useSession: () => ({}),
}));
vi.mock("./InterviewStage", () => ({ InterviewStage: () => <div>Interview stage</div> }));

const Wrapper: IntegrityWrapper = ({ mode, scope, children, onDecline }) => (
  <div>
    <span>{mode} in {scope}</span>
    <button onClick={onDecline}>Decline</button>
    {children}
  </div>
);

afterEach(() => {
  cleanup();
  sessionStorage.clear();
  interview.status = "live";
});

it("only mounts Integrity after tracking is selected and unmounts it when the interview ends", () => {
  const room = <InterviewIntegrity sessionId="interview-1" Wrapper={Wrapper} />;
  const { rerender } = render(room);
  expect(screen.queryByText("Interview stage")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Proctored" }));
  expect(screen.getByText("proctored in interview-1")).toBeTruthy();
  interview.status = "ended";
  rerender(<InterviewIntegrity sessionId="interview-1" Wrapper={Wrapper} />);
  expect(screen.queryByText("proctored in interview-1")).toBeNull();
  expect(screen.getByText("Interview stage")).toBeTruthy();
});

it("returns to the mode picker after declining and bypasses Integrity in practice", () => {
  render(<InterviewIntegrity sessionId="interview-2" Wrapper={Wrapper} />);
  fireEvent.click(screen.getByRole("button", { name: "Proctored" }));
  fireEvent.click(screen.getByRole("button", { name: "Decline" }));
  fireEvent.click(screen.getByRole("button", { name: "Practice" }));
  expect(screen.queryByText("proctored in interview-2")).toBeNull();
  expect(screen.getByText("Interview stage")).toBeTruthy();
});
