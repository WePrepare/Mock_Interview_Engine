"""Erasing a student (2026-12-10): Settings' "Delete everything" reaches M06.

It called only M04, and every answer stayed here in `TurnRecord.text`. These pin what the erase
removes (everything keyed by the student or one of their interviews), what it leaves (another
student's rows), and who may ask (the student and an admin, nobody else).
"""

from __future__ import annotations

import uuid

from sqlmodel import Session, select

from backend_M06_Mock_Interview_Engine import qbank
from backend_M06_Mock_Interview_Engine.models import InterviewSession, SessionEvent, TurnRecord

from .conftest import admin, student


def _interview(db: Session, who: uuid.UUID, said: str) -> uuid.UUID:
    session = InterviewSession(candidate_id=who, status="ended")
    db.add(session)
    db.flush()
    db.add(
        TurnRecord(
            id=uuid.uuid4(),
            session_id=session.id,
            candidate_id=who,
            turn_index=1,
            role="candidate",
            text=said,
        )
    )
    db.add(SessionEvent(session_id=session.id, seq=1, step="answer", kind="turn"))
    db.commit()
    return session.id


def _held(db: Session, who: uuid.UUID) -> tuple[int, int, int]:
    sessions = db.exec(select(InterviewSession).where(InterviewSession.candidate_id == who)).all()
    ids = [s.id for s in sessions]
    turns = db.exec(select(TurnRecord).where(TurnRecord.candidate_id == who)).all()
    events = (
        db.exec(select(SessionEvent).where(SessionEvent.session_id.in_(ids))).all() if ids else []
    )
    return len(sessions), len(turns), len(events)


def test_a_student_erases_every_interview_and_answer(client, engine):
    me, other = uuid.uuid4(), uuid.uuid4()
    with Session(engine) as db:
        _interview(db, me, "A deadlock needs four conditions.")
        _interview(db, me, "Hashing maps keys to buckets.")
        _interview(db, other, "Someone else's answer.")
    folder = qbank.storage_dir() / str(me)
    folder.mkdir(parents=True)
    (folder / "book.json").write_text("{}", encoding="utf-8")

    response = client.delete(f"/v1/interviews/candidate/{me}", headers=student(me))

    assert response.status_code == 200
    body = response.json()
    assert body["module"] == "M06"
    assert body["deleted"]["m06_session"] == 2
    assert body["deleted"]["m06_turn"] == 2
    assert body["deleted"]["m06_event"] == 2
    with Session(engine) as db:
        assert _held(db, me) == (0, 0, 0)
        assert _held(db, other) == (1, 1, 1), "another student's interview went too"
    assert not folder.exists(), "the question-bank file drawn for the student is still on disk"


def test_nobody_else_may_erase_a_student(client, engine):
    me = uuid.uuid4()
    with Session(engine) as db:
        _interview(db, me, "Mine.")
    stranger = client.delete(f"/v1/interviews/candidate/{me}", headers=student(uuid.uuid4()))
    officer = client.delete(
        f"/v1/interviews/candidate/{me}",
        headers={"X-Role": "placement_officer", "X-Candidate-Id": "po-1"},
    )
    assert stranger.status_code == 403
    assert officer.status_code == 403
    with Session(engine) as db:
        assert _held(db, me) == (1, 1, 1)


def test_an_admin_may_erase_a_student(client, engine):
    me = uuid.uuid4()
    with Session(engine) as db:
        _interview(db, me, "Mine.")
    assert client.delete(f"/v1/interviews/candidate/{me}", headers=admin()).status_code == 200
    with Session(engine) as db:
        assert _held(db, me) == (0, 0, 0)


def test_erasing_a_student_with_nothing_here_is_not_an_error(client):
    me = uuid.uuid4()
    response = client.delete(f"/v1/interviews/candidate/{me}", headers=student(me))
    assert response.status_code == 200
    assert response.json()["deleted"] == {}
