"""Practice rounds for one posting: any number of them, nothing asked twice by
accident, one question asked again on purpose, and a count of what was done.

The owner, 26 December: "the candidate shouldn't have a limit to practice, a
repetition shouldn't exist until the interviewer wants to test a previously
asked question", and "no forcing to use already available questions, it should
naturally happen".
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest

from backend_M06_Mock_Interview_Engine import adapters, items, llm, report, rounds, store
from backend_M06_Mock_Interview_Engine import engine as engine_module
from backend_M06_Mock_Interview_Engine.adapters.fixtures import (
    FixtureCoveragePlanner,
    LocalQuestions,
)
from backend_M06_Mock_Interview_Engine.agents.interviewer import ANGLE_TEXT, MOVE_RULES
from backend_M06_Mock_Interview_Engine.contracts import SessionStatus
from backend_M06_Mock_Interview_Engine.llm import LLMResult
from backend_M06_Mock_Interview_Engine.models import QuestionAttempt
from backend_M06_Mock_Interview_Engine.personas import persona
from backend_M06_Mock_Interview_Engine.report import NOT_SCORED, WRITTEN_NOT_SCORED

from .stubs import BankQuestions, NoClaims, StubLLM, scored_rows, verdict
from .test_engine import make
from .test_no_repeats import RepeatingQuestions

JD = uuid.UUID("0b1e0000-0000-4000-8000-0000000000aa")
POSTING = """Inside sales associate, Learnly (made up).
Call students who asked about a course and answer their questions.
Follow up until they decide, and note every call in the CRM.
Targets are set weekly. Training for ten days is unpaid.
Write to hiring@learnly.example or call +91 98765 43210. https://learnly.example/jobs"""

#: Sixteen questions no two of which share the words that carry them.
ASKS = [
    "Please introduce yourself for this inside sales opening.",
    "Tell me about a time a stranger refused your request and what followed.",
    "Your weekly target is ten enrolments and Thursday shows four. What happens on Friday?",
    "The training lasts ten days without pay. How have you planned for that?",
    "A parent says the fees are too high. What is your reply?",
    "Two leads ring at the same moment. Whom do you pick up?",
    "The CRM shows a student was called six times this month. What do you decide?",
    "Which college project taught you to handle criticism?",
    "Your manager listens in and dislikes your opening sentence. How do you respond?",
    "A webinar brought sixty signups yesterday. How would you order them?",
    "Someone on chat wants a refund before joining. What would you type?",
    "An enrolled learner stops attending after week two. What is your move?",
    "Your notes and a colleague's notes disagree about a caller. What now?",
    "A competitor advertises a cheaper certificate. How do you position ours?",
    "The office is far from your hostel. What would mornings look like?",
    "Suppose nobody answers until evening. How would you rearrange the shift?",
]


def question(ask: str, bank: int = 0, **extra) -> dict:
    return {
        "topic": "talking to students",
        "ask": ask,
        "points": ["Finds out what they need", "Says the next step", "Stays honest"],
        "follow_up": "What would you say first?",
        "hint": "Think of the last call you made.",
        "bank": bank,
        **extra,
    }


class RoundWriter(StubLLM):
    """A model that also writes rounds: a batch for each time it is asked, and
    one question at a time where the bank could only repeat."""

    def __init__(
        self, *batches, theme: str = "", fresh=(), fails: str | None = None, work="technical", **kw
    ):
        super().__init__([verdict(band="at", justification="held")] * 200, **kw)
        self.batches, self.fresh, self.theme, self.fails = list(batches), list(fresh), theme, fails
        self.written: list[dict] = []
        self.work = work
        self.one: list[str] = []

    def structured(self, *, job, system, user, schema) -> LLMResult:
        if job == llm.JOB_ROUND:
            self.written.append({"system": system, "user": user})
            if self.fails:
                return LLMResult(ok=False, reason=self.fails, job=job, model="stub")
            batch = self.batches.pop(0) if self.batches else []
            data = {"work": self.work, "theme": self.theme, "questions": batch}
            return LLMResult(ok=True, data=data, job=job, tier="generation", model="stub")
        if job == llm.JOB_FRESH:
            self.one.append(user)
            if not self.fresh:
                return LLMResult(ok=False, reason="none left", job=job, model="stub")
            data = {"theme": "", "questions": [question(self.fresh.pop(0))]}
            return LLMResult(ok=True, data=data, job=job, tier="generation", model="stub")
        return super().structured(job=job, system=system, user=user, schema=schema)


