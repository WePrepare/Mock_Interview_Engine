"""A system-design round (M08), through the whole engine.

The panel asks the problem, M08's canvas opens beside it, and the canvas stays for the
follow-ups. M08 is the in-process fixture: nothing here opens a socket. What the student has
drawn comes back as text through `/v1/interviews/{id}/design`, so M08's interviewer key never
reaches a browser.
"""

from __future__ import annotations

import uuid

from backend_M06_Mock_Interview_Engine import adapters, store
from backend_M06_Mock_Interview_Engine.adapters import UpstreamUnavailable
from backend_M06_Mock_Interview_Engine.adapters.fixtures import FixtureCoveragePlanner
from backend_M06_Mock_Interview_Engine.engine import Engine, ThetaCache
from backend_M06_Mock_Interview_Engine.items import from_dict, to_dict

from .conftest import student
from .stubs import BankQuestions, NoClaims, StubLLM, verdict
from .test_planner import JD, REQUIREMENTS, coverage

ANSWER = "I would use a hash map for constant time lookups."


def start(db, **upstream_overrides):
    """A session planned as warm-up, one design round, closing; started."""
    cov = coverage(
        rounds=[
            {"round_type": "design", "minutes": 24.0, "question_count": 2,
             "requirement_ids": ["R-3"]}
        ]
    )
    m02 = FixtureCoveragePlanner(plan=cov, requirements=list(REQUIREMENTS.values()))
    ups = adapters.fixture_upstreams(
        m02=m02, m05=BankQuestions(), m01=NoClaims(), **upstream_overrides
    )
    llm = StubLLM([verdict(category="correct", correct_points=["ok"])] * 12, probe="Why?")
    engine = Engine(db=db, upstreams=ups, llm=llm, thetas=ThetaCache())
    candidate = uuid.uuid4()
    row, _ = store.create_session(
        db, candidate_id=candidate, kind="mock", mode="mock", minutes=45, jd_id=JD
    )
    engine.start(row.id)
    return engine, row, ups, candidate


def asked(engine, row):
    return [t for t in engine.state(row.id).transcript if t.role == "interviewer"]


def answer_until(engine, row, predicate, limit=12):
    """Answer whatever is open until the last thing the panel said satisfies `predicate`."""
    for _ in range(limit):
        state = engine.state(row.id)
        if state.open_turn_id is None:
            return None
        engine.answer(row.id, state.open_turn_id, ANSWER)
        last = asked(engine, row)[-1]
        if predicate(last):
            return last
    return None


def test_the_plan_keeps_the_design_round_when_the_canvas_is_up(db):
    engine, row, _, _ = start(db)
    segments = engine.state(row.id).plan.segments
    kept = [s.modality.value for s in segments if s.dropped_reason is None]
    assert kept == ["verbal", "design", "verbal"]


def test_the_design_question_opens_the_canvas_with_the_problem(db):
    engine, row, ups, candidate = start(db)
    turn = answer_until(engine, row, lambda t: t.modality.value == "design")
    assert turn is not None, "the panel never reached the design round"
    assert turn.question_source == "m08_problem"
    assert turn.workspace["kind"] == "design"
    assert turn.workspace["problem_id"] == "url-shortener"
    assert turn.workspace["embed_url"].endswith("?embed=1")
    assert "URL shortener" in (turn.question_text or turn.text)
    # M08 was asked once, for this candidate
    assert ups.m08.opened == [("url-shortener", str(candidate))]


def test_the_canvas_stays_for_follow_ups_and_is_opened_only_once(db):
    engine, row, ups, _ = start(db)
    first = answer_until(engine, row, lambda t: t.modality.value == "design")
    engine.answer(row.id, engine.state(row.id).open_turn_id, ANSWER)
    follow_up = asked(engine, row)[-1]
    assert follow_up.probe_depth >= 1
    assert follow_up.modality.value == "design"
    assert follow_up.workspace == first.workspace
    assert len(ups.m08.opened) == 1


def test_a_spoken_question_carries_no_workspace(db):
    engine, row, _, _ = start(db)
    first = asked(engine, row)[0]
    assert first.modality.value == "verbal"
    assert first.workspace is None


def test_when_the_canvas_goes_down_the_round_is_skipped_not_the_interview(db):
    down = {"on": False}

    class FlakyDesign(adapters.fixtures.FixtureSystemDesign):
        def open_session(self, problem_id, candidate_id):
            if down["on"]:
                raise UpstreamUnavailable("M08", "connection refused")
            return super().open_session(problem_id, candidate_id)

    engine, row, _, _ = start(db, m08=FlakyDesign())
    down["on"] = True  # up at plan time, gone by the time the panel gets there
    for _ in range(14):
        state = engine.state(row.id)
        if state.open_turn_id is None:
            break
        engine.answer(row.id, state.open_turn_id, ANSWER)
    state = engine.state(row.id)
    assert not any(t.modality.value == "design" for t in state.transcript)
    # the interview carried on to the closing questions rather than dying on the outage
    assert any(t.question_source == "closing" for t in state.transcript if t.role == "interviewer")
    assert state.status != "failed"


