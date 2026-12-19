"""Cross-service regression with the real M18 HTTP API (set M18_TEST_BACKEND)."""

import os
import socket
import threading
import time
import uuid

import httpx
import pytest
import uvicorn
from ai_core.timeutil import utcnow
from sqlmodel import select

from backend_M06_Mock_Interview_Engine import llm
from backend_M06_Mock_Interview_Engine.models import (
    EvaluationOutbox,
    InterviewSession,
    SessionEvent,
)
from backend_M06_Mock_Interview_Engine.tests.stubs import StubLLM


@pytest.fixture
def m18(monkeypatch, tmp_path):
    backend_path = os.environ.get("M18_TEST_BACKEND")
    if not backend_path:
        pytest.skip("Set M18_TEST_BACKEND to the sibling Integrity/Backend checkout.")
    monkeypatch.syspath_prepend(backend_path)
    from backend_M18_Integrity import db as m18_db
    from backend_M18_Integrity.app import app

    engine = m18_db.make_engine(f"sqlite:///{(tmp_path / 'integrity.db').as_posix()}")
    monkeypatch.setattr(m18_db, "engine", engine)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        address = f"http://127.0.0.1:{listener.getsockname()[1]}"
        monkeypatch.setenv("M18_BASE_URL", address)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.02)
            assert server.started
            with httpx.Client(base_url=address, trust_env=False) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            engine.dispose()


@pytest.mark.parametrize("answered_well", [True, False])
def test_m06_schedules_asks_and_reports_an_unscored_followup(
    db,
    client,
    m18,
    candidate_id,
    as_student,
    answered_well,
):
    interview = InterviewSession(candidate_id=candidate_id, status="live", started_at=utcnow())
    db.add(interview)
    db.commit()
    interview_id = interview.id
    opened = m18.post(
        "/v1/integrity/sessions",
        headers=as_student,
        json={
            "candidate_id": str(candidate_id),
            "mode": "proctored",
            "consent": True,
            "host_interview_id": str(interview_id),
        },
    )
    assert opened.status_code == 201, opened.text
    integrity_id = opened.json()["session_id"]

    seq = 0

    def event(kind, turn, **payload):
        nonlocal seq
        seq += 1
        db.add(
            SessionEvent(
                session_id=interview_id,
                seq=seq,
                step=kind,
                turn_index=turn,
                kind=kind,
                payload=payload,
            )
        )

    def question(turn, depth=0):
        identity = str(uuid.uuid4())
        event(
            "question.asked",
            turn,
            turn_id=identity,
            new_question=depth == 0,
            concept_id="hash-maps",
            probe_depth=depth,
            text="How do hash maps handle collisions?",
            item={
                "stem": "How do hash maps work?",
                "source": "m05_bank",
                "concept_id": "hash-maps",
            },
        )
        return identity

    opening = question(0)
    event(
        "answer.received",
        1,
        turn_id=str(uuid.uuid4()),
        question_turn_id=opening,
        text="A hash function selects a bucket for each key.",
    )
    event("probe.decided", 1, category="correct", verdict={"source": "model"})
    deeper = question(2, 2)
    event(
        "answer.received",
        3,
        turn_id=str(uuid.uuid4()),
        question_turn_id=deeper,
        text="I don't know.",
    )
    event("probe.decided", 3, category="dont_know", verdict={"source": "rule"})
    question(4)
    db.commit()
    path = f"/v1/interviews/{interview_id}/integrity-followup"
    body = {"integrity_session_id": integrity_id}
    check = client.post(path, headers=as_student, json=body)
    assert check.status_code == 200, check.text
    assert check.json() is None
    record_path = f"/v1/integrity/{integrity_id}"
    assert m18.get(record_path, headers=as_student).json()["reprobes_issued"] == 1

    question(6)
    question(8)
    db.commit()
    check = client.post(path, headers=as_student, json=body)
    assert check.status_code == 200, check.text
    followup = check.json()
    assert "hash maps handle collisions" in followup["prompt"]
    llm.set_llm(StubLLM())
    scored_events = len(db.exec(select(SessionEvent)).all())
    result = {
        **body,
        "followup_id": followup["id"],
        "text": "Colliding keys can share a bucket and be distinguished by key equality."
        if answered_well
        else "I don't know.",
    }
    for _ in range(2):
        reply = client.post(f"{path}/answer", headers=as_student, json=result)
        assert reply.status_code == 204, reply.text

    record = m18.get(record_path, headers=as_student).json()
    assert record["reprobes_issued"] == 1
    assert record["reprobes_passed"] == int(answered_well)
    assert record["band"] == ("clean" if answered_well else "minor_anomalies")
    assert record["signals"][0]["resolution"] == ("cleared_by_reprobe" if answered_well else "open")
    assert len(db.exec(select(SessionEvent)).all()) == scored_events
    assert not db.exec(select(EvaluationOutbox)).all()
    assert client.post(path, headers=as_student, json=body).json() is None