def batch(start: int = 0, size: int = 8) -> list[dict]:
    return [question(a) for a in ASKS[start : start + size]]


class Posting(FixtureCoveragePlanner):
    def __init__(self):
        super().__init__(
            jd={
                "id": str(JD),
                "company_name": "Learnly",
                "role_title": "Inside Sales Associate",
                "raw_text": POSTING,
                "requirements": [
                    {"id": "r1", "text": "Good spoken English", "measured_by": ["communication"]},
                    {"id": "r2", "text": "CRM", "measured_by": []},
                ],
            }
        )


class NoBank(LocalQuestions):
    def select(self, request):
        return None


def begin(db, writer, which="hr", candidate=None, minutes=10, **upstreams):
    upstreams = {"m02": Posting(), "m05": NoBank(), "m01": NoClaims(), **upstreams}
    engine = make(db, llm=writer, **upstreams)
    row, _ = store.create_session(
        engine.db,
        candidate_id=candidate or uuid.uuid4(),
        kind="mock",
        mode="practice",
        minutes=minutes,
        jd_id=JD,
        round_id=which,
    )
    return engine, row


def play(engine, row, said="I'd ask what they need first, then answer that.", limit=60):
    if engine.state(row.id).status is SessionStatus.planned:
        engine.start(row.id)
    for _ in range(limit):
        state = engine.state(row.id)
        if state.status is not SessionStatus.live or state.open_turn_id is None:
            break
        if state.plan.segments[state.current_segment].kind == "closing":
            engine.end(row.id, "ended_by_student")
            break
        engine.answer(row.id, state.open_turn_id, said)
    return engine.state(row.id)


def new_questions(state):
    return [
        t
        for t in state.transcript
        if t.role == "interviewer" and t.probe_move is None and t.question_source == "written"
    ]


# ── a round ───────────────────────────────────────────────────────────────


def test_a_round_asks_what_was_written_for_the_posting(db):
    writer = RoundWriter(batch())
    engine, row = begin(db, writer)
    state = engine.plan(row.id)
    assert [s.kind for s in state.plan.segments] == ["behavioural", "closing"], "no warm-up"
    assert state.plan.segments[0].title == "HR round"
    state = play(engine, row)
    said = [t.question_text for t in new_questions(state)]
    assert said == ASKS[: len(said)] and len(said) >= 3
    assert len(writer.written) == 1, "written once, when the round is planned"


def test_nobody_in_the_posting_is_sent_to_a_model(db):
    writer = RoundWriter(batch())
    engine, row = begin(db, writer)
    engine.plan(row.id)
    sent = writer.written[0]["user"]
    assert "unpaid" in sent and "CRM" in sent
    for private in ("hiring@", "98765", "https://"):
        assert private not in sent


def test_a_second_round_repeats_nothing_from_the_first(db):
    student = uuid.uuid4()
    first = RoundWriter(batch(0))
    engine, row = begin(db, first, candidate=student)
    asked = [t.question_text for t in new_questions(play(engine, row))]
    # The model offers the old ones again, in other words too, and then new ones.
    reworded = "Your weekly target is ten enrolments, Thursday shows four. Friday, what happens?"
    second = RoundWriter([question(asked[0]), question(reworded), *batch(8, 3)], batch(11, 5))
    engine, row = begin(db, second, candidate=student)
    now = [t.question_text for t in new_questions(play(engine, row))]
    assert now and not set(now) & set(asked)
    assert reworded not in now
    assert all(q[:60] in second.written[0]["user"] for q in asked), "it is told what was asked"


