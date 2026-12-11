"""The system design round on M08's canvas (`design_round.py`)."""

from __future__ import annotations

import json
import uuid

from ai_core.timeutil import utcnow
from sqlmodel import select

from backend_M06_Mock_Interview_Engine import adapters, design_round, planner, report, store
from backend_M06_Mock_Interview_Engine.adapters.fixtures import FixtureCanvas
from backend_M06_Mock_Interview_Engine.contracts import SessionStatus
from backend_M06_Mock_Interview_Engine.engine import Engine, ThetaCache
from backend_M06_Mock_Interview_Engine.llm import NullLLM
from backend_M06_Mock_Interview_Engine.models import SessionEvent
from backend_M06_Mock_Interview_Engine.public import public_event
from backend_M06_Mock_Interview_Engine.router import session_out

from .stubs import answer


def make(db, canvas: FixtureCanvas | None) -> Engine:
    return Engine(
        db=db,
        upstreams=adapters.fixture_upstreams(**({"m08": canvas} if canvas else {})),
        llm=NullLLM(),
        thetas=ThetaCache(),
    )


def design_mock(engine: Engine, minutes: int = 30, candidate=None):
    row, _ = store.create_session(
        engine.db,
        candidate_id=candidate or uuid.uuid4(),
        kind="mock",
        mode="mock",
        minutes=minutes,
        track=design_round.TRACK,
    )
    return row


def to_the_design(engine: Engine, row):
    """Through the warm-up, however many turns its ladder takes."""
    state = engine.start(row.id)
    for _ in range(6):
        if state.current_segment > 0:
            break
        state = answer(engine, row, "I do not know.")
    return state


WALKTHROUGH = "Clients hit a load balancer, then stateless services read a cache and a store."


def test_the_picked_track_is_a_warmup_one_design_and_the_closing(db):
    engine = make(db, FixtureCanvas())
    plan = engine.plan(design_mock(engine).id).plan
    parts = [(s.source, s.modality.value, s.dropped_reason) for s in planner.live_segments(plan)]
    assert len(parts) == 3 and parts[1] == ("m08_canvas", "design", None)
    design = planner.live_segments(plan)[1]
    assert design.question_budget == 1
    assert design_round.MIN_MINUTES <= design.minutes <= design_round.MAX_MINUTES


def test_the_option_is_offered_only_when_the_canvas_is_there(db):
    def offered(canvas):
        return {t["round_type"] for t in make(db, canvas).offered_tracks()["tracks"]}

    assert design_round.TRACK in offered(FixtureCanvas())
    assert design_round.TRACK not in offered(None)


def test_without_the_canvas_the_part_is_left_out_with_a_reason(db):
    engine = make(db, None)
    plan = engine.plan(design_mock(engine).id).plan
    design = next(s for s in plan.segments if s.source == "m08_canvas")
    assert "canvas" in design.dropped_reason


def test_too_short_an_interview_says_why(db):
    engine = make(db, FixtureCanvas())
    plan = engine.plan(design_mock(engine, minutes=10).id).plan
    design = next(s for s in plan.segments if s.source == "m08_canvas")
    assert design.dropped_reason == planner.DESIGN_TOO_SHORT


def test_a_job_description_with_a_design_round_gets_one(db):
    inputs = planner.PlanInputs(
        session_id=uuid.uuid4(),
        mode="mock",
        requested_minutes=45,
        coverage={"rounds": [{"round_type": "design", "minutes": 40, "question_count": 2}]},
        design_available=True,
    )
    design = next(s for s in planner.assemble(inputs).segments if s.source == "m08_canvas")
    assert (design.modality.value, design.question_budget, design.dropped_reason) == (
        "design", 1, None,
    )
    assert design.minutes == design_round.MAX_MINUTES


def test_the_panel_asks_for_a_design_and_the_room_gets_the_canvas(db):
    canvas = FixtureCanvas()
    engine = make(db, canvas)
    row = design_mock(engine)
    state = to_the_design(engine, row)
    asked = state.transcript[-1]
    assert asked.question_source == "m08_canvas" and asked.modality == "design"
    assert "Draw it on the canvas" in asked.text and "Students should" not in asked.text
    view = session_out(state).design
    assert view is not None and view.canvas_session_id == "canvas-1"
    assert canvas.sessions == {"canvas-1": "url-shortener"}


