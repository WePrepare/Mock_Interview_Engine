"""Steelman probes (FR-6.20), unblocked 2026-12-02 by M13's `push_back` rubric.

Final Boss only, once an interview at most, and only on a question with an
AUTHORED misconception to assert — never a model's guess, which might be true.
The reply is never part of the question's answer (Trap 10): it goes to M13 on
its own, under push_back, and the notes reveal the moment afterwards.
"""

from __future__ import annotations

import dataclasses

import pytest
from sqlmodel import select

from backend_M06_Mock_Interview_Engine import outbox, report, steelman, store
from backend_M06_Mock_Interview_Engine.adapters.fixtures import fallback_playlist
from backend_M06_Mock_Interview_Engine.engine import ladder_config
from backend_M06_Mock_Interview_Engine.ladder import RESTATING, decide
from backend_M06_Mock_Interview_Engine.models import EvaluationOutbox
from backend_M06_Mock_Interview_Engine.modes import MODES

from .stubs import BankQuestions, NoClaims, StubLLM, verdict
from .test_ladder import CFG, ladder, own_to, v
from .test_modes import live, make

CLAIM = "Hash maps guarantee constant-time lookups in every case."
STRONG = "It hashes the key to a bucket and reads that bucket."
PUSH_BACK = "No, that's not right: collisions can make the worst case linear."


def _bank(misconceptions=(CLAIM,)) -> BankQuestions:
    items = [
        dict(item, misconceptions=list(misconceptions)) for item in fallback_playlist()["items"]
    ]
    return BankQuestions(items)


@pytest.fixture(name="always")
def always_fixture(monkeypatch):
    """Final Boss as shipped, but certain to try the steelman at a strong answer."""
    monkeypatch.setitem(
        MODES, "final_boss", dataclasses.replace(MODES["final_boss"], steelman_rate=1.0)
    )


def _interviewer(state):
    return [t for t in state.transcript if t.role == "interviewer"]


def _until_the_claim(engine, row):
    for _ in range(10):
        state = engine.state(row.id)
        if _interviewer(state)[-1].deliberately_false:
            return state
        assert state.open_turn_id is not None
        engine.answer(row.id, state.open_turn_id, STRONG)
    raise AssertionError("no steelman was asked")


# ── the line ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("authored", "clause"),
    [
        (CLAIM, "hash maps guarantee constant-time lookups in every case."),
        ("SQL joins always need an index", "SQL joins always need an index."),
        ("LangChain is required for any LLM app.", "LangChain is required for any LLM app."),
    ],
)
def test_the_claim_reads_on_from_the_frame(authored, clause):
    assert steelman.as_clause(authored) == clause


def test_the_line_says_the_claim_and_never_telegraphs():
    said = steelman.line(CLAIM, "s:1")
    assert "constant-time lookups in every case" in said
    for tell in ("correct me", "is it true", "wrong", "on purpose", "trick"):
        assert tell not in said.lower()
    assert steelman.line(CLAIM, "s:1") == said, "a replayed step says the same thing"


def test_with_no_authored_misconception_there_is_no_claim():
    assert steelman.claim_for([], "s") is None
    assert steelman.claim_for(["", "  "], "s") is None


# ── the ladder ───────────────────────────────────────────────────────────


def test_after_the_claim_the_reply_moves_the_question_on():
    out = decide(ladder(2, moves=("steelman",)), v(), config=CFG, has_own_rung=own_to(5))
    assert out.move.kind == "move_on"


def test_a_request_to_hear_the_claim_again_is_still_answered():
    out = decide(
        ladder(2, moves=("steelman",)), v(asks_to_rephrase=True), config=CFG, has_own_rung=own_to(5)
    )
    assert out.move.kind in RESTATING


# ── who may be asked one ─────────────────────────────────────────────────


def test_only_final_boss_and_only_with_an_authored_misconception(db):
    for mode, misconceptions, expected in (
        ("final_boss", (CLAIM,), True),
        ("final_boss", (), False),
        ("practice", (CLAIM,), False),
        ("mock", (CLAIM,), False),
    ):
        engine = make(db, m05=_bank(misconceptions), m01=NoClaims())
        row = live(engine, mode)
        assert ladder_config(engine.state(row.id)).steelman_enabled is expected, (
            mode,
            misconceptions,
        )


