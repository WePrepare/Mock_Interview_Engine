"""The closing — FR-6.17's reserved round, and FR-6.21: "record the student's
own closing questions; score them once a rubric exists". M13 has served the
`closing_questions` rubric since 2026-12-02, and they are scored under it.

Until day 10 the closing had `question_budget = 0`, so the interviewer said
"Anything you'd like to ask me?" and the session ended in the same breath —
a question put to the student with no way to answer it. These tests are about
the closing actually listening.
"""

from __future__ import annotations

import pytest
from sqlmodel import select

from backend_M06_Mock_Interview_Engine import report
from backend_M06_Mock_Interview_Engine.contracts import SessionStatus
from backend_M06_Mock_Interview_Engine.models import (
    ArtifactOutbox,
    EvaluationOutbox,
    LedgerOutbox,
)

from .day10 import events, last_line, make, rounds_plan, say, session

ONE_ROUND = rounds_plan(("r1", 2, 7.0))


def reach_the_closing(db, **kw):
    engine = make(db, plan=ONE_ROUND, **kw)
    row = session(engine, minutes=30)
    for _ in range(6):
        state = engine.state(row.id)
        if state.transcript[-1].question_source == "closing":
            return engine, row
        say(engine, row, "I don't know")
    raise AssertionError("the plan never reached its closing")


def counts(db) -> tuple[int, int, int]:
    return (
        len(db.exec(select(EvaluationOutbox)).all()),
        len(db.exec(select(ArtifactOutbox)).all()),
        len(db.exec(select(LedgerOutbox)).all()),
    )


@pytest.mark.gate
def test_the_closing_asks_and_waits_for_an_answer(db):
    engine, row = reach_the_closing(db)
    state = engine.state(row.id)
    assert state.status is SessionStatus.live
    assert state.open_turn_id is not None, "a question with no way to answer it"
    assert last_line(state).endswith("Do you have any for me?")


def test_the_closing_is_not_one_of_our_questions(db):
    engine, row = reach_the_closing(db)
    state = engine.state(row.id)
    assert state.questions_asked == 1 + 2, "the closing was counted as a question"
    assert state.closing_asked == 1


@pytest.mark.gate
def test_a_students_questions_are_recorded_in_their_words(db):
    """FR-6.21's half that is buildable: record them. One follow-up chance,
    then the close — and M06 says it cannot speak for the real panel."""
    engine, row = reach_the_closing(db)
    state = say(engine, row, "What does a new graduate work on in the first six months?")
    assert state.status is SessionStatus.live
    assert "real panel" in last_line(state) and last_line(state).endswith("Anything else?")

    state = say(engine, row, "How is the team structured?")
    assert state.status is SessionStatus.ended
    assert state.end_reason == "plan_complete"
    assert state.closing_questions == [
        "What does a new graduate work on in the first six months?",
        "How is the team structured?",
    ]


def test_nothing_to_ask_closes_straight_away(db):
    engine, row = reach_the_closing(db)
    state = say(engine, row, "No, thanks.")
    assert state.status is SessionStatus.ended
    # 30 minutes were booked and almost all are left: it is not "time" (20 Dec live run, row 16).
    assert last_line(state).startswith("Okay. Thanks.")
    assert "That's time" not in last_line(state)
    assert state.closing_questions == []


@pytest.mark.parametrize(
    "said",
    [
        "No, that's all from me. Thank you.",
        "Nothing from my side, thanks.",
        "No questions from my side.",
        "I think I'm good, thank you so much.",
        "No, that's it for now. Thanks.",
    ],
)
def test_nothing_to_ask_however_it_is_said(said):
    """Two live runs filed "No, that's all from me. Thank you." as the
    student's question for the panel: "from me" was not on a phrase list."""
    from backend_M06_Mock_Interview_Engine.orchestration.graph import says_nothing

    assert says_nothing(said)


@pytest.mark.parametrize(
    "asked",
    [
        "No, I wanted to ask about the team.",
        "What does the team work on?",
        "Yes.",
        "How soon would I hear back",
    ],
)
def test_a_question_is_still_a_question(asked):
    from backend_M06_Mock_Interview_Engine.orchestration.graph import says_nothing

    assert not says_nothing(asked)


def test_i_dont_know_is_not_recorded_as_the_students_question(db):
    """It would appear in their notes as "your question for the interviewer"."""
    engine, row = reach_the_closing(db)
    state = say(engine, row, "I don't know")
    assert state.closing_questions == []
    assert state.status is SessionStatus.ended


def test_a_question_for_the_panel_owes_nobody_anything(db):
    """Not an answer: nothing to score, no evidence to register, no coverage."""
    engine, row = reach_the_closing(db)
    before = counts(db)
    say(engine, row, "What does a new graduate work on?")
    assert counts(db) == before