def test_a_bank_question_is_used_only_when_the_round_picks_it(db):
    bank = BankQuestions()

    def run(picks):
        writer = RoundWriter([question(ASKS[0]), *picks, *batch(4)])
        engine, row = begin(db, writer, which="hr", m05=bank)
        engine._offered = lambda *_a: offered
        return engine.plan(row.id), writer

    raw = next(i for i in bank.items if i["stem"])
    offered = [items.from_m05(raw, round_type="dsa_verbal", source="m05_bank")]
    state, writer = run([question("copied, badly", bank=1)])
    assert offered[0].stem in writer.written[0]["user"]
    chosen = [e["item"] for e in state.round_questions if e["item"]["source"] == "m05_bank"]
    assert [c["stem"] for c in chosen] == [offered[0].stem], "as it stands in the bank"
    state, _ = run([])
    assert all(e["item"]["source"] == "written" for e in state.round_questions), "no quota"


def test_bank_questions_offered_are_ones_the_student_never_had(db):
    bank = BankQuestions()
    student = uuid.uuid4()
    engine, row = begin(db, RoundWriter(batch()), which="hr", candidate=student, m05=bank)
    kind = bank.items[0]["round_types"][0]
    chosen = rounds.Round("hr", "t", "a", "behavioural", 10, "b", bank=kind)
    state = engine.state(row.id)
    all_of_them = engine._offered(row, state, chosen, [])
    assert 0 < len(all_of_them) <= rounds.OFFERED
    ids = [i.question_id for i in all_of_them]
    assert len(set(ids)) == len(ids)
    left = engine._offered(row, state, chosen, [all_of_them[0].stem])
    assert all_of_them[0].stem not in [i.stem for i in left]
    assert all(r.get("preview") for r in bank.requests if r.get("round_type") == kind)


# ── asked again, on purpose ───────────────────────────────────────────────


def test_one_that_did_not_hold_up_comes_back_once_and_is_announced(db, monkeypatch):
    student = uuid.uuid4()
    engine, row = begin(db, RoundWriter(batch(0)), candidate=student)
    old = {"item": items.to_dict(rounds.item_from(question(ASKS[3])))}
    due = rounds.Again(item=old["item"], at=datetime(2026, 12, 20, tzinfo=UTC))
    monkeypatch.setattr(rounds, "due_again", lambda *_a: due)
    engine, row = begin(db, RoundWriter(batch(4)), candidate=student)
    state = play(engine, row)
    again = [t for t in new_questions(state) if t.question_text == ASKS[3]]
    assert len(again) == 1
    assert "You answered this one on 20 December." in again[0].text


def test_what_is_due_again(db):
    student = uuid.uuid4()
    engine, row = begin(db, RoundWriter(batch(0)), candidate=student)
    state = play(engine, row)
    assert rounds.due_again(db, student, JD, "hr") is None, "everything held up"
    weak = new_questions(state)[1]
    attempt = db.exec(
        store.select(QuestionAttempt).where(QuestionAttempt.question_turn_id == weak.turn_id)
    ).one()
    attempt.outcome = "gap:surface"
    db.add(attempt)
    db.commit()
    due = rounds.due_again(db, student, JD, "hr")
    assert due is not None and due.item["stem"] == weak.question_text
    assert rounds.due_again(db, student, JD, "work") is None, "another round's own questions"
    db.add(
        QuestionAttempt(
            candidate_id=student,
            question_key=attempt.question_key,
            session_id=row.id,
            question_turn_id=uuid.uuid4(),
            outcome="gap:surface",
        )
    )
    db.commit()
    assert rounds.due_again(db, student, JD, "hr") is None, "tested again once, not for ever"


# ── a scene ───────────────────────────────────────────────────────────────


