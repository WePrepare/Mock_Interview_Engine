"""Faults found on 25 December 2026 while checking a hundred facts about this module.

* Every question between 60% and 85% of an interview was the "one harder question".
* Looking ahead for the next question counted as asking it.
* A topic waiting to be asked again was never asked for.
* A goal service away for a second cost an interview its goal line for good.
* "Delete everything" left what was written about a student's own resume.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from backend_M06_Mock_Interview_Engine import router as router_module
from backend_M06_Mock_Interview_Engine import store
from backend_M06_Mock_Interview_Engine.adapters.fixtures import FixtureMemory
from backend_M06_Mock_Interview_Engine.adapters.live import LiveQuestions
from backend_M06_Mock_Interview_Engine.models import InterviewSession, QBankAnswer, SessionEvent
from backend_M06_Mock_Interview_Engine.qbank import answers, collect
from backend_M06_Mock_Interview_Engine.qbank.book import prepare
from backend_M06_Mock_Interview_Engine.state import InvalidTransition

from .conftest import student
from .stubs import BankQuestions
from .test_engine import make
from .test_replan import StretchBank


class Remembering(FixtureMemory):
    """M04 with topics waiting to be asked again."""

    waiting = ("concept:deadlocks", "concept:hashing")

    def profile_summary(self, candidate_id, session_id):
        summary = super().profile_summary(candidate_id, session_id)
        retests = [{"concept_id": c, "reason": "dispute"} for c in self.waiting]
        return {**summary, "payload": {**summary["payload"], "retests": retests}}


def started(db, **upstreams):
    engine = make(db, **upstreams)
    row, _ = store.create_session(
        engine.db, candidate_id=uuid.uuid4(), kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    return engine, row


def asked(bank):
    """The requests made for a question that was then asked."""
    return [r for r in bank.requests if "stretch_used" in r and not r.get("preview")]


def test_m05_is_told_when_the_harder_question_was_asked(db):
    bank = StretchBank()
    engine, row = started(db, m05=bank)
    assert asked(bank)[0]["stretch_used"] is False
    assert engine.state(row.id).stretch_asked is True
    state = engine.state(row.id)
    request = engine._bank_request(engine.row(row.id), state, state.started_at)
    assert request["stretch_used"] is True


def test_an_ordinary_question_leaves_the_harder_one_to_come(db):
    bank = BankQuestions()
    engine, row = started(db, m05=bank)
    assert engine.state(row.id).stretch_asked is False


def test_looking_ahead_is_not_asking(db):
    bank = BankQuestions()
    engine, row = started(db, m05=bank)
    before = len(bank.requests)
    engine.upcoming(row.id)
    ahead = bank.requests[before:]
    assert ahead and all(r["preview"] is True for r in ahead)
    assert all("preview" not in r for r in asked(bank)), "the question itself is a real use"


def test_checking_what_the_bank_holds_is_not_asking(monkeypatch):
    sent = []
    bank = LiveQuestions("http://127.0.0.1:1")
    monkeypatch.setattr(bank, "select", lambda request: sent.append(request))
    ask = {"candidate_id": "a", "round_type": "dsa_verbal", "time_remaining_s": 900}
    assert bank.serves(ask) is False
    assert len(sent) == 2 and all(r["preview"] is True for r in sent)


def test_a_topic_waiting_to_be_asked_again_is_asked_for(db):
    bank = BankQuestions()
    engine, row = started(db, m05=bank, m04=Remembering())
    assert engine.state(row.id).retest_concepts == list(Remembering.waiting)
    debt = asked(bank)[0]["coverage_debt"]
    assert debt.get("concept:deadlocks") == 1.0


def test_a_topic_already_asked_is_no_longer_owed(db):
    bank = BankQuestions()
    engine, row = started(db, m05=bank, m04=Remembering())
    state = engine.state(row.id)
    first = next(t for t in state.transcript if t.role == "interviewer" and t.question_id)
    state.retest_concepts = [first.concept_id, "concept:deadlocks"]
    segment = state.plan.segments[-1].model_copy(update={"concept_ids": []})
    debt = engine._bank_request(engine.row(row.id), state, state.started_at, segment)[
        "coverage_debt"
    ]
    assert debt == {"concept:deadlocks": 1.0}


def test_the_goal_line_comes_back_with_the_goal_service():
    router_module._GOAL_LINES.clear()
    goal = {
        "title": "Backend Developer",
        "role": "Backend Developer",
        "competencies": [{"concept_id": "concept:hashing", "name": "Hashing", "status": "open"}],
    }
    answers_ = [ConnectionError("away"), {"goals": [goal]}]

    def context(_candidate):
        found = answers_.pop(0)
        if isinstance(found, Exception):
            raise found
        return found

    upstreams = SimpleNamespace(m22=SimpleNamespace(context=context))
    built = SimpleNamespace(
        questions=[SimpleNamespace(concept_id="concept:hashing", topic="Hashing")]
    )
    session = uuid.uuid4()
    assert router_module._goal_line(upstreams, uuid.uuid4(), session, built) is None
    assert "Hashing" in router_module._goal_line(upstreams, uuid.uuid4(), session, built)
    assert "Hashing" in router_module._goal_line(upstreams, uuid.uuid4(), session, built), "kept"


def test_the_goal_lines_kept_are_bounded(monkeypatch):
    router_module._GOAL_LINES.clear()
    monkeypatch.setattr(router_module, "_GOAL_LINES_KEPT", 3)
    built = SimpleNamespace(questions=[])
    for _ in range(10):
        router_module._goal_line(SimpleNamespace(m22=None), uuid.uuid4(), uuid.uuid4(), built)
    assert len(router_module._GOAL_LINES) == 3
    router_module._GOAL_LINES.clear()


def _question(session_id, seq, *, source, stem, qid=None, move=None):
    item = {"question_id": qid, "stem": stem, "source": source}
    return SessionEvent(
        session_id=session_id,
        seq=seq,
        turn_index=seq,
        step="ask",
        kind="question.asked",
        payload={
            "item": None if move else item,
            "question_text": stem,
            "question_source": source,
            "probe_move": move,
            "new_question": move is None,
        },
    )


def _reply(session_id, seq):
    return SessionEvent(
        session_id=session_id,
        seq=seq,
        turn_index=seq,
        step="answer",
        kind="answer.received",
        payload={"text": "x"},
    )


def test_erasing_takes_what_was_written_about_their_own_resume(client, engine):
    me, other = uuid.uuid4(), uuid.uuid4()
    bank_item = str(uuid.uuid4())
    with Session(engine) as db:
        for who in (me, other):
            row = InterviewSession(candidate_id=who, status="ended")
            db.add(row)
            db.flush()
            line = f"You built a crop price model for {who}. How did you measure it?"
            events = [
                _question(row.id, 1, source="m01_probe", stem=line),
                _reply(row.id, 2),
                _question(row.id, 3, source="m05_bank", stem="What is a deadlock?", qid=bank_item),
                _reply(row.id, 4),
            ]
            if who == me:
                events += [
                    _question(
                        row.id,
                        5,
                        source="m05_bank",
                        stem="Which of the four conditions is easiest to break?",
                        move="rung",
                    ),
                    _reply(row.id, 6),
                    _question(
                        row.id,
                        7,
                        source="m05_bank",
                        stem="How would a database notice one?",
                        move="rung",
                    ),
                    _reply(row.id, 8),
                ]
            events.append(
                SessionEvent(
                    session_id=row.id, seq=9, turn_index=9, step="end", kind="session.ended"
                )
            )
            db.add_all(events)
        db.commit()
        for who in (me, other):
            for q in prepare(db, who)[0]:
                # One row for each time a follow-up was added, as the writer leaves them.
                for n in range(len(q.follow_ups) + 1):
                    version = collect.Asked(**{**q.__dict__, "follow_ups": q.follow_ups[:n]})
                    digest = answers.brief_hash(version)
                    if db.get(QBankAnswer, digest) is None:
                        db.add(QBankAnswer(brief_hash=digest, question_key=q.key, payload={"n": n}))
        db.commit()
        assert len(db.exec(select(QBankAnswer)).all()) == 5

    response = client.delete(f"/v1/interviews/candidate/{me}", headers=student(me))
    assert response.status_code == 200

    with Session(engine) as db:
        left = {row.question_key for row in db.exec(select(QBankAnswer)).all()}
        theirs = {q.key for q in prepare(db, other)[0]}
        assert left == theirs, "another student's resume line and the shared bank answer stay"
        assert len(db.exec(select(QBankAnswer)).all()) == 2


def test_an_interview_that_cannot_be_read_is_still_erased(client, engine, monkeypatch):
    from backend_M06_Mock_Interview_Engine import erase

    me = uuid.uuid4()
    with Session(engine) as db:
        db.add(InterviewSession(candidate_id=me, status="ended"))
        db.commit()

    def broken(*_args):
        raise ValueError("an event from another age")

    monkeypatch.setattr(erase, "prepare", broken)
    assert client.delete(f"/v1/interviews/candidate/{me}", headers=student(me)).status_code == 200
    with Session(engine) as db:
        found = db.exec(select(InterviewSession).where(InterviewSession.candidate_id == me)).all()
        assert found == []


def test_the_way_to_code_is_said(db):
    engine, row = started(db)
    with pytest.raises(InvalidTransition, match="open Live coding"):
        engine.switch_modality(row.id, "coding")