def test_answers_get_the_prepared_follow_ups_in_tier_order_then_it_ends(db):
    canvas = FixtureCanvas()
    engine = make(db, canvas)
    row = design_mock(engine)
    to_the_design(engine, row)
    canvas.drawn["canvas-1"] = "COMPONENTS ON THE CANVAS\n- Redis [Cache]"
    state = answer(engine, row, WALKTHROUGH)
    assert "Why did you pick that data store?" in state.transcript[-1].text
    assert "Redis" in state.designs["1"]["diagram"]
    # A weak answer does not end the topic, as it would on the verbal ladder.
    state = answer(engine, row, "I do not know")
    assert "goes viral" in state.transcript[-1].text
    state = answer(engine, row, "Replicate the hot key across several cache nodes.")
    assert "delete a link" in state.transcript[-1].text
    state = answer(engine, row, "Delete it from the store and invalidate the cache.")
    assert state.transcript[-1].question_source != "m08_canvas"
    assert session_out(state).design is None


def test_a_requirements_question_gets_the_problems_own_answer():
    item = design_round.build_item(
        {**FixtureCanvas().problem("url-shortener"), "id": "url-shortener"}, minutes=20
    )
    said = design_round.clarification(item, "How many new links per day?")
    assert said == "About a million a day."
    assert design_round.clarification(item, "What colour is the logo?") == design_round.YOUR_CALL


def test_nothing_of_the_answer_key_reaches_the_browser(db):
    engine = make(db, FixtureCanvas())
    row = design_mock(engine)
    to_the_design(engine, row)
    state = answer(engine, row, WALKTHROUGH)
    events = db.exec(select(SessionEvent).where(SessionEvent.session_id == row.id)).all()
    seen = json.dumps([public_event(e) for e in events]) + session_out(state).model_dump_json()
    secrets = (
        "Hot key on one cache node", "Access is always by key", "interviewer/", "design_text",
    )
    for secret in secrets:
        assert secret not in seen


def test_the_design_is_checked_once_after_the_end_and_shown_in_the_notes(db):
    canvas = FixtureCanvas()
    engine = make(db, canvas)
    row = design_mock(engine)
    to_the_design(engine, row)
    answer(engine, row, WALKTHROUGH)
    engine.end(row.id, "student")
    canvas.down = True
    engine.deliver(row.id)
    assert "result" not in engine.state(row.id).designs["1"]
    assert store.designs_unchecked(db) == [row.id]

    canvas.down = False
    engine.deliver(row.id)
    engine.deliver(row.id)
    assert len(canvas.scored) == 1 and WALKTHROUGH in canvas.scored[0][1]
    assert store.designs_unchecked(db) == []
    state = engine.state(row.id)
    assert state.status is SessionStatus.ended
    assert [c["status"] for c in state.designs["1"]["result"]["criteria"]] == ["covered", "missed"]
    events = db.exec(select(SessionEvent).where(SessionEvent.session_id == row.id)).all()
    notes = report.build(state, events, utcnow())
    assert notes.designs[0].title == "Design a URL Shortener"
    assert notes.designs[0].approximate


def test_a_canvas_that_dies_mid_interview_ends_the_part_not_the_interview(db):
    canvas = FixtureCanvas(down=True)
    engine = make(db, canvas)
    row = design_mock(engine)
    state = to_the_design(engine, row)
    assert state.status is SessionStatus.live
    assert state.transcript[-1].question_source == "closing"


def test_the_next_interview_gets_a_different_problem(db):
    canvas = FixtureCanvas()
    engine = make(db, canvas)
    candidate = uuid.uuid4()
    first = design_mock(engine, candidate=candidate)
    to_the_design(engine, first)
    engine.end(first.id, "student")
    to_the_design(engine, design_mock(engine, candidate=candidate))
    assert sorted(canvas.sessions.values()) == ["pastebin", "url-shortener"]
