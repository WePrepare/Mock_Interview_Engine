"""Follow-ups that fit the answer and the part (e2e 2026-12-20, findings 12 and 13)."""

from __future__ import annotations

from backend_M06_Mock_Interview_Engine import difficulty
from backend_M06_Mock_Interview_Engine.engine import NO_GENERIC_RUNGS, ladder_config
from backend_M06_Mock_Interview_Engine.ladder import Context, LadderConfig, decide

from .day10 import make, rounds_plan, session
from .test_ladder import ladder, own_to, v

THREE_ROUNDS = rounds_plan(("r1", 4, 8.0), ("r2", 2, 4.0), ("r3", 2, 4.0))


# ── row 13: an angle the answer already covered is not asked ────────────────


def test_a_trade_off_follow_up_is_not_asked_after_an_answer_about_the_trade_off():
    answer = (
        "I used a hash map. The cost is memory, compared with sorting, "
        "but lookups are constant time."
    )
    # Level 0 asks mechanism, edge case, trade-off: the first two are used already.
    assert difficulty.angle_for(0, ["mechanism", "edge_case"], answer=answer) != "trade_off"


def test_an_angle_the_answer_did_not_cover_is_still_asked_in_order():
    said = "I would loop over the items once."
    assert difficulty.angle_for(0, ["mechanism"], answer=said) == "edge_case"
    assert difficulty.angle_for(1, [], answer="") == "edge_case"


def test_when_everything_is_covered_the_order_is_kept_rather_than_asking_nothing():
    everything = (
        "edge cases like empty input, it can fail, the cost versus the alternative and at scale"
    )
    angle = difficulty.angle_for(1, [], answer=everything)
    assert angle in {"edge_case", "failure", "trade_off", "scale", "alternative"}


def test_the_ladder_chooses_the_angle_from_the_answer():
    cfg = LadderConfig()
    said = "The cost is memory, compared with sorting; the alternative is binary search."
    ctx = Context(topic_level=0, answer=said)
    out = decide(ladder(0), v(), config=cfg, has_own_rung=own_to(5), ctx=ctx)
    assert out.move.kind == "rung"
    assert out.move.angle not in {"trade_off", "alternative"}


# ── row 12: a warm-up asks what its question has of its own, then stops ─────


def _warmup(state):
    plan = state.plan
    segments = [
        s.model_copy(update={"kind": "warmup"}) if s.index == state.current_segment else s
        for s in plan.segments
    ]
    return state.model_copy(update={"plan": plan.model_copy(update={"segments": segments})})


def _technical(state):
    plan = state.plan
    segments = [
        s.model_copy(update={"kind": "technical"}) if s.index == state.current_segment else s
        for s in plan.segments
    ]
    return state.model_copy(update={"plan": plan.model_copy(update={"segments": segments})})


def test_a_warmup_never_uses_the_generic_fallback_rungs(db):
    engine = make(db, plan=THREE_ROUNDS)
    row = session(engine, mode="final_boss", minutes=30)
    state = engine.state(row.id)
    assert ladder_config(_technical(state)).max_generic_rungs >= 0
    assert ladder_config(_warmup(state)).max_generic_rungs == NO_GENERIC_RUNGS < 0


def test_the_ladder_leaves_a_warmup_question_at_its_first_generic_rung():
    cfg = LadderConfig(max_generic_rungs=NO_GENERIC_RUNGS)
    # The question has wording of its own to depth 2 only.
    own = own_to(2)
    # A topic going well (which adds one generic rung elsewhere) does not reopen it.
    going_well = Context(topic_level=1)
    stopped = decide(ladder(2), v(), config=cfg, has_own_rung=own, ctx=going_well)
    assert stopped.move.kind == "move_on"
    steady = Context(topic_level=0)
    assert decide(ladder(1), v(), config=cfg, has_own_rung=own, ctx=steady).move.kind == "rung"


def test_a_round_still_gets_its_generic_rungs():
    out = decide(
        ladder(2), v(), config=LadderConfig(), has_own_rung=own_to(2), ctx=Context(topic_level=0)
    )
    assert out.move.kind == "rung" and out.move.depth == 3
