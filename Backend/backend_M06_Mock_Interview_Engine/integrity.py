"""M18 follow-ups are supplemental. Their answers stay out of the scored interview."""

from __future__ import annotations

import os
from datetime import UTC
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from . import store
from .adapters.http import JSONClient
from .agents.strategist import ProbeStrategist
from .contracts import JUDGED_CATEGORIES, category_of
from .items import from_dict
from .models import IntegrityFollowup


class FollowupUnavailable(Exception):
    pass


def client() -> JSONClient:
    return JSONClient("M18", os.getenv("M18_BASE_URL", "http://127.0.0.1:8118"))


def context(row, integrity_session_id: UUID) -> dict:
    return {
        "session_id": str(integrity_session_id),
        "host_interview_id": str(row.id),
        "candidate_id": str(row.candidate_id),
    }


def _ladders(events):
    # The log records the actual question/answer pairing, including restarts and retries.
    answers = {event.turn_index: event for event in events if event.kind == "answer.received"}
    verdicts = {
        event.turn_index: event.payload for event in events if event.kind == "probe.decided"
    }
    first = None
    ordinal = 0
    for question in events:
        if question.kind != "question.asked":
            continue
        ordinal += 1
        details = question.payload
        if details.get("new_question"):
            first = None
        answer = answers.get(question.turn_index + 1)
        decision = verdicts.get(question.turn_index + 1, {})
        if (
            not answer
            or answer.payload.get("question_turn_id") != details.get("turn_id")
            or (decision.get("screen") or {}).get("injection")
            or details.get("retry")
            or details.get("deliberately_false")
        ):
            continue
        verdict = decision.get("verdict") or {}
        text = answer.payload["text"].strip()
        if not text:
            continue
        if (
            details.get("probe_depth", 0) == 0
            and verdict.get("source") == "model"
            and decision.get("category") == "correct"
        ):
            first = (details.get("concept_id"), answer, details.get("item"))
        elif (
            details.get("probe_depth") == 2
            and first
            and details.get("concept_id") == first[0]
            and details.get("concept_id")
            and first[2]
            and (
                decision.get("category") == "dont_know"
                or (
                    verdict.get("source") == "model"
                    and decision.get("category") == "incorrect"
                    and verdict.get("severity") == "fundamental"
                )
            )
        ):
            yield first, question, answer, ordinal


def _quote(event, started_at) -> dict:
    recorded_at = event.at if event.at.tzinfo else event.at.replace(tzinfo=UTC)
    started_at = started_at if started_at.tzinfo else started_at.replace(tzinfo=UTC)
    at = max(0, round((recorded_at - started_at).total_seconds() * 1000))
    return {
        "turn_id": event.payload["turn_id"],
        "text": event.payload["text"].strip()[:2000],
        "t_start_ms": at,
        "t_end_ms": at,
        "recorded_at": recorded_at.isoformat(),
    }


def next_followup(db, row, integrity_session_id: UUID):
    events = store.events_for(db, row.id)
    ordinal = sum(event.kind == "question.asked" for event in events)
    existing = list(
        db.exec(
            select(IntegrityFollowup)
            .where(
                IntegrityFollowup.session_id == row.id,
                IntegrityFollowup.integrity_session_id == integrity_session_id,
            )
            .order_by(IntegrityFollowup.due_at)
        ).all()
    )
    pending = next(
        (
            followup
            for followup in existing
            if not followup.delivered and ordinal <= followup.due_at + 1
        ),
        None,
    )
    if pending:
        return pending if ordinal >= pending.due_at else None
    seen = {str(followup.source_turn_id) for followup in existing}
    for first, question, answer, at_turn in _ladders(events):
        source_id = answer.payload["turn_id"]
        if source_id in seen or ordinal > at_turn + 4 or row.started_at is None:
            continue
        concept, opening_answer, item = first
        result = (
            client()
            .post(
                "/v1/integrity/probe-ladders",
                {
                    **context(row, integrity_session_id),
                    "concept": concept,
                    "depth_0_score": 4,
                    "depth_2_score": 1,
                    "depth_0": _quote(opening_answer, row.started_at),
                    "depth_2": _quote(answer, row.started_at),
                    "at_turn": at_turn,
                },
                service=True,
                accept=(404,),
            )
            .body
        )
        if not result.get("reprobe_at_turn"):
            continue
        probe_id = UUID(result["signal"]["id"])
        asked = question.payload.get("question_text") or question.payload["text"]
        pending = IntegrityFollowup(
            id=probe_id,
            session_id=row.id,
            integrity_session_id=integrity_session_id,
            source_turn_id=UUID(source_id),
            due_at=result["reprobe_at_turn"],
            item=item,
            prompt=(
                "Let's revisit an earlier question with a concrete example. "
                f"{asked} Walk me through your reasoning."
            ),
        )
        db.add(pending)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            pending = db.get(IntegrityFollowup, probe_id)
            if pending is None:
                raise
        return pending if ordinal >= pending.due_at else None
    return None


def answer_followup(db, row, followup: IntegrityFollowup, text: str, llm) -> None:
    if followup.delivered:
        return
    if followup.answered_well is None:
        if not text.strip():
            raise FollowupUnavailable("Answer the follow-up before continuing.")
        verdict = (
            ProbeStrategist(llm).decide(from_dict(followup.item), 2, followup.prompt, text).verdict
        )
        category = category_of(verdict)
        if category not in JUDGED_CATEGORIES or (
            verdict.source != "model" and category != "dont_know"
        ):
            raise FollowupUnavailable("The follow-up could not be assessed. Try again shortly.")
        db.exec(
            update(IntegrityFollowup)
            .where(IntegrityFollowup.id == followup.id, IntegrityFollowup.answered_well.is_(None))
            .values(answered_well=category == "correct")
        )
        db.commit()
        db.refresh(followup)
    client().post(
        "/v1/integrity/reprobe-outcomes",
        {
            **context(row, followup.integrity_session_id),
            "signal_id": str(followup.id),
            "answered_well": followup.answered_well,
        },
        service=True,
    )
    followup.delivered = True
    db.add(followup)
    db.commit()
