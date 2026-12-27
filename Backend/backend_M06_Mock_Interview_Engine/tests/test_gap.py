"""The gap between an answer and the next question (2026-12-27).

The user's rule: at least 3 seconds before the easiest question, shrinking to
1.5 before the hardest. What is pinned: the length by band, that a question
nobody graded follows how hard the interview is pitched, that every question
after an answer carries it, and that a line which only puts the question
again carries none.
"""

from __future__ import annotations

import uuid

import pytest

from backend_M06_Mock_Interview_Engine import difficulty, store
from backend_M06_Mock_Interview_Engine.contracts import SessionStatus, TopicState
from backend_M06_Mock_Interview_Engine.engine import _gap_before
from backend_M06_Mock_Interview_Engine.items import Item, from_dict, from_m05, to_dict
from backend_M06_Mock_Interview_Engine.modes import MODES

from .test_no_repeats import new_questions, run, start
from .test_not_caught import UNSURE, answer, live


def test_three_seconds_at_the_easiest_and_one_and_a_half_at_the_hardest():
    gaps = [difficulty.gap_ms(band) for band in ("intro", "easy", "core", "hard", "stretch")]
    assert gaps == [3000, 2500, 2000, 1500, 1500]


def test_a_question_nobody_graded_follows_the_mode_and_the_topic():
    by_mode = [difficulty.gap_ms("", shift=MODES[m].difficulty_offset) for m in MODES]
    assert by_mode == sorted(by_mode, reverse=True), "a harder mode never waits longer"
    assert by_mode[-1] == 1500, "Final Boss"
    by_level = [difficulty.gap_ms("", level=level) for level in range(-2, 3)]
    assert by_level == [3000, 2500, 2000, 1500, 1500]


@pytest.mark.parametrize("mode", list(MODES))
@pytest.mark.parametrize("level", [-2, 0, 2])
def test_it_never_leaves_its_two_ends(mode, level):
    gap = difficulty.gap_ms("", level=level, shift=MODES[mode].difficulty_offset)
    assert difficulty.GAP_HARDEST_MS <= gap <= difficulty.GAP_EASIEST_MS


def test_the_band_is_kept_with_the_question_and_old_events_still_open():
    raw = {"stem": "What does a hash map trade for speed?", "difficulty_band": "hard"}
    item = from_m05(raw, round_type="technical", source="m05_bank")
    assert from_dict(to_dict(item)).difficulty_band == "hard"
    old = to_dict(item)
    del old["difficulty_band"]
    assert from_dict(old).difficulty_band == ""


def test_every_question_after_an_answer_carries_its_gap(db):
    from .stubs import BankQuestions

    engine, row = start(db, BankQuestions())
    state = run(engine, row, limit=14)
    items = {
        e.payload["turn_id"]: e.payload["item"]
        for e in store.events_for(db, row.id)
        if e.kind == "question.asked"
    }
    asked = new_questions(state)
    assert len(asked) >= 2
    for turn in asked:
        band = items[str(turn.turn_id)]["difficulty_band"]
        assert band, "the bank's questions are graded"
        assert turn.gap_ms == difficulty.gap_ms(band)


def test_a_line_that_only_asks_again_has_no_gap(db):
    engine, row = live(db)
    state = answer(engine, row, "mumble hash mumble", asr=UNSURE)
    assert state.status is SessionStatus.live
    assert state.transcript[-1].probe_move == "didnt_catch"
    assert state.transcript[-1].gap_ms == 0


def test_the_closing_has_no_gap_and_an_ungraded_question_uses_its_topic(db):
    engine, row = live(db)
    state = engine.state(row.id)
    assert _gap_before(state, Item(stem="", source="closing"), None) == 0
    probe = Item(stem="Walk me through it.", source="m01_probe", concept_id=f"claim:{uuid.uuid4()}")
    assert _gap_before(state, probe, None) == 2000
    state.topics[probe.concept_id] = TopicState(concept_id=probe.concept_id, level=1)
    assert _gap_before(state, probe, None) == 1500
