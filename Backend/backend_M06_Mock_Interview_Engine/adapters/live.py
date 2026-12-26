"""HTTP clients for the five upstreams, against their shipped routers.

Route and payload per call are cited in M06_REVIEW Part 1. Candidate-scoped
calls forward the student's identity (`access.identity_headers`) exactly as
M02 does when it calls M01; M04's service routes take `X-Service-Secret`.
"""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any
from uuid import UUID

from ..access import identity_headers
from .base import UpstreamUnavailable
from .http import JSONClient


class LiveCoveragePlanner:
    #: The plan is built once, at plan time, behind the preview's spinner — not
    #: on a turn. M02's first plan for a posting does real work (mastery from
    #: M04, availability from M05) and took longer than the 3 s a turn's call
    #: is allowed: the first live run of the full chain (2026-10-02) planned
    #: every session on the even split, with "the planner is offline" shown to
    #: a student whose planner was up. A turn's budget is for turns.
    PLAN_TIMEOUT_S = 20.0

    def __init__(self, base_url: str):
        self.http = JSONClient("M02", base_url)

    def plan(self, jd_id: UUID, candidate_id: UUID, minutes: int) -> dict[str, Any]:
        return self.http.post(
            f"/v1/jds/{jd_id}/plan/{candidate_id}",
            {"minutes": minutes},
            headers=identity_headers(candidate_id),
            timeout_s=self.PLAN_TIMEOUT_S,
        ).body

    def job_description(self, jd_id: UUID, candidate_id: UUID | None = None) -> dict[str, Any]:
        headers = identity_headers(candidate_id) if candidate_id else None
        return self.http.get(f"/v1/jds/{jd_id}", headers=headers).body

    def from_drive(self, company_id: UUID, drive_id: str, candidate_id: UUID) -> dict[str, Any]:
        # A plan's budget, not a turn's: M02 asks M15 for the drive and M04 for
        # the concepts before it answers, the first time a drive is asked for.
        response = self.http.post(
            "/v1/jds/from-drive",
            {"company_id": str(company_id), "drive_id": drive_id},
            headers=identity_headers(candidate_id),
            accept=(404, 422, 503),
            timeout_s=self.PLAN_TIMEOUT_S,
        )
        if response.status >= 400:
            body = response.body if isinstance(response.body, dict) else {}
            return {"detail": str(body.get("detail") or f"M02 answered {response.status}.")}
        return response.body

    def requirements(self, jd_id: UUID, candidate_id: UUID) -> list[dict[str, Any]]:
        """Each requirement with its `concept_ids` and `measured_by`.

        The plan names requirement ids; this is what turns them into the
        concepts M05 selects on and the modality M06 has to be able to serve.
        M02 resolved those against the same ontology M05 uses, so there is
        nothing to translate — only to look up.
        """
        body = self.http.get(
            f"/v1/jds/{jd_id}/requirements/{candidate_id}",
            headers=identity_headers(candidate_id),
            timeout_s=self.PLAN_TIMEOUT_S,
        ).body
        return list((body or {}).get("requirements") or [])

    def record_coverage(
        self,
        session_id: UUID,
        candidate_id: UUID,
        *,
        jd_id: UUID,
        requirement_id: str,
        state: str,
        turn_id: UUID | None,
    ) -> dict[str, Any]:
        return self.http.post(
            f"/v1/coverage/{session_id}/{candidate_id}",
            {
                "jd_id": str(jd_id),
                "requirement_id": requirement_id,
                "state": state,
                "turn_id": str(turn_id) if turn_id else None,
            },
            headers=identity_headers(candidate_id),
        ).body

    def session_coverage(self, session_id: UUID, candidate_id: UUID) -> dict[str, Any]:
        return self.http.get(
            f"/v1/coverage/{session_id}/{candidate_id}",
            headers=identity_headers(candidate_id),
        ).body


