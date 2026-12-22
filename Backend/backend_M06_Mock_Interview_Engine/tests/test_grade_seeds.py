"""A student's course grades start their first interview's topics (2026-12-22).

The founders' rule: an A+ in operating systems means hard operating-systems
questions from the first interview, and middle grades start as asked. A grade
is a claim, so a level it set gives way to the first answer that disagrees,
where a level the answers earned needs two.
"""

from __future__ import annotations

import uuid

from backend_M06_Mock_Interview_Engine import difficulty, store
from backend_M06_Mock_Interview_Engine.contracts import TopicState
from backend_M06_Mock_Interview_Engine.engine import Engine
from backend_M06_Mock_Interview_Engine.state import SessionState, topic_for

# ── the rule ─────────────────────────────────────────────────────────────


def test_top_grades_start_hard_middle_grades_as_asked_and_none_at_the_bottom():
    points = {"O": 1.0, "A+": 0.9, "A": 0.8, "B+": 0.7, "B": 0.6, "C": 0.5, "P": 0.4, "F": 0.0}
    levels = {grade: difficulty.seed_level(p) for grade, p in points.items()}
    assert levels == {"O": 2, "A+": 2, "A": 1, "B+": 0, "B": 0, "C": -1, "P": -1, "F": -1}


def test_a_grade_that_starts_as_asked_records_nothing():
    assert difficulty.seeded("concept:paging", 0.7, "B+", "Operating Systems") is None
    topic = difficulty.seeded("concept:paging", 0.9, "A+", "Operating Systems")
    assert topic is not None and topic.level == 2
    assert topic.seeded_from == "your A+ in Operating Systems"


def test_a_seeded_level_gives_way_to_the_first_answer_that_disagrees():
    seed = difficulty.seeded("concept:paging", 0.9, "A+", "Operating Systems")
    weak = difficulty.update(seed, "concept:paging", quality=0.4)
    assert weak.level == 1, "one weak answer is enough against a grade"
    strong = difficulty.update(seed, "concept:paging", quality=0.9)
    assert strong.level == 2, "an answer that agrees keeps it"
    # After the first answer it is an ordinary topic: a trend is needed again.
    second = difficulty.update(strong, "concept:paging", quality=0.65)
    assert second.level == 2


def test_an_earned_level_still_needs_two_answers():
    earned = TopicState(concept_id="concept:paging", level=2)
    assert difficulty.update(earned, "concept:paging", quality=0.4).level == 2


def test_a_low_grade_is_lifted_by_one_good_answer():
    seed = difficulty.seeded("concept:paging", 0.5, "C", "Operating Systems")
    assert seed is not None and seed.level == -1
    assert difficulty.update(seed, "concept:paging", quality=0.8).level == 0


def test_the_notes_say_where_a_seeded_topic_started():
    seed = difficulty.seeded("concept:paging", 0.9, "A+", "Operating Systems")
    said = difficulty.explain(difficulty.update(seed, "concept:paging", quality=0.9))
    assert said.endswith("it started there from your A+ in Operating Systems")
    assert difficulty.explain(TopicState(concept_id="concept:paging")) == "as asked"


# ── where it reaches ─────────────────────────────────────────────────────


def test_a_topic_reads_its_seed_until_an_answer_reaches_it():
    seed = difficulty.seeded("concept:paging", 0.9, "A+", "Operating Systems")
    state = SessionState.model_construct(topics={}, grade_seeds={"concept:paging": seed})
    assert topic_for(state, "concept:paging") is seed
    assert topic_for(state, "concept:deadlocks") is None
    assert topic_for(state, None) is None


def test_graded_subjects_come_first_best_grade_first():
    body = {
        "studied_concepts": ["concept:a", "concept:b", "concept:c", "concept:d"],
        "graded_concepts": {
            "concept:c": {"grade": "A", "grade_points": 0.8, "course": "C"},
            "concept:d": {"grade": "O", "grade_points": 1.0, "course": "D"},
        },
    }
    state = SessionState.model_construct(jd_id=None, track=None, focus_concepts=[])
    assert Engine._studied(state, body) == ("concept:d", "concept:c", "concept:a", "concept:b")
    seeds = Engine._grade_seeds(body)
    assert seeds == {
        "concept:c": {"level": 1, "seeded_from": "your A in C"},
        "concept:d": {"level": 2, "seeded_from": "your O in D"},
    }


def test_the_first_interview_is_pitched_from_the_grade(client, as_student, upstreams, engine_db):
    upstreams.m04.studied = ["concept:sql_queries"]
    upstreams.m04.graded = {"concept:recursion": "A+"}
    sid = client.post("/v1/interviews", json={"minutes": 30}, headers=as_student).json()["id"]
    started = client.post(f"/v1/interviews/{sid}/start", headers=as_student)
    assert started.status_code == 200, started.text
    technical = [s for s in started.json()["plan"]["segments"] if s["kind"] == "technical"]
    assert technical and technical[0]["concept_ids"] == ["concept:recursion"], "graded first"

    db, _ = engine_db
    state = store.load_state(db, uuid.UUID(sid))
    assert state.grade_seeds["concept:recursion"].level == 2
    assert state.topics == {}, "the notes describe only topics an answer reached"
    asked = [r for r in upstreams.m05.selected if r.get("difficulty_offset")]
    assert asked and asked[0]["difficulty_offset"]["concept:recursion"] == 1.0


# ── just getting started (2026-12-22) ─────────────────────────────────────


def test_a_student_just_getting_started_starts_coding_a_step_easier():
    body = {
        "just_getting_started": True,
        "coding_concepts": ["concept:arrays", "concept:recursion"],
        "graded_concepts": {
            "concept:recursion": {"grade": "A+", "grade_points": 0.9, "course": "DSA"}
        },
    }
    seeds = {**Engine._starting_out_seeds(body), **Engine._grade_seeds(body)}
    assert seeds["concept:arrays"] == {"level": -1, "seeded_from": 'your "just getting started"'}
    assert seeds["concept:recursion"]["level"] == 2, "a grade says more, so it wins"
    assert Engine._starting_out_seeds({**body, "just_getting_started": False}) == {}


def test_one_good_answer_lifts_a_starting_out_topic():
    seed = difficulty.starting_out("concept:arrays")
    assert difficulty.update(seed, "concept:arrays", quality=0.8).level == 0
    said = difficulty.explain(difficulty.update(seed, "concept:arrays", quality=0.4))
    assert said.endswith('it started there from your "just getting started"')


def test_a_beginners_first_interview_starts_coding_easier(client, as_student, upstreams, engine_db):
    upstreams.m04.studied = ["concept:recursion"]
    upstreams.m04.just_getting_started = True
    upstreams.m04.coding = ["concept:recursion"]
    sid = client.post("/v1/interviews", json={"minutes": 30}, headers=as_student).json()["id"]
    started = client.post(f"/v1/interviews/{sid}/start", headers=as_student)
    assert started.status_code == 200, started.text
    db, _ = engine_db
    state = store.load_state(db, uuid.UUID(sid))
    assert state.grade_seeds["concept:recursion"].level == -1
    asked = [r for r in upstreams.m05.selected if r.get("difficulty_offset")]
    assert asked and asked[0]["difficulty_offset"]["concept:recursion"] == -0.5