def test_a_role_play_stays_in_the_part(db):
    writer = RoundWriter(batch(4, 6), theme="a parent comparing two courses")
    engine, row = begin(db, writer, which="roleplay")
    state = play(engine, row)
    assert state.plan.segments[0].title == "Role play: a parent comparing two courses"
    later = new_questions(state)[1:]
    assert later
    for turn in later:
        assert turn.text == turn.question_text, "nobody says 'next question' inside the scene"
    playing = [c for c in writer.stream_calls if "a parent comparing two courses" in str(c)]
    assert playing, "a follow-up is asked as that person"


@pytest.mark.parametrize(
    ("theme", "who"),
    [("student who called", "a student who called"), ("an angry client.", "an angry client")],
)
def test_a_role_play_says_it_is_one(theme, who):
    said = rounds.write(
        RoundWriter(batch(4, 6), theme=theme), rounds.ROUNDS["roleplay"], {"raw_text": POSTING}, 5
    )
    assert said.items[0].stem == f"Let's do a role play. You have the job, and I'm {who}. {ASKS[4]}"
    assert (said.theme, said.items[1].stem, said.items[1].playing) == (who, ASKS[5], who)


def test_a_discussion_has_three_people_in_it(db):
    writer = RoundWriter(batch(8, 6), theme="Should training be paid?")
    engine, row = begin(db, writer, which="discussion")
    state = engine.plan(row.id)
    assert len(state.plan.panel) == 3
    state = play(engine, row)
    speakers = [t.speaker_id for t in new_questions(state)]
    assert speakers[0] == state.plan.panel[0]
    assert len(set(speakers)) == 3, speakers
    # The notes say who put each question, and what they were there for.
    told = report.build(state, store.events_for(db, row.id), engine.clock()).questions
    parts = [q.asked_by.split(", ")[1] for q in told]
    assert (parts[0], parts[1]) == ("moderator", "in the discussion"), parts
    assert [persona(s).name for s in speakers] == [q.asked_by.split(", ")[0] for q in told]


@pytest.mark.parametrize("which", ["work", "case"])
def test_a_job_about_people_is_asked_about_by_someone_who_works_with_people(db, which):
    """26 Dec, live: a backend developer led a round on calling students, and "whom would you call
    first" went down to "what steps would you take to present that project"."""
    engine, row = begin(db, RoundWriter(batch(), work="people"), which=which, minutes=15)
    plan = engine.plan(row.id).plan
    assert plan.segments[0].kind == "behavioural"
    assert "behavioural" in persona(plan.panel[0]).domain_bias
    engine, row = begin(db, RoundWriter(batch(), work="technical"), which=which, minutes=15)
    assert engine.plan(row.id).plan.segments[0].kind == "technical"


def test_a_scene_never_asks_for_what_only_the_company_knows():
    """26 Dec, live: the notes marked a student down for not giving a payment plan nobody had told
    them about, and the parent being played said "we expect 4-5 hours a week"."""
    assert "a price, a discount, a payment plan" in rounds.SYSTEM
    assert "You do not work for the company" in MOVE_RULES["in_part"]
    assert "never ask how it went" in MOVE_RULES["rung_people"]


def test_half_a_scene_is_never_joined_to_half_of_another(db):
    thin = batch(0, 2)
    writer = RoundWriter(thin, batch(4, 6), theme="a parent")
    engine, row = begin(db, writer, which="roleplay")
    stems = [e["item"]["stem"] for e in engine.plan(row.id).round_questions]
    assert not {q["ask"] for q in thin} & set(stems)


# ── when it cannot be written ─────────────────────────────────────────────


def test_nothing_is_recorded_when_it_cannot_be_written(db):
    engine, row = begin(db, RoundWriter(fails="HTTP 500"))
    with pytest.raises(rounds.RoundUnwritten):
        engine.plan(row.id)
    state = engine.state(row.id)
    assert state.status is SessionStatus.planned and state.plan is None
    engine.llm = RoundWriter(batch())
    assert engine.plan(row.id).plan is not None, "the next try starts clean"


