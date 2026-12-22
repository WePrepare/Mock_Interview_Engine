"""20 Dec live run, rows 9, 16 and 17: wording a student reads, and a goodbye that said
"That's time" with minutes left."""

from __future__ import annotations

import uuid

import pytest

from backend_M06_Mock_Interview_Engine import report
from backend_M06_Mock_Interview_Engine.orchestration.graph import says_nothing
from backend_M06_Mock_Interview_Engine.personas import personas
from backend_M06_Mock_Interview_Engine.phrasebook import CLOSE_AS_TIME_S, LINES, goodbye

from .day10 import last_line, say
from .test_closing import reach_the_closing


@pytest.mark.parametrize(
    "said",
    [
        "No, that is all. Thank you both for your time.",
        "Nothing from me, thank you everyone, I appreciate your time.",
        "No questions. Thanks, guys.",
    ],
)
def test_thanking_the_panel_is_not_a_question_for_the_panel(said):
    assert says_nothing(said)


def test_a_real_question_is_still_a_question():
    assert not says_nothing("What does the team work on in your time zone?")
    assert not says_nothing("How is the team structured")


@pytest.mark.parametrize("register", list(LINES))
def test_every_register_has_a_goodbye_for_an_interview_with_time_left(register):
    lines = LINES[register]
    assert lines.session_close_early
    assert "That's time" not in lines.session_close_early
    assert goodbye(lines, CLOSE_AS_TIME_S + 1) == lines.session_close_early
    assert goodbye(lines, CLOSE_AS_TIME_S) == lines.session_close
    assert goodbye(lines, 0) == lines.session_close


def test_no_persona_overrides_the_goodbye():
    """The goodbye is chosen from the register's table; a persona that set `session_close` would say
    "That's time" whatever the clock says."""
    assert all("session_close" not in p.lines for p in personas().values())


def test_nothing_to_ask_with_time_left_does_not_say_thats_time(db):
    engine, row = reach_the_closing(db)
    state = say(engine, row, "No, that is all. Thank you both for your time.")
    line = last_line(state)
    assert "That's time" not in line
    # Thanks were taken for a question and sent to the report.
    assert "walk through" not in line.lower()


def test_the_resume_note_says_what_the_notes_still_do():
    assert "M13" not in report.RESUME_NOT_SCORED
    assert "notes" in report.RESUME_NOT_SCORED.lower()


def test_ending_with_time_left_does_not_say_thats_time(db):
    """21 Dec live run, row 30: End pressed with ten minutes left was answered
    "That's time." The End button's goodbye follows the clock like the
    interview's own close does (20 Dec row 16)."""
    from backend_M06_Mock_Interview_Engine import adapters, store
    from backend_M06_Mock_Interview_Engine.engine import Engine, ThetaCache
    from backend_M06_Mock_Interview_Engine.llm import NullLLM

    from .stubs import BankQuestions, NoClaims

    engine = Engine(
        db=db,
        upstreams=adapters.fixture_upstreams(m05=BankQuestions(), m01=NoClaims()),
        llm=NullLLM(),
        thetas=ThetaCache(),
    )
    row, _ = store.create_session(
        engine.db, candidate_id=uuid.uuid4(), kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    state = engine.end(row.id, "ended_by_student")
    last = [t.text for t in state.transcript if t.role == "interviewer"][-1]
    assert not last.startswith("That's time"), last


def test_a_short_session_with_answers_is_not_called_a_warm_up(db):
    """21 Dec live run, rows 61 and 129: two technical answers marked, then
    "A short warm-up. Nothing here counts against you" — untrue once marked
    answers count. A short session with two answers says what it was."""
    from ai_core.timeutil import utcnow

    from backend_M06_Mock_Interview_Engine import adapters, store
    from backend_M06_Mock_Interview_Engine.engine import Engine, ThetaCache
    from backend_M06_Mock_Interview_Engine.llm import NullLLM

    from .stubs import BankQuestions, NoClaims

    engine = Engine(
        db=db,
        upstreams=adapters.fixture_upstreams(m05=BankQuestions(), m01=NoClaims()),
        llm=NullLLM(),
        thetas=ThetaCache(),
    )
    row, _ = store.create_session(
        engine.db, candidate_id=uuid.uuid4(), kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    say(engine, row, "A hash map stores keys in buckets chosen by a hash function.")
    say(engine, row, "Collisions go into a list in the bucket, or probe to the next slot.")
    say(engine, row, "I don't know")
    say(engine, row, "I don't know")
    state = engine.end(row.id, "ended_by_student")
    answered = {t.question_id for t in state.transcript if t.role == "candidate"}
    assert len(answered - {None}) >= 2
    framing = report._framing(state, utcnow())
    assert framing == "A short session. Here's how the questions you answered went."


def test_one_answer_past_the_warm_up_is_not_called_a_warm_up(db):
    """21 Dec live run, row 61: one technical question asked and marked, then
    "A short warm-up. Nothing here counts against you"."""
    from ai_core.timeutil import utcnow

    from backend_M06_Mock_Interview_Engine import adapters, store
    from backend_M06_Mock_Interview_Engine.engine import Engine, ThetaCache
    from backend_M06_Mock_Interview_Engine.llm import NullLLM

    from .stubs import BankQuestions, NoClaims

    engine = Engine(
        db=db,
        upstreams=adapters.fixture_upstreams(m05=BankQuestions(), m01=NoClaims()),
        llm=NullLLM(),
        thetas=ThetaCache(),
    )
    row, _ = store.create_session(
        engine.db, candidate_id=uuid.uuid4(), kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    say(engine, row, "A hash map stores keys in buckets chosen by a hash function.")
    state = engine.end(row.id, "ended_by_student")
    technical = next(s.index for s in state.plan.segments if s.kind != "warmup")
    answer = next(t for t in state.transcript if t.role == "candidate" and t.question_id)
    in_warmup = state.model_copy(deep=True)
    for seg in in_warmup.plan.segments:
        seg.kind = "warmup"
    assert report._framing(in_warmup, utcnow()).startswith("A short warm-up")
    answer.segment_index = technical
    assert report._framing(state, utcnow()) == (
        "A short session. Here's how the questions you answered went."
    )