def test_abuse_at_the_closing_ends_it_politely(db):
    engine, row = reach_the_closing(db)
    state = say(engine, row, "shut up")
    assert state.status is SessionStatus.ended
    assert state.end_reason == "conduct"


def test_the_notes_list_the_students_questions(db):
    engine, row = reach_the_closing(db)
    say(engine, row, "What does a new graduate work on?")
    say(engine, row, "No, that's all.")
    from ai_core.timeutil import utcnow

    built = report.build(engine.state(row.id), [*_events(engine, row)], utcnow())
    assert built.your_questions == ["What does a new graduate work on?"]
    assert all(q.source != "closing" for q in built.questions)
    assert any("never for the language" in n for n in built.notes)


def _events(engine, row):
    from backend_M06_Mock_Interview_Engine import store

    return store.events_for(engine.db, row.id)


def test_the_closing_is_recorded_as_such_in_the_log(db):
    engine, row = reach_the_closing(db)
    say(engine, row, "What does a new graduate work on?")
    recorded = events(engine, row, "closing.question")
    assert [r["text"] for r in recorded] == ["What does a new graduate work on?"]


def test_the_closing_is_scored_under_its_own_rubric_and_never_an_answers(db):
    """FR-6.21. Scoring a question for the panel under an answer's rubric
    would mark a student down for asking — so even a closing turn that somehow
    carried a bank item and a verbal rubric goes to M13 as the closing package
    under `closing_questions`."""
    from backend_M06_Mock_Interview_Engine import outbox

    engine, row = reach_the_closing(db)
    say(engine, row, "What does the first month on the team look like?")
    state = engine.state(row.id)
    asked = next(
        t for t in state.transcript if t.role == "candidate" and t.question_source == "closing"
    )
    as_if_banked = asked.model_copy(
        update={"question_id": "closing-item-1", "rubric_round_type": "verbal"}
    )
    assert outbox.scoreable(state, as_if_banked, None) is None
    request = outbox.evaluation_request(state, as_if_banked, "n1_practice")
    assert request["question_id"] == str(outbox.CLOSING_QUESTION_ID)
    assert request["round_type"] == "closing_questions"


def test_the_closing_package_id_is_m13s():
    """Copied from the producer: M13 keys the package uuid5(FIXTURE_NAMESPACE,
    "closing_questions"). A different id here is a 404 there."""
    import uuid

    from backend_M06_Mock_Interview_Engine import outbox

    m13_fixture_namespace = uuid.UUID("6f9c0b1e-9d2a-5c7b-8e3f-1a2b3c4d5e6f")
    assert outbox.CLOSING_QUESTION_ID == uuid.uuid5(m13_fixture_namespace, "closing_questions")


def test_the_end_of_the_closing_sends_its_questions_to_be_scored(db):
    engine, row = reach_the_closing(db)
    say(engine, row, "What does a new graduate work on?")
    before = counts(db)
    say(engine, row, "No, that's all.")
    state = engine.state(row.id)
    assert state.status is SessionStatus.ended

    rows = db.exec(select(EvaluationOutbox)).all()
    closing = [r for r in rows if r.payload.get("round_type") == "closing_questions"]
    assert len(closing) == 1
    payload = closing[0].payload
    assert "What does a new graduate work on?" in payload["answer_text"]
    assert counts(db)[0] == before[0] + 1
    assert counts(db)[2] == before[2], "a question for the panel covers no JD requirement"


def test_the_notes_carry_m13s_words_on_the_students_questions(db):
    from ai_core.timeutil import utcnow

    from backend_M06_Mock_Interview_Engine import store

    engine, row = reach_the_closing(db)
    say(engine, row, "What does a new graduate work on?")
    say(engine, row, "No, that's all.")
    queued = next(
        r
        for r in db.exec(select(EvaluationOutbox)).all()
        if r.payload.get("round_type") == "closing_questions"
    )
    feedback = [{"dimension": "substance", "reasoning": "Asks about the work itself."}]
    # As `engine.deliver` records what M13 sent back.
    store.record(
        engine.db,
        engine.row(row.id),
        "evaluation.completed",
        step=f"scored:{queued.payload['turn_id']}",
        payload={"turn_id": queued.payload["turn_id"], "status": "complete", "feedback": feedback},
    )
    engine.db.commit()
    built = report.build(engine.state(row.id), [*_events(engine, row)], utcnow())
    assert [f.reasoning for f in built.your_questions_feedback] == ["Asks about the work itself."]
    assert all(not q.feedback for q in built.questions), "never on a question card"