def test_the_bank_alone_is_still_a_round(db):
    engine, row = begin(db, RoundWriter(fails="HTTP 500"))
    bank = BankQuestions()
    kind = bank.items[0]["round_types"][0]
    same = [i for i in bank.items if kind in i["round_types"]]
    offered = [items.from_m05(i, round_type=kind, source="m05_bank") for i in same][:4]
    engine._offered = lambda *_a: offered
    state = engine.plan(row.id)
    assert [e["item"]["stem"] for e in state.round_questions] == [o.stem for o in offered]


def test_a_resume_round_needs_a_resume(db):
    engine, row = begin(db, RoundWriter(batch()), which="resume")
    with pytest.raises(rounds.RoundUnwritten, match="resume"):
        engine.plan(row.id)


def test_a_resume_round_reads_the_resume(db):
    writer = RoundWriter(batch())
    engine = make(db, llm=writer, m02=Posting(), m05=NoBank())
    row, _ = store.create_session(
        engine.db,
        candidate_id=uuid.uuid4(),
        kind="mock",
        mode="practice",
        minutes=10,
        jd_id=JD,
        round_id="resume",
        include_resume=True,
    )
    engine.plan(row.id)
    assert "crop-disease classifier" in writer.written[0]["user"]


# ── the interviews planned from the bank ──────────────────────────────────