class LiveMemory:
    def __init__(self, base_url: str):
        self.http = JSONClient("M04", base_url)

    def profile_summary(self, candidate_id: UUID, session_id: UUID) -> dict[str, Any]:
        return self.http.get(
            f"/v1/candidates/{candidate_id}/profile-summary",
            query={"session_id": str(session_id)},
            service=True,
            # The secret says M06 is calling; the student says for whom. M04
            # guards every candidate route on the second since 2026-09-23.
            headers=identity_headers(candidate_id),
        ).body

    def concept(self, concept_id: str) -> dict[str, Any] | None:
        """The public ontology: no candidate in it, so no identity to forward."""
        response = self.http.get(f"/v1/concepts/{concept_id}", accept=(404,))
        return None if response.status == 404 else response.body

    def posterior(self, candidate_id: UUID, concepts: list[str]) -> dict[str, float]:
        if not concepts:
            return {}
        body = self.http.get(
            "/v1/skill-graph/theta",
            query={"candidate": str(candidate_id), "concepts": ",".join(concepts)},
            service=True,
            headers=identity_headers(candidate_id),
        ).body
        # A resolved concept with nothing measured comes back as theta=None,
        # never 0.0 (M04 AC-4.2). Dropping it here keeps it that way: M05
        # seeds an absent concept at the prior, which is the honest belief.
        return {
            concept: float(row["theta"])
            for concept, row in (body or {}).get("per_topic", {}).items()
            if row.get("theta") is not None
        }

    def register_artifact(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Store the answer text M13's evidence quotes (M04 §5.1).

        A service route: M06 is writing on a student's behalf with no student
        in the room. `X-Service-Secret` says M06 is the caller; the forwarded
        identity says which student, and M04's guard checks it. 200 and 201 are
        both success — the second means the turn was already registered, which
        a retry should be.
        """
        return (
            self.http.post(
                f"/v1/candidates/{payload['candidate_id']}/artifacts",
                payload,
                service=True,
                headers=identity_headers(payload["candidate_id"]),
            ).body
            or {}
        )

    def coursework(self, candidate_id: UUID) -> dict[str, Any]:
        """What the student's courses have taught so far (M04, 2026-10-13):
        this semester's ticked courses, then every earlier semester's, with
        `studied_concepts` their union, freshest first. Empty for a student
        who has not said their programme or semester."""
        return (
            self.http.get(
                f"/v1/candidates/{candidate_id}/coursework",
                service=True,
                headers=identity_headers(candidate_id),
            ).body
            or {}
        )

    def consent(self, candidate_id: UUID, purpose: str) -> UUID | None:
        """The consent id M13 cites on every observation it writes.

        M06 resolves this at session start rather than at scoring time,
        because consent is a fact about the session, not about the score.
        Until M04 grew this route (2026-09-20) it returned None on every
        session, which was honest and also meant no scored answer ever moved
        a student's skill graph.

        404 or an empty list means "not recorded", not "M04 is down": the
        module answered. A student with no consent runs an interview that is
        scored and says so in the report — it just does not update anything.
        """
        response = self.http.get(
            f"/v1/candidates/{candidate_id}/consent",
            query={"purpose": purpose},
            headers=identity_headers(candidate_id),
            accept=(404,),
        )
        rows = response.body if isinstance(response.body, list) else []
        for row in rows:
            if row.get("active") and row.get("consent_id"):
                return UUID(str(row["consent_id"]))
        return None


#: A question approved or withdrawn in review shows in new plans within this.
SERVES_TTL_S = 300.0
#: Whom the bank is asked for when the answer is to hold for every student.
NOBODY = UUID(int=0)


class LiveQuestions:
    def __init__(self, base_url: str):
        self.http = JSONClient("M05", base_url)
        self._serves: dict[tuple, tuple[float, bool]] = {}

    def select(self, request: dict[str, Any]) -> dict[str, Any] | None:
        response = self.http.post(
            "/v1/questions/select",
            request,
            accept=(409,),
            headers=identity_headers(request["candidate_id"]),
        )
        return None if response.status == 409 else response.body

    def serves(self, request: dict[str, Any]) -> bool:
        """Whether the bank has anything for this round type in this much time.

        Asked once per round type for every plan, and nearly always the same for everybody:
        a student's level orders the items, it does not remove any. So what the bank has for
        anybody is remembered. Two hundred students setting up together asked it a few
        thousand times and waited half a minute for each other (25 Dec 2026 load test).

        An item can also be written for one student alone. The remembered question is asked
        for nobody in particular, so such an item never counts for somebody else, and when
        the shared bank has nothing the student's own is still asked for, every time.

        `preview`: nothing is asked of anybody here, so M05 must not count it as a use.
        """
        request = {**request, "preview": True}
        key = (
            request.get("round_type"),
            request.get("time_remaining_s"),
            tuple(request.get("modality_allowed") or ()),
            bool(request.get("allow_drafts")),
        )
        kept = self._serves.get(key)
        now = time.monotonic()
        if kept is None or now - kept[0] > SERVES_TTL_S:
            shared = {k: v for k, v in request.items() if k != "theta_provisional"}
            shared |= {"candidate_id": str(NOBODY), "session_id": str(NOBODY)}
            kept = self._serves[key] = (now, self.select(shared) is not None)
        return kept[1] or self.select(request) is not None

    def question(self, question_id: UUID) -> dict[str, Any]:
        # As a module: the key points and follow-ups the interviewer probes
        # against are M05's answer key, served only with the platform secret
        # (Platform_Core v0.12.0). A browser gets the stem alone.
        return self.http.get(f"/v1/questions/{question_id}", service=True).body

    def tracks(self) -> dict[str, Any]:
        return self.http.get("/v1/bank/tracks").body or {}

    def topics(self, question_ids: list[UUID]) -> dict[str, Any]:
        body = {"question_ids": [str(q) for q in question_ids]}
        return self.http.post("/v1/bank/topics", body, service=True).body or {}

    def seed(
        self,
        session_id: UUID,
        candidate_id: UUID,
        posterior: dict[str, float],
        snapshot_id: str,
    ) -> dict[str, Any]:
        return self.http.post(
            f"/v1/sessions/{session_id}/theta/seed",
            {"candidate_id": str(candidate_id), "posterior": posterior, "snapshot_id": snapshot_id},
            headers=identity_headers(candidate_id),
        ).body

    def observe(
        self,
        session_id: UUID,
        concept_id: str,
        outcome: dict[str, Any],
        candidate_id: UUID | None = None,
    ) -> float | None:
        # M05's session routes answer only the session's owner (its
        # Platform_Core v0.11.0 guard), so the student is forwarded here as it
        # is on `select` and `seed`.
        response = self.http.post(
            f"/v1/sessions/{session_id}/theta/observe",
            {"concept_id": concept_id, "outcome": outcome},
            accept=(404,),
            headers=identity_headers(candidate_id) if candidate_id else None,
        )
        if response.status == 404:
            # M05 restarted and lost its in-memory session. The engine
            # re-seeds; nothing about the student is wrong.
            raise UpstreamUnavailable("M05", "session not seeded")
        value = (response.body or {}).get("theta_provisional")
        return float(value) if value is not None else None

    def close(
        self,
        session_id: UUID,
        posterior: dict[str, float],
        candidate_id: UUID | None = None,
    ) -> dict[str, Any]:
        response = self.http.post(
            f"/v1/sessions/{session_id}/close",
            {"posterior": posterior},
            accept=(404,),
            headers=identity_headers(candidate_id) if candidate_id else None,
        )
        return response.body if response.status != 404 else {"closed": False}

    def flag(self, question_id: UUID, reason: str, note: str, candidate_id: UUID) -> dict[str, Any]:
        return self.http.post(
            f"/v1/questions/{question_id}/flag",
            {"reason": reason, "note": note, "candidate_id": str(candidate_id)},
            # M05 refuses an anonymous flag, and one made for somebody else.
            headers=identity_headers(candidate_id),
        ).body


class LiveEvaluator:
    #: M13 scores synchronously; the outbox drainer can afford to wait.
    TIMEOUT_S = 60.0

    def __init__(self, base_url: str):
        self.http = JSONClient("M13", base_url, timeout_s=self.TIMEOUT_S)

    def evaluate(self, request: dict[str, Any]) -> dict[str, Any]:
        # M13 checks the student its body names (its Platform_Core v0.11.0
        # guard, 2026-10-02), so the outbox forwards that student — replayed
        # later by a worker, the student is still the one asking.
        headers = (
            identity_headers(request["candidate_id"]) if request.get("candidate_id") else {}
        )
        if request.get("package") is not None:
            # A design round's question rides with the request, so M13 takes it only from the
            # module that holds this key (never sent for any other round).
            key = os.environ.get("M06_M13_SERVICE_KEY", "")
            headers = {**headers, "X-M06-M13-Service-Key": key}
        return self.http.post("/v1/evaluations", request, headers=headers or None).body

    def rubrics(self) -> list[dict[str, Any]]:
        return list((self.http.get("/v1/rubrics", timeout_s=3.0).body or {}).get("rubrics", []))

    def ensembles(self) -> list[dict[str, Any]]:
        return list((self.http.get("/v1/ensembles", timeout_s=3.0).body or {}).get("ensembles", []))

    def evaluation(self, turn_id: UUID, candidate_id: UUID | None = None) -> dict[str, Any] | None:
        response = self.http.get(
            f"/v1/evaluations/{turn_id}",
            accept=(404,),
            timeout_s=3.0,
            headers=identity_headers(candidate_id) if candidate_id else None,
        )
        return None if response.status == 404 else response.body

    def calibration(self) -> dict[str, Any]:
        return self.http.get("/v1/calibration", timeout_s=3.0).body or {}


class LiveResumes:
    def __init__(self, base_url: str):
        self.http = JSONClient("M01", base_url)

    def resumes_for(self, candidate_id: UUID) -> list[dict[str, Any]]:
        return list(
            self.http.get(
                f"/v1/resumes/candidate/{candidate_id}", headers=identity_headers(candidate_id)
            ).body
            or []
        )

    def claims(self, resume_id: UUID, candidate_id: UUID) -> dict[str, Any]:
        return self.http.get(
            f"/v1/resumes/{resume_id}/claims", headers=identity_headers(candidate_id)
        ).body


__all__ = [
    "LiveCoveragePlanner",
    "LiveEvaluator",
    "LiveMemory",
    "LiveQuestions",
    "LiveResumes",
]


class LiveGoals:
    """M22. The blueprint is read as the student (it names their goal)."""

    def __init__(self, base_url: str):
        self.http = JSONClient("M22", base_url)

    def blueprint(self, config_id: str, candidate_id: UUID, minutes: int) -> dict[str, Any] | None:
        response = self.http.get(
            f"/v1/goals/configs/{config_id}/blueprint",
            query={"minutes": str(minutes)},
            headers=identity_headers(candidate_id),
            accept=(404, 403),
        )
        return response.body if response.status == 200 else None

    def context(self, candidate_id: UUID) -> dict[str, Any] | None:
        """The student's Goal Context (2026-11-13): their goals, each with the
        tracks its interview is made of and the open competencies in each."""
        response = self.http.get(
            f"/v1/goals/context/{candidate_id}",
            headers=identity_headers(candidate_id),
            accept=(404, 403),
        )
        return response.body if response.status == 200 else None



class LiveSystemDesign:
    """M08's HTTP API. The interviewer routes need M08's interviewer key, which this
    module holds as `M08_INTERVIEWER_TOKEN` and never sends to a browser."""

    #: A first design round is a mid-level problem unless told otherwise: level 1 is a warm-up,
    #: level 4 is a specialist's question.
    DEFAULT_LEVEL = 2

    def __init__(self, base_url: str):
        token = os.environ.get("M08_INTERVIEWER_TOKEN", "")
        #: Without the key M08 refuses every interviewer route, so no room can be opened:
        #: `live_upstreams` then counts M08 as away, and no design round is planned.
        self.has_key = bool(token)
        auth = {"Authorization": f"Bearer {token}"} if token else {}
        self.http = JSONClient("M08", base_url, headers=auth)
        self.level = int(os.environ.get("M08_DESIGN_LEVEL") or self.DEFAULT_LEVEL)

    def pick_item(
        self, *, seed: str, exclude: list[str], level: int | None = None
    ) -> dict[str, Any] | None:
        problems = self.http.get("/api/problems", query={"level": level or self.level}).body
        ids = sorted(str(p["id"]) for p in problems if str(p["id"]) not in set(exclude))
        if not ids:
            return None
        chosen = ids[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(ids)]
        return self.http.get(f"/api/agent/problems/{chosen}/interview-item").body

    def open_session(self, problem_id: str, candidate_id: str) -> dict[str, str]:
        body = self.http.post(
            "/api/agent/sessions",
            {"problemId": problem_id, "candidateId": candidate_id, "mode": "interview"},
        ).body
        return {"session_id": str(body["session"]["id"]), "embed_url": str(body["embedUrl"])}

    def handoff(self, session_id: str, *, score: bool = False) -> dict[str, Any]:
        return self.http.get(
            f"/api/agent/sessions/{session_id}/handoff",
            query={"score": "1" if score else None},
            # Scoring can call M08's grader; a turn's budget is not enough for it.
            timeout_s=30.0 if score else None,
        ).body

    def erase_candidate(self, candidate_id: str) -> int:
        body = self.http.request("DELETE", f"/api/agent/candidates/{candidate_id}").body
        return int(body["deleted"]["sessions"])