# ── end to end ───────────────────────────────────────────────────────────


def test_a_steelman_is_asked_once_marked_and_scored_on_its_own(db, always):
    engine = make(db, llm=StubLLM([verdict(band="at")]), m05=_bank(), m01=NoClaims())
    row = live(engine, "final_boss")

    state = _until_the_claim(engine, row)
    claim_turn = _interviewer(state)[-1]
    assert "constant-time lookups in every case" in claim_turn.text

    engine.answer(row.id, state.open_turn_id, PUSH_BACK)
    state = engine.state(row.id)
    reply = next(t for t in state.transcript if t.role == "candidate" and PUSH_BACK in t.text)
    assert reply.deliberately_false, "the reply carries the mark"
    assert not _interviewer(state)[-1].deliberately_false, "the question moved on"

    rows = db.exec(select(EvaluationOutbox)).all()
    pushed = [r for r in rows if r.payload.get("round_type") == "push_back"]
    assert len(pushed) == 1
    assert pushed[0].payload["turn_id"] == str(reply.turn_id)
    assert pushed[0].payload["answer_text"] == PUSH_BACK
    assert set(pushed[0].payload) <= outbox.EVALUATION_KEYS | outbox.OPTIONAL_EVALUATION_KEYS
    for row_ in rows:
        if row_.payload.get("round_type") != "push_back":
            assert PUSH_BACK not in row_.payload["answer_text"], "never part of an answer (Trap 10)"

    # Once an interview: strong answers after it never bring a second.
    for _ in range(6):
        state = engine.state(row.id)
        if state.open_turn_id is None:
            break
        engine.answer(row.id, state.open_turn_id, STRONG)
    assert sum(t.deliberately_false for t in _interviewer(engine.state(row.id))) == 1


def test_the_notes_reveal_the_moment(db, always):
    from ai_core.timeutil import utcnow

    engine = make(db, llm=StubLLM([verdict(band="at")]), m05=_bank(), m01=NoClaims())
    row = live(engine, "final_boss")
    state = _until_the_claim(engine, row)
    engine.answer(row.id, state.open_turn_id, PUSH_BACK)

    reply = next(
        t for t in engine.state(row.id).transcript if t.role == "candidate" and PUSH_BACK in t.text
    )
    store.record(
        engine.db,
        engine.row(row.id),
        "evaluation.completed",
        step=f"scored:{reply.turn_id}",
        payload={
            "turn_id": str(reply.turn_id),
            "status": "complete",
            "feedback": [{"dimension": "challenge", "reasoning": "Says it is wrong, and why."}],
        },
    )
    engine.db.commit()
    engine.end(row.id, "ended_by_student")  # the notes carry M13's words once it is over
    built = report.build(engine.state(row.id), store.events_for(engine.db, row.id), utcnow())
    [card] = [q for q in built.questions if q.steelman_claim]
    assert "constant-time lookups in every case" in card.steelman_claim
    assert card.steelman_reply == PUSH_BACK
    assert [f.reasoning for f in card.steelman_feedback] == ["Says it is wrong, and why."]
    assert all(f.dimension != "challenge" for f in card.feedback), "kept apart from the answer's"


def test_a_drafts_steelman_reply_is_not_scored_but_still_kept_apart(db, always):
    """A draft's answers count for nothing until a person approves it, and its
    steelman reply follows the same rule — while staying out of the answer."""
    engine = make(db, llm=StubLLM([verdict(band="at")]), m05=_bank(), m01=NoClaims())
    row = live(engine, "final_boss")
    state = _until_the_claim(engine, row)
    engine.answer(row.id, state.open_turn_id, PUSH_BACK)
    reply = next(
        t for t in engine.state(row.id).transcript if t.role == "candidate" and PUSH_BACK in t.text
    )
    as_draft = reply.model_copy(update={"question_source": "m05_draft"})
    assert outbox.enqueue_push_back(db, engine.state(row.id), as_draft, None) is None
    assert outbox.scoreable(engine.state(row.id), as_draft, None) == outbox.DRAFT_NOT_SCORED
