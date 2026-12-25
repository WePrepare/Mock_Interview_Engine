"""Every closed answer reaches M17, the communication coach (good_and_bads #16).

Until 2026-11-22 the coach was mounted at /coach and no interview answer ever
reached it: the M17 team's patch sat unapplied in their repo. These pin what is
sent, that it can be turned off, and that the interview never waits on it.
"""

from __future__ import annotations

import threading
import uuid

from backend_M06_Mock_Interview_Engine import m17_emit


def test_on_by_default_at_the_ports_address(monkeypatch):
    monkeypatch.delenv("M06_M17_BASE_URL", raising=False)
    assert m17_emit.base_url() == "http://127.0.0.1:8117"


def test_off_and_moved(monkeypatch):
    for off in ("off", "0", "", "none"):
        monkeypatch.setenv("M06_M17_BASE_URL", off)
        assert m17_emit.base_url() is None
    monkeypatch.setenv("M06_M17_BASE_URL", "http://coach.local:9000/")
    assert m17_emit.base_url() == "http://coach.local:9000"


def test_the_body_is_m17s_turn_in():
    body = m17_emit.payload(
        turn_id="t1",
        candidate_id="c1",
        text="I would use a hash map.",
        spoken=True,
        duration_ms=4200,
        question="Why?",
    )
    assert body["source_module"] == "M06"
    assert body["modality"] == "spoken" and body["recogniser"] == "m11"
    assert body["question"] == "Why?" and body["duration_ms"] == 4200
    # How clearly it was heard goes along; a typed answer and an unsaid figure have none.
    assert "asr_confidence" not in body
    heard = {"turn_id": "t1", "candidate_id": "c1", "text": "x", "asr_confidence": 0.91}
    assert m17_emit.payload(spoken=True, **heard)["asr_confidence"] == 0.91
    assert "asr_confidence" not in m17_emit.payload(spoken=False, **heard)
    typed = m17_emit.payload(turn_id="t2", candidate_id="c1", text="x", spoken=False)
    assert typed["modality"] == "typed" and typed["recogniser"] is None


def test_sent_on_a_thread_and_a_dead_coach_is_not_an_error(monkeypatch):
    # Nothing listens on this port: the send fails on its own thread, and
    # send_turn returns at once without raising.
    monkeypatch.setenv("M06_M17_BASE_URL", "http://127.0.0.1:9")
    started = []
    real = threading.Thread

    class Spy(real):  # type: ignore[misc, valid-type]
        def start(self):  # noqa: D401
            started.append(self)
            return super().start()

    monkeypatch.setattr(m17_emit.threading, "Thread", Spy)
    m17_emit.send_turn(turn_id="t1", candidate_id="c1", text="an answer", spoken=False)
    assert len(started) == 1
    started[0].join(timeout=10)


def test_an_empty_answer_is_not_sent(monkeypatch):
    monkeypatch.setenv("M06_M17_BASE_URL", "http://127.0.0.1:9")
    started = []
    monkeypatch.setattr(m17_emit.threading, "Thread", lambda *a, **k: started.append(1))
    m17_emit.send_turn(turn_id="t1", candidate_id="c1", text="   ", spoken=False)
    assert started == []


# --- the wait before the first word and the word timings (issue #20) -------

WORDS = [
    {"word": "I", "start_ms": 900, "end_ms": 1000},
    {"word": "would", "start_ms": 1000, "end_ms": 1300},
]


def test_the_body_carries_the_wait_and_the_words_when_there_are_some():
    body = m17_emit.payload(
        turn_id="t1", candidate_id="c1", text="I would", spoken=True,
        silence_ms=900, words=WORDS,
    )
    assert body["silence_ms"] == 900
    assert body["words"] == WORDS


def test_the_body_leaves_them_out_when_there_are_none():
    # M17 reads a missing value as "not measured"; a typed answer sends neither.
    typed = m17_emit.payload(turn_id="t2", candidate_id="c1", text="x", spoken=False)
    assert "silence_ms" not in typed and "words" not in typed
    spoken = m17_emit.payload(turn_id="t3", candidate_id="c1", text="x", spoken=True)
    assert "silence_ms" not in spoken and "words" not in spoken


def test_a_wait_of_zero_is_a_measurement_and_is_kept():
    body = m17_emit.payload(turn_id="t", candidate_id="c", text="x", spoken=True, silence_ms=0)
    assert body["silence_ms"] == 0


def test_asr_note_accepts_the_old_body_unchanged():
    from backend_M06_Mock_Interview_Engine.router import AsrNote

    note = AsrNote.model_validate({"mean_confidence": 0.8, "duration_s": 3.0})
    assert note.silence_ms is None and note.words is None
    new = AsrNote.model_validate({"mean_confidence": 0.8, "silence_ms": 900, "words": WORDS})
    assert new.silence_ms == 900 and new.words[1].end_ms == 1300


def test_asr_note_refuses_nonsense_timings():
    import pytest
    from pydantic import ValidationError

    from backend_M06_Mock_Interview_Engine.router import AsrNote

    for bad in (
        {"silence_ms": -1},
        {"silence_ms": 1_800_001},
        {"words": [{"word": "x", "start_ms": 0}]},
        {"words": [{"word": "x" * 200, "start_ms": 0, "end_ms": 1}]},
        {"words": [WORDS[0]] * 5001},
    ):
        with pytest.raises(ValidationError):
            AsrNote.model_validate({"mean_confidence": 0.8, **bad})


def _capture(monkeypatch):
    sent = []
    monkeypatch.setattr(m17_emit, "send_turn", lambda **f: sent.append(f))
    return sent


def test_the_engine_passes_them_on_for_a_spoken_answer(db, monkeypatch):
    from .test_not_caught import SURE, answer, live

    sent = _capture(monkeypatch)
    engine, row = live(db)
    answer(engine, row, "I would use a hash map.",
           asr={**SURE, "duration_s": 4.0, "silence_ms": 900, "words": WORDS})
    assert sent[-1]["silence_ms"] == 900
    assert sent[-1]["words"] == WORDS
    assert sent[-1]["duration_ms"] == 4000


def test_the_engine_sends_neither_for_a_typed_or_old_style_answer(db, monkeypatch):
    from .test_not_caught import SURE, answer, live

    sent = _capture(monkeypatch)
    engine, row = live(db)
    answer(engine, row, "typed answer here")
    assert sent[-1].get("silence_ms") is None and sent[-1].get("words") is None
    answer(engine, row, "spoken, old body", asr=SURE)
    assert sent[-1].get("silence_ms") is None and sent[-1].get("words") is None


def test_the_route_takes_the_new_fields_and_the_event_log_keeps_no_word_list(
    client, as_student, db, monkeypatch
):
    sent = _capture(monkeypatch)
    sid = client.post("/v1/interviews", json={"minutes": 10}, headers=as_student).json()["id"]
    started = client.post(f"/v1/interviews/{sid}/start", headers=as_student).json()
    r = client.post(
        f"/v1/interviews/{sid}/answer",
        json={
            "question_turn_id": started["open_turn_id"],
            "text": "I would",
            "asr": {"mean_confidence": 0.9, "silence_ms": 700, "words": WORDS},
        },
        headers=as_student,
    )
    assert r.status_code == 200, r.text
    assert sent[-1]["silence_ms"] == 700 and sent[-1]["words"] == WORDS
    from backend_M06_Mock_Interview_Engine import store

    stored = [e for e in store.events_for(db, uuid.UUID(sid)) if e.kind == "answer.received"]
    assert stored and "words" not in stored[-1].payload["asr"]
