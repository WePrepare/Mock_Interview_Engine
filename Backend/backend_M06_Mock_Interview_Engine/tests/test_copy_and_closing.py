"""20 Dec live run, rows 9, 16 and 17: wording a student reads, and a goodbye that said
"That's time" with minutes left."""

from __future__ import annotations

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
