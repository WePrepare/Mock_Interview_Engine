"""26 December: three moments from one real practice interview (8 December).

* A student called the learning rate a random forest setting. The judge noted
  that it is not one, filed the answer as right but incomplete, and the panel
  said "Right."
* "The previous interview did not go well" was answered "That's a different
  question. Here's mine again."
* The question it then repeated began "Okay.", the word that had introduced it.
"""

from __future__ import annotations

import pytest

from backend_M06_Mock_Interview_Engine.agents.guard import screen
from backend_M06_Mock_Interview_Engine.agents.strategist import SCHEMA, parse_verdict
from backend_M06_Mock_Interview_Engine.contracts import TurnView
from backend_M06_Mock_Interview_Engine.orchestration.graph import _question_to_repeat
from backend_M06_Mock_Interview_Engine.phrasebook import LINES
from backend_M06_Mock_Interview_Engine.state import SessionState

from .stubs import verdict
from .test_answer_types import RIGHT, decided, last_line, live, reply
from .test_answer_types import said as model_says
from .test_controller import go, said, thread
from .test_reactions import ITEM


def judged(category: str, **kw):
    return parse_verdict(verdict(category=category, **kw), ITEM)


# ── something false in an answer the judge called right ──────────────────


@pytest.mark.parametrize("category", ["correct", "correct_incomplete", "vague"])
def test_a_right_answer_with_something_false_in_it_is_partly_right(category):
    v = judged(category, false_claim="learning rate", error_note="a forest has none")
    assert (v.category, v.severity, v.error_quote) == ("partial", "minor", "learning rate")
    move = go(thread(0), v).move
    assert (move.kind, move.focus, move.tone) == ("challenge", "learning rate", "challenge")


def test_the_judges_own_weight_stands_when_it_called_the_answer_wrong():
    v = judged("incorrect", severity="fundamental", false_claim="it is O(1)", error_quote="O(1)")
    assert (v.category, v.severity, v.error_quote) == ("incorrect", "fundamental", "O(1)")


def test_words_it_only_found_thin_are_not_called_false():
    """Five of the six right answers that carried an `error_quote` quoted
    something left unsaid; pushing back on those would be wrong."""
    v = judged("correct_incomplete", error_quote="returns an empty output", error_note="thin")
    assert v.category == "correct_incomplete"


def test_a_hedge_is_not_a_false_claim():
    v = judged("correct_incomplete", false_claim="I'm not sure about the rest")
    assert v.category == "correct_incomplete" and v.false_claim is None


def test_what_is_false_is_decided_before_the_category():
    assert next(iter(SCHEMA["properties"])) == "false_claim"


def test_the_panel_questions_the_false_part_instead_of_saying_right(db):
    false = model_says("correct_incomplete", false_claim="the learning rate")
    engine, row = live(db, false, RIGHT, probe="Right. What else would you tune?")
    state = reply(engine, row, "I would tune the depth and the learning rate.")
    line = last_line(state)
    assert not line.text.startswith("Right")
    assert "the learning rate" in line.text and line.probe_move == "challenge"


# ── a remark about themselves ────────────────────────────────────────────

REMARK = "The previous interview did not go well."


def test_a_personal_remark_is_heard_once_then_treated_as_what_it_is():
    remark = said("non_answer", personal_remark=True)
    first = go(thread(0), remark)
    assert first.move.kind == "acknowledge" and first.success is None and first.quality is None
    assert go(thread(0, moves=["acknowledge"]), remark).move.kind != "acknowledge"


def test_an_answer_that_mentions_nerves_is_still_an_answer():
    assert go(thread(0), said("correct", personal_remark=True)).move.kind != "acknowledge"


def test_the_panel_answers_a_remark_kindly_and_asks_again(db):
    engine, row = live(db, model_says("non_answer", personal_remark=True), RIGHT)
    asked = last_line(engine.state(row.id)).question_text
    line = last_line(reply(engine, row, REMARK))
    assert "Thank you for telling me." in line.text and line.text.endswith(asked)
    assert "different question" not in line.text and line.question_text == asked
    assert decided(engine, row)[0]["move"]["kind"] == "acknowledge"


def test_every_register_has_a_line_for_it():
    assert all(lines.acknowledge for lines in LINES.values())


# ── the question again, without the word that introduced it ──────────────


@pytest.mark.parametrize("opening", ["Okay. ", "Right. ", "Got it. ", "Okay. That makes sense. "])
def test_a_repeated_question_drops_the_word_before_it(opening):
    question = "How would you address high variance?"
    state = SessionState.model_construct(
        transcript=[
            TurnView.model_construct(role="interviewer", text="x", question_text=opening + question)
        ]
    )
    assert _question_to_repeat(state) == question


def test_a_question_that_only_starts_like_one_is_left_alone():
    question = "Right joins and left joins: what is the difference?"
    state = SessionState.model_construct(
        transcript=[TurnView.model_construct(role="interviewer", text="x", question_text=question)]
    )
    assert _question_to_repeat(state) == question


# ── agreeing with an answer that did not hold ────────────────────────────


@pytest.mark.parametrize("tone", ["challenge", "neutral"])
@pytest.mark.parametrize("opening", ["Right.", "Right,", "Very good.", "That makes sense."])
def test_only_an_answer_that_held_may_be_agreed_with(tone, opening):
    line = f"{opening} Which settings would you change first?"
    assert not screen(line, tone).ok
    assert screen(line, "credit").ok


def test_a_question_about_the_right_thing_is_not_agreement():
    assert screen("Right joins keep which rows?", "neutral").ok
    assert screen("You're right about the depth, but is that a forest setting?", "challenge").ok
