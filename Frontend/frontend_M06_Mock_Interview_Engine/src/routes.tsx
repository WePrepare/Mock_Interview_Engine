/**
 * M06 — routes.
 *
 * Under `/mock`, not at the index: Platform_Shell mounts these flat and
 * absolute beside four other modules, and M01 already hands out
 * `/mock/{session_id}` as the URL a defend drill lands on (its `DrillHandoff`
 * says M06 owns that shape).
 */

import { Navigate, Route, useParams } from "react-router-dom";

import { InterviewStage } from "./components/InterviewStage";
import { InterviewIntegrity, type IntegrityWrapper } from "./components/InterviewIntegrity";
import { JobPractice } from "./components/JobPractice";
import { PlanPreview } from "./components/PlanPreview";
import { MockHome } from "./components/MockHome";
import { QuestionLibrary } from "./components/QuestionLibrary";
import { SessionNotes } from "./components/SessionNotes";
import { SystemPage } from "./components/SystemPage";

function StageRoute({ integrity }: { integrity?: IntegrityWrapper }) {
  const { sessionId } = useParams();
  if (!sessionId) return <Navigate to="/mock" replace />;
  return integrity ? <InterviewIntegrity sessionId={sessionId} Wrapper={integrity} /> : <InterviewStage sessionId={sessionId} />;
}

function PlanRoute() {
  const { sessionId } = useParams();
  if (!sessionId) return <Navigate to="/mock" replace />;
  return <PlanPreview sessionId={sessionId} />;
}

function JobRoute() {
  const { jdId } = useParams();
  if (!jdId) return <Navigate to="/mock" replace />;
  return <JobPractice key={jdId} jdId={jdId} />;
}

function NotesRoute() {
  const { sessionId } = useParams();
  if (!sessionId) return <Navigate to="/mock" replace />;
  return <SessionNotes sessionId={sessionId} />;
}

export const createM06Routes = (integrity?: IntegrityWrapper) => (
  <Route key="m06">
    <Route path="/mock" element={<MockHome />} />
    <Route path="/mock/system" element={<SystemPage />} />
    <Route path="/mock/library" element={<QuestionLibrary />} />
    <Route path="/mock/for/:jdId" element={<JobRoute />} />
    <Route path="/mock/:sessionId/plan" element={<PlanRoute />} />
    <Route path="/mock/:sessionId" element={<StageRoute integrity={integrity} />} />
    <Route path="/mock/:sessionId/report" element={<NotesRoute />} />
  </Route>
);

export const m06Routes = createM06Routes();
