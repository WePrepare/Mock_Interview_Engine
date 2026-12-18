"""A system-design round counts in the report (M13 scores it).

M08's problems are not in M05, so M13 cannot look the question up: M06 gives each problem a
stable id and sends the question with the request, under a key only M06 holds. Without that
key configured the round is still asked and recorded, and the report says plainly that it was
not scored.
"""

from __future__ import annotations

import json
import uuid

import pytest

from backend_M06_Mock_Interview_Engine import outbox, report, store
from backend_M06_Mock_Interview_Engine.adapters.live import LiveEvaluator
from backend_M06_Mock_Interview_Engine.contracts import DESIGN_NOT_SCORED, DESIGN_ROUND_TYPE
from backend_M06_Mock_Interview_Engine.items import design_question_id, from_dict

from .test_design_round import ANSWER, answer_until, start

KEY = "m06-fixture-key"


def run_to_the_end(engine, row, limit=20):
    for _ in range(limit):
        state = engine.state(row.id)
        if state.open_turn_id is None:
            break
        engine.answer(row.id, state.open_turn_id, ANSWER)
    engine.deliver(row.id)


def design_requests(engine):
    return [r for r in engine.upstreams.m13.requests if r["round_type"] == DESIGN_ROUND_TYPE]


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv("M06_M13_SERVICE_KEY", KEY)


def test_a_problem_has_one_stable_question_id():
    assert design_question_id("url-shortener") == design_question_id("url-shortener")
    assert design_question_id("url-shortener") != design_question_id("rate-limiter")


def test_the_design_question_is_asked_under_the_design_rubric_when_m13_is_set_up(db, keyed):
    engine, row, _ups, _ = start(db)
    question = answer_until(engine, row, lambda t: t.modality.value == "design")
    assert question.rubric_round_type == DESIGN_ROUND_TYPE
    assert question.question_id == design_question_id(question.workspace["problem_id"])


def test_m13_is_sent_the_answer_with_the_question_it_is_held_to(db, keyed):
    engine, row, ups, _ = start(db)
    run_to_the_end(engine, row)
    sent = design_requests(engine)
    # The plan priced two design questions: two problems, each marked once.
    problems = {
        t.workspace["problem_id"]
        for t in engine.state(row.id).transcript
        if t.role == "interviewer" and t.workspace
    }
    assert len(problems) == len(sent) == 2
    assert {r["question_id"] for r in sent} == {str(design_question_id(p)) for p in problems}
    for request in sent:
        package = request["package"]
        assert package["stem"] and package["key_points"]
        assert {"id", "statement", "required"} == set(package["key_points"][0])
        # What the interviewer said is still not sent: the answer, and the question's package.
        assert set(request) <= outbox.EVALUATION_KEYS | outbox.OPTIONAL_EVALUATION_KEYS
    assert ups.m08.opened


def test_no_other_round_carries_a_package(db, keyed):
    engine, row, _ups, _ = start(db)
    run_to_the_end(engine, row)
    others = [r for r in engine.upstreams.m13.requests if r["round_type"] != DESIGN_ROUND_TYPE]
    assert all("package" not in r for r in others)


def test_the_report_counts_the_design_round_as_scored(db, keyed):
    engine, row, _ups, _ = start(db)
    run_to_the_end(engine, row)
    built = report.build(engine.state(row.id), store.events_for(db, row.id), engine.clock())
    design = next(q for q in built.questions if q.source == "m08_problem")
    assert design.scored is True
    assert design.not_scored_reason is None


def test_without_the_key_the_round_is_recorded_but_not_sent_and_the_report_says_so(
    db, monkeypatch
):
    monkeypatch.delenv("M06_M13_SERVICE_KEY", raising=False)
    engine, row, _ups, _ = start(db)
    run_to_the_end(engine, row)
    assert design_requests(engine) == []
    built = report.build(engine.state(row.id), store.events_for(db, row.id), engine.clock())
    design = next(q for q in built.questions if q.source == "m08_problem")
    assert design.scored is False
    assert design.not_scored_reason == DESIGN_NOT_SCORED
    # The rest of the interview is unaffected.
    assert any(q.source != "m08_problem" for q in built.questions) or len(built.questions) == 1


def test_the_stored_item_keeps_its_id_and_rubric():
    item = from_dict(
        {
            "stem": "Design a cache.",
            "source": "m08_problem",
            "question_id": str(design_question_id("cache")),
            "rubric_round_type": DESIGN_ROUND_TYPE,
            "modality": "design",
        }
    )
    assert item.question_id == design_question_id("cache")
    assert outbox.design_package(item)["stem"] == "Design a cache."
    spoken = from_dict({"stem": "What is a mutex?", "source": "m05_bank",
                        "rubric_round_type": "os_verbal"})
    assert outbox.design_package(spoken) is None


class _Seen:
    def __init__(self):
        self.headers = None
        self.body = None

    def post(self, path, body, headers=None):
        self.headers, self.body = headers, body

        class _R:
            pass

        r = _R()
        r.body = {"ok": True}
        return r


def evaluator(monkeypatch):
    seen = _Seen()
    live = LiveEvaluator("http://m13")
    live.http = seen
    return live, seen


def test_the_live_client_sends_m6s_key_only_with_a_design_package(monkeypatch):
    monkeypatch.setenv("M06_M13_SERVICE_KEY", KEY)
    live, seen = evaluator(monkeypatch)
    cid = str(uuid.uuid4())
    live.evaluate({"candidate_id": cid, "round_type": "system_design", "package": {"stem": "x"}})
    assert seen.headers["X-M06-M13-Service-Key"] == KEY
    live.evaluate({"candidate_id": cid, "round_type": "dsa_verbal"})
    assert "X-M06-M13-Service-Key" not in (seen.headers or {})
    json.dumps(seen.body)