def test_a_new_question_is_asked_where_the_bank_could_only_repeat(db):
    student = uuid.uuid4()
    first = RoundWriter()
    engine = make(db, llm=first, m05=BankQuestions(), m01=NoClaims())
    row, _ = store.create_session(
        engine.db, candidate_id=student, kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    old = {t.question_id for t in engine.state(row.id).transcript if t.question_id is not None}
    engine.end(row.id, "ended_by_student")
    assert old
    fresh = "Two students need the same locker. How would you decide who gets it?"
    writer = RoundWriter(fresh=[fresh])
    engine = make(db, llm=writer, m05=RepeatingQuestions(), m01=NoClaims())
    row, _ = store.create_session(
        engine.db, candidate_id=student, kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    opening = [t for t in engine.state(row.id).transcript if t.role == "interviewer"][0]
    assert opening.question_text == fresh and opening.question_source == "written"
    assert writer.one, "it is told the question it stands in for"


# ── over HTTP ─────────────────────────────────────────────────────────────


@pytest.fixture
def posting():
    upstreams = adapters.fixture_upstreams(m02=Posting(), m05=NoBank(), m01=NoClaims())
    adapters.set_upstreams(upstreams)
    yield upstreams
    adapters.set_upstreams(None)


def create(client, headers, **body):
    return client.post(
        "/v1/interviews", headers=headers, json={"mode": "practice", "minutes": 10, **body}
    )


def test_the_page_lists_every_round_and_counts_what_was_done(client, posting, as_student):
    llm.set_llm(RoundWriter(batch(0), batch(8)))
    before = client.get(f"/v1/interviews/rounds?jd_id={JD}", headers=as_student).json()
    assert [r["id"] for r in before["rounds"]] == [rounds.FULL, *rounds.ROUNDS]
    assert (before["company"], before["practised"]) == ("Learnly", 0)
    assert before["measured_by"] == ["communication"]
    made = create(client, as_student, jd_id=str(JD), round="hr")
    assert made.status_code == 201, made.text
    sid = made.json()["id"]
    assert made.json()["round"] == "hr"
    assert client.post(f"/v1/interviews/{sid}/plan", headers=as_student).status_code == 200
    opened = client.get(f"/v1/interviews/rounds?jd_id={JD}", headers=as_student).json()
    assert opened["practised"] == 0, "opened is not practised"
    state = client.post(f"/v1/interviews/{sid}/start", headers=as_student).json()
    said = {"text": "I'd ask what they need first.", "question_turn_id": state["open_turn_id"]}
    answered = client.post(f"/v1/interviews/{sid}/answer", headers=as_student, json=said)
    assert answered.status_code == 200, answered.text
    client.post(f"/v1/interviews/{sid}/end", headers=as_student, json={})
    after = client.get(f"/v1/interviews/rounds?jd_id={JD}", headers=as_student).json()
    hr = next(r for r in after["rounds"] if r["id"] == "hr")
    assert (hr["practised"], after["practised"], hr["last_session_id"]) == (1, 1, sid)
    who = as_student["X-Candidate-Id"]
    listed = client.get(f"/v1/interviews/by-candidate/{who}", headers=as_student).json()
    assert (listed[0]["jd_id"], listed[0]["round"]) == (str(JD), "hr")


def test_another_student_cannot_read_the_counts(client, posting, as_student):
    url = f"/v1/interviews/rounds?jd_id={JD}&candidate_id={uuid.uuid4()}"
    assert client.get(url, headers=as_student).status_code == 403


@pytest.mark.parametrize("body", [{"round": "hr"}, {"round": "wrestling", "jd_id": str(JD)}])
def test_a_round_needs_a_posting_and_a_name(client, posting, as_student, body):
    assert create(client, as_student, **body).status_code == 422


def test_the_student_is_told_to_try_again(client, posting, as_student):
    llm.set_llm(RoundWriter(fails="HTTP 500"))
    sid = create(client, as_student, jd_id=str(JD), round="hr").json()["id"]
    for step in ("plan", "start"):
        said = client.post(f"/v1/interviews/{sid}/{step}", headers=as_student)
        assert said.status_code == 503 and "Try again" in said.json()["detail"], step


def test_a_round_waits_for_the_students_own_key(client, posting, as_student, monkeypatch):
    llm.set_llm(RoundWriter(batch()))
    sid = create(client, as_student, jd_id=str(JD), round="hr").json()["id"]
    monkeypatch.setattr(engine_module, "needs_student_key", lambda _c: True)
    assert client.post(f"/v1/interviews/{sid}/plan", headers=as_student).status_code == 409


# ── the checks on what is written ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "fine"),
    [
        (question(ASKS[4]), True),
        (question(""), False),
        (question("Ask [company] about it, how would you?"), False),
        (question(ASKS[4], points=[]), False),
        (question("word " * 100 + "?"), False),
    ],
)
def test_what_may_be_asked(raw, fine):
    assert rounds.usable(raw, []) is fine


def test_the_same_question_in_other_words():
    a = "A parent says the course fees are too high for the family. What do you say?"
    b = "What would you say when a parent tells you the course fees are too high?"
    assert rounds.same_question(a, b)
    assert not rounds.same_question(a, ASKS[6])


def test_a_written_question_is_kept_whole():
    made = rounds.item_from(question(ASKS[4]), playing="a parent")
    kept = items.from_dict(json.loads(json.dumps(items.to_dict(made))))
    assert (kept.stem, kept.playing, kept.source) == (ASKS[4], "a parent", "written")


def test_the_notes_say_it_has_no_score(db):
    engine, row = begin(db, RoundWriter(batch()))
    play(engine, row)
    assert NOT_SCORED["written"] == WRITTEN_NOT_SCORED
    assert not [r for r in scored_rows(db, row.id) if r.question_id], "nothing is sent to be scored"


def test_the_goal_line_says_how_many_it_left_unnamed():
    from datetime import date

    from backend_M06_Mock_Interview_Engine import report

    ids = ["sql", "hashing", "trees", "graphs"]
    goal = {"title": "Analyst", "competencies": [{"concept_id": i, "name": i.title()} for i in ids]}
    asked = [(i, i) for i in ids]
    four = report.goal_line({"goals": [goal]}, asked, date(2026, 12, 26))
    assert "about 4 of the 4 topics" in four and "(Sql, Hashing, Trees and 1 more)" in four
    three = report.goal_line({"goals": [goal]}, asked[:3], date(2026, 12, 26))
    assert "(Sql, Hashing, Trees)" in three


def test_a_people_round_asks_about_what_they_did_never_the_theory():
    from backend_M06_Mock_Interview_Engine import difficulty
    from backend_M06_Mock_Interview_Engine.phrasebook import ANGLE_RUNGS

    used: list[str] = []
    for level in (0, 1, -1, 2):
        used.append(difficulty.angle_for(level, used, people=True))
    assert tuple(used) == difficulty.PEOPLE
    assert difficulty.angle_for(0, []) == "mechanism"  # a technical round still goes underneath
    assert set(difficulty.PEOPLE) <= set(ANGLE_TEXT) & set(ANGLE_RUNGS)
    assert "Never ask for a theory" in MOVE_RULES["rung_people"].replace("\n", " ")


@pytest.mark.parametrize(
    ("kind", "extra", "people"),
    [
        ("behavioural", {}, True),
        ("technical", {}, False),
        ("behavioural", {"playing": "a father"}, False),
        ("behavioural", {"source": "m01_probe"}, False),
    ],
)
def test_which_rounds_are_about_people(kind, extra, people):
    from types import SimpleNamespace

    from backend_M06_Mock_Interview_Engine import engine

    state = SimpleNamespace(
        mode="practice",
        kind="mock",
        track=None,
        extra_depth_segment=None,
        current_segment=0,
        current_item={"source": "written", **extra},
        ladder_is_retry=False,
        transcript=[],
        plan=SimpleNamespace(segments=[SimpleNamespace(index=0, kind=kind)]),
    )
    who = SimpleNamespace(max_generic_rungs=1, max_depth=3, hints_available=True)
    keep = engine.speaker
    engine.speaker = lambda _state: who
    try:
        assert engine.ladder_config(state).people is people
    finally:
        engine.speaker = keep


@pytest.mark.parametrize(
    "line",
    [
        "Do you have any family commitments that could affect the training?",
        "Tell me about your family background.",
    ],
)
def test_nobody_is_asked_about_their_family(line):
    from backend_M06_Mock_Interview_Engine.agents.guard import screen

    assert not screen(line, "neutral").ok


@pytest.mark.parametrize(
    "kind", ["clarify", "challenge", "answer_briefly", "ask_evidence", "simplify"]
)
def test_someone_playing_a_part_replies_as_that_person(kind):
    from backend_M06_Mock_Interview_Engine.contracts import Move, ProbeLadderState
    from backend_M06_Mock_Interview_Engine.ladder import Outcome, in_part

    judged = Outcome(move=Move(kind=kind), success=False, quality=0.4, break_depth=1)
    fresh = ProbeLadderState(concept_id="")
    said = in_part(judged, fresh, turns=2)
    assert (said.move.kind, said.move.angle, said.move.depth) == ("rung", "in_part", 1)
    assert said.break_depth is None and said.quality == 0.4  # still in the notes
    done = ProbeLadderState(concept_id="", depth=2, moves=["rung", "rung"])
    assert in_part(judged, done, turns=2).move.kind == "move_on"


@pytest.mark.parametrize(
    "kind", ["end_session", "redirect_conduct", "give_time", "acknowledge", "move_on"]
)
def test_some_things_are_said_out_of_the_part(kind):
    from backend_M06_Mock_Interview_Engine.contracts import Move, ProbeLadderState
    from backend_M06_Mock_Interview_Engine.ladder import Outcome, in_part

    outcome = Outcome(move=Move(kind=kind), success=None)
    assert in_part(outcome, ProbeLadderState(concept_id=""), turns=2) is outcome


def test_the_judge_knows_a_question_to_the_customer_is_part_of_the_job():
    from dataclasses import replace

    from backend_M06_Mock_Interview_Engine.agents.strategist import user_message
    from backend_M06_Mock_Interview_Engine.items import Item

    asked, said = "Why should I enrol?", "What do you study?"
    plain = Item(stem=asked, source="written")
    scene = user_message(replace(plain, playing="a doubtful student"), 0, asked, said)
    assert "speaks as a doubtful student" in scene and "IS an answer" in scene
    assert "SCENE" not in user_message(plain, 0, asked, said)