def test_the_item_round_trips_with_its_workspace():
    item = from_dict(
        {
            **adapters.fixtures.FixtureSystemDesign.PROBLEMS[0],
            "modality": "design",
            "workspace": {
                "kind": "design",
                "session_id": "s1",
                "embed_url": "http://x/#/s/s1?embed=1",
                "problem_id": "url-shortener",
            },
        }
    )
    again = from_dict(to_dict(item))
    assert again.modality == "design"
    assert again.workspace["session_id"] == "s1"
    assert again.follow_ups[1].startswith("How do you generate")
    # an item stored before this field existed is a spoken one
    old = to_dict(item)
    old.pop("modality")
    old.pop("workspace")
    assert from_dict(old).modality == "verbal"
    assert from_dict(old).workspace is None


class TestDesignSoFar:
    def test_returns_what_the_student_has_drawn(self, client, engine_db):
        db, _ = engine_db
        engine, row, ups, candidate = start(db)
        adapters.set_upstreams(ups)
        answer_until(engine, row, lambda t: t.modality.value == "design")
        ups.m08.design_text = "Client -> API -> Postgres"
        res = client.get(f"/v1/interviews/{row.id}/design", headers=student(candidate))
        assert res.status_code == 200
        body = res.json()
        assert body["design_text"] == "Client -> API -> Postgres"
        assert body["components"] == 3
        # asked about the room opened for this interview, not any other
        assert ups.m08.handoffs[-1][0] == "design-1"

    def test_404_before_any_design_round(self, client, engine_db):
        db, _ = engine_db
        engine, row, ups, candidate = start(db)
        adapters.set_upstreams(ups)
        res = client.get(f"/v1/interviews/{row.id}/design", headers=student(candidate))
        assert res.status_code == 404

    def test_503_with_a_sentence_when_the_canvas_is_unreachable(self, client, engine_db):
        db, _ = engine_db
        engine, row, ups, candidate = start(db)
        adapters.set_upstreams(ups)
        answer_until(engine, row, lambda t: t.modality.value == "design")

        def boom(session_id, *, score=False):
            raise UpstreamUnavailable("M08", "timeout")

        ups.m08.handoff = boom
        res = client.get(f"/v1/interviews/{row.id}/design", headers=student(candidate))
        assert res.status_code == 503
        assert "canvas" in res.json()["detail"]


class TestErasingTheRooms:
    """The canvas has no sign-in, so a student's rooms there are M06's to delete (2026-12-25)."""

    def drawn(self, engine_db):
        db, _ = engine_db
        engine, row, ups, candidate = start(db)
        adapters.set_upstreams(ups)
        answer_until(engine, row, lambda t: t.modality.value == "design")
        db.commit()
        return ups, candidate

    def test_delete_everything_reaches_the_canvas(self, client, engine_db):
        ups, candidate = self.drawn(engine_db)
        res = client.delete(f"/v1/interviews/candidate/{candidate}", headers=student(candidate))
        assert res.status_code == 200
        assert ups.m08.erased == [str(candidate)]
        assert res.json()["deleted"]["design_rooms"] == 1

    def test_a_canvas_that_is_away_means_try_again_not_half_deleted(self, client, engine_db):
        ups, candidate = self.drawn(engine_db)
        works = ups.m08.erase_candidate

        def boom(candidate_id):
            raise UpstreamUnavailable("M08", "timeout")

        ups.m08.erase_candidate = boom
        url = f"/v1/interviews/candidate/{candidate}"
        assert client.delete(url, headers=student(candidate)).status_code == 503
        ups.m08.erase_candidate = works
        again = client.delete(url, headers=student(candidate))
        assert again.status_code == 200
        assert again.json()["deleted"]["m06_session"] == 1, "the first try deleted the interview"

    def test_a_student_with_no_design_round_does_not_need_the_canvas(self, client, engine_db):
        db, _ = engine_db
        engine, row, ups, candidate = start(db)
        adapters.set_upstreams(ups)
        db.commit()
        res = client.delete(f"/v1/interviews/candidate/{candidate}", headers=student(candidate))
        assert res.status_code == 200
        assert ups.m08.erased == []


def test_no_design_round_is_planned_without_the_canvas_key(monkeypatch):
    """The canvas was healthy and refused every room, so the round was planned and then dropped."""

    class Healthy:
        def get(self, module):
            return None

        def is_available(self, module):
            return True

    monkeypatch.setattr(adapters, "deps", lambda: Healthy())
    monkeypatch.delenv("M08_INTERVIEWER_TOKEN", raising=False)
    assert adapters.live_upstreams().available("M08") is False
    assert adapters.live_upstreams().available("M05") is True
    monkeypatch.setenv("M08_INTERVIEWER_TOKEN", "a-key")
    assert adapters.live_upstreams().available("M08") is True
