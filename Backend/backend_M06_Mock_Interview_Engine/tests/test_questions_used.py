"""Which topics a student has run out of, for the people who write questions (26 December)."""

from __future__ import annotations

import uuid

import pytest
from sqlmodel import Session

from backend_M06_Mock_Interview_Engine.models import TurnRecord

from .conftest import admin
from .stubs import DownQuestions

URL = "/v1/interviews/questions-used"
IDS = [uuid.uuid4() for _ in range(10)]


def ask(engine, questions, candidate=None, *, times=1):
    candidate = candidate or uuid.uuid4()
    with Session(engine) as db:
        for question in list(questions) * times:
            db.add(
                TurnRecord(
                    id=uuid.uuid4(),
                    session_id=uuid.uuid4(),
                    candidate_id=candidate,
                    turn_index=0,
                    role="interviewer",
                    question_id=question,
                )
            )
        db.commit()
    return candidate


@pytest.fixture
def bank(upstreams, monkeypatch):
    """Ten questions: five on Docker, five on Kafka. `held` can be made larger."""
    held = {"docker": 5, "kafka": 5}

    def topics(question_ids):
        on = {
            str(q): "docker" if IDS.index(q) < 5 else "kafka" for q in question_ids if q in IDS
        }
        return {
            "questions": on,
            "topics": {t: {"name": t.title(), "questions": held[t]} for t in set(on.values())},
        }

    monkeypatch.setattr(upstreams.m05, "topics", topics, raising=False)
    return held


def test_a_topic_somebody_has_finished_is_listed_until_more_are_written(client, engine, bank):
    assert client.get(URL, headers=admin()).json() == {"topics": []}
    ask(engine, IDS[:5], times=2)  # all of Docker, twice over: still five questions
    ask(engine, IDS[:2])
    ask(engine, [*IDS[5:9], uuid.uuid4()])  # four of five on Kafka, and one the bank dropped
    listed = client.get(URL, headers=admin()).json()["topics"]
    fields = ("concept_id", "name", "questions", "finished", "nearly", "most")
    assert [tuple(topic[f] for f in fields) for topic in listed] == [
        ("docker", "Docker", 5, 1, 0, 5),
        ("kafka", "Kafka", 5, 0, 1, 4),
    ]
    bank["docker"] = 50
    assert [t["name"] for t in client.get(URL, headers=admin()).json()["topics"]] == ["Kafka"]


def test_it_names_nobody_and_is_for_staff(client, engine, bank, as_student):
    who = ask(engine, IDS[:5])
    assert client.get(URL, headers=as_student).status_code == 403
    for role in ("admin", "placement_officer"):
        got = client.get(URL, headers={"X-Role": role, "X-Candidate-Id": "desk"})
        assert got.status_code == 200 and str(who) not in got.text


def test_a_silent_question_bank_is_said_not_guessed(client, engine, upstreams, monkeypatch):
    ask(engine, IDS[:5])
    monkeypatch.setattr(upstreams, "m05", DownQuestions())
    assert client.get(URL, headers=admin()).status_code == 503
