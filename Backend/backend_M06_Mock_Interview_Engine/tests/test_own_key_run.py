"""26 December: one live practice interview by a student on their own Groq key.

* Three of the four explanations were never written: a key gives a model 8,000
  tokens a minute, and the refusals counted as tries.
* One reply went unchecked for the same reason, and the two right answers
  before it were shown as "Not judged".
* A follow-up asked for the point the first answer had made.
* "If B must be directly next to C then yes" was noted as believing it must.
* "I think I said that already" was answered with the same question again.
* A data scientist opened an aptitude round with "Let's talk about learning
  from data."
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from sqlmodel import Session, select

from backend_M06_Mock_Interview_Engine import llm as models
from backend_M06_Mock_Interview_Engine import notes_writer
from backend_M06_Mock_Interview_Engine.agents.strategist import is_condition, parse_verdict
from backend_M06_Mock_Interview_Engine.contracts import ProbeLadderState, still_missing
from backend_M06_Mock_Interview_Engine.ladder import Context
from backend_M06_Mock_Interview_Engine.models import QuestionWriteup
from backend_M06_Mock_Interview_Engine.orchestration.graph import _on_own_subject
from backend_M06_Mock_Interview_Engine.personas import personas
from backend_M06_Mock_Interview_Engine.phrasebook import LINES
from backend_M06_Mock_Interview_Engine.report import QuestionReport, _status
from backend_M06_Mock_Interview_Engine.state import SessionState, _thread
from backend_M06_Mock_Interview_Engine.thread import said_already

from .stubs import verdict
from .test_answer_types import RIGHT, last_line, live, reply
from .test_answer_types import said as model_says
from .test_controller import go, said, thread
from .test_notes_writer import EXPLAINED, ended, shown
from .test_reactions import ITEM

BUSY = (
    'HTTP 429: {"error":{"message":"Rate limit reached for model `openai/gpt-oss-20b` on tokens '
    'per minute (TPM): Limit 8000, Used 5827, Requested 2314. Please try again in %s. Need more"}}'
)


# ── how long a refusal is for ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("named", "seconds"),
    [
        ("1.057499999s", 1.057499999),
        ("850ms", 0.85),
        ("14m24s", 864),
        ("2m", 120),
        ("1h2m3.5s", 3723.5),
        ("a while", models.LIMIT_WAIT_S),
    ],
)
def test_a_refusal_says_how_long_it_is_for(named, seconds):
    assert models.limited_for(BUSY % named) == pytest.approx(seconds)


@pytest.mark.parametrize("reason", [None, "", "HTTP 500: try again in 3s", "timeout after 4s"])
def test_any_other_failure_is_not_a_limit(reason):
    assert models.limited_for(reason) is None


# ── in a turn: wait a moment, or ask the other model ─────────────────────


def answering(monkeypatch, *refusals):
    """A client whose first calls are refused with these; what each call asked for."""
    client = models.OpenAICompatLLM()
    asked: list[str] = []

    def fetch(route, body, timeout, *, background=False):
        asked.append(route.model)
        if len(asked) <= len(refusals):
            return None, refusals[len(asked) - 1]
        return {"choices": [{"message": {"content": '{"a": 1}'}}]}, None

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    monkeypatch.setattr(client, "_fetch_within", fetch)
    return client, asked


def judge(client):
    return client.structured(job=models.JOB_STRATEGIST, system="s", user="u", schema={})


def test_a_busy_judge_is_replaced_by_the_other_model(monkeypatch):
    client, asked = answering(monkeypatch, BUSY % "9.7s")
    result = judge(client)
    assert result.ok and len(asked) == 2 and asked[0] != asked[1]
    assert (result.model, result.tier) == (asked[1], "generation")


def test_a_short_wait_is_waited_out_on_the_same_model(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr(models.time, "sleep", slept.append)
    client, asked = answering(monkeypatch, BUSY % "1.05s")
    assert judge(client).ok and asked[0] == asked[1] and slept == [pytest.approx(1.1)]


def test_both_models_busy_is_a_failure_after_two_calls(monkeypatch):
    client, asked = answering(monkeypatch, BUSY % "9.7s", BUSY % "9.7s", BUSY % "9.7s")
    result = judge(client)
    assert not result.ok and len(asked) == 2


def test_an_ordinary_failure_is_not_asked_again(monkeypatch):
    client, asked = answering(monkeypatch, "no answer within 4s")
    assert not judge(client).ok and len(asked) == 1


def test_one_key_is_not_asked_again_at_once(monkeypatch):
    client = models.OpenAICompatLLM()
    calls = []

    def refuse(request, timeout):
        calls.append(request)
        raise models.urllib.error.HTTPError(
            "u", 429, "busy", {}, SimpleNamespace(read=lambda: b"try again in 9s", close=lambda: 0)
        )

    monkeypatch.setattr(models.urllib.request, "urlopen", refuse)
    route = SimpleNamespace(
        model="m", keys=["one"], provider=SimpleNamespace(name="groq", base_url="http://x")
    )
    _, error = client._open(route, {}, 1.0)
    assert len(calls) == 1 and models.limited_for(error) == 9


# ── the notes wait for the key's minute ──────────────────────────────────


class Limited:
    """Refuses this many notes calls for `wait`, then hands over to the stub."""

    available = True

    def __init__(self, llm, times: int, wait: str):
        self.llm, self.times, self.wait, self.calls = llm, times, wait, 0

    def structured(self, *, job, system, user, schema):
        self.calls += 1
        if self.calls <= self.times:
            return models.LLMResult(ok=False, reason=BUSY % self.wait, job=job, model="m")
        return self.llm.structured(job=job, system=system, user=user, schema=schema)


@pytest.fixture(autouse=True)
def _nobody_waits():
    notes_writer._waiting.clear()
    yield
    notes_writer._waiting.clear()


def test_a_busy_minute_is_waited_for_and_costs_no_try(engine):
    session_id, llm = ended(engine, notes={"notes_writeup": EXPLAINED})
    busy = Limited(llm, times=6, wait="9s")
    for _ in range(3):  # three times round: more than MAX_ATTEMPTS
        notes_writer._waiting.clear()
        notes_writer.generate(session_id, llm=busy, factory=lambda: Session(engine))
        assert shown(engine, session_id)[0] == "pending"
    with Session(engine) as db:
        assert db.exec(select(QuestionWriteup)).one().attempts == 0
    notes_writer._waiting.clear()
    notes_writer.generate(session_id, llm=busy, factory=lambda: Session(engine))
    status, q = shown(engine, session_id)
    assert status == "ready" and q.writeup is not None


def test_nothing_is_asked_while_it_waits(engine):
    session_id, llm = ended(engine, notes={"notes_writeup": EXPLAINED})
    busy = Limited(llm, times=2, wait="9s")
    for _ in range(4):  # the page asks every three seconds
        notes_writer.generate(session_id, llm=busy, factory=lambda: Session(engine))
    assert busy.calls == 2, "the writing tier and its fallback, once"
    assert 8 < notes_writer._waiting[session_id] - time.monotonic() < 10


def test_a_days_allowance_is_said_so(engine):
    session_id, llm = ended(engine, notes={"notes_writeup": EXPLAINED})
    busy = Limited(llm, times=2, wait="1h4m")
    notes_writer.generate(session_id, llm=busy, factory=lambda: Session(engine))
    assert shown(engine, session_id)[0] == "waiting"


# ── one unread reply does not undo the answers before it ─────────────────


def asked(outcome: str) -> QuestionReport:
    q = QuestionReport(question="Q", source="m05_bank", scored=True)
    q.exchanges = [SimpleNamespace(role="candidate", text="an answer")]
    q.outcome = outcome
    return q


def test_an_unread_last_reply_leaves_the_answers_before_it():
    status, _, detail = _status(asked("unjudged"), ["correct", "correct_incomplete"], [])
    assert status == "correct" and "last reply" in detail
    assert _status(asked("unjudged"), ["incorrect"], None)[0] == "incorrect"
    assert _status(asked("unjudged"), ["vague"], None)[0] == "vague"


def test_a_question_nothing_read_is_still_not_judged():
    status, _, detail = _status(asked("unjudged"), [], None)
    assert status == "not_judged" and "unavailable" in detail


# ── a point made once is not asked for again ─────────────────────────────

POINTS = {"kp_1": "Says totals cannot be compared without the base", "kp_2": "Uses a rate"}


def test_a_follow_up_does_not_ask_for_what_the_first_answer_said():
    follow_up = said("correct_incomplete", key_points_missing=["kp_1", "kp_2"])
    fresh = go(thread(0), follow_up, ctx=Context(key_points=POINTS))
    assert fresh.move.kind == "probe_missing"
    after = go(thread(1), follow_up, ctx=Context(key_points=POINTS, still_missing=[]))
    assert after.move.kind != "probe_missing"
    one_left = go(thread(1), follow_up, ctx=Context(key_points=POINTS, still_missing=["kp_2"]))
    assert one_left.move.other == POINTS["kp_2"]


@pytest.mark.parametrize(
    ("answers", "left"),
    [
        ([("correct", []), ("correct_incomplete", ["kp_1", "kp_2"])], []),
        ([("correct_incomplete", ["kp_2"]), ("correct_incomplete", ["kp_1"])], []),
        ([("incorrect", []), ("correct_incomplete", ["kp_1"])], ["kp_1"]),
        ([("correct_incomplete", [])], None),
        ([("dont_know", ["kp_1"])], None),
    ],
)
def test_the_question_remembers_what_nobody_has_said_yet(answers, left):
    ladder, state = ProbeLadderState(concept_id=""), SessionState.model_construct(topics={})
    for category, missing in answers:
        move = SimpleNamespace(kind="rung", part=None, angle=None)
        _thread(state, ladder, move, {"category": category, "missing": missing})
    assert ladder.still_missing == left
    assert still_missing(None, ["a"]) == ["a"]


# ── the condition of an "if" is not a claim ──────────────────────────────

WEIGHED = (
    "If B must be directly next to C then yes, it's the only one. If B can be anywhere to the "
    "right, then E, D, C, A, B also works."
)


def test_a_condition_is_not_a_false_claim():
    data = verdict(
        category="incorrect",
        severity="material",
        false_claim="B must be directly next to C",
        error_quote="B must be directly next to C",
        error_note="Only right of C.",
        misconception="thinks adjacency required",
    )
    v = parse_verdict(data, ITEM, answer=WEIGHED)
    assert (v.category, v.severity) == ("correct_incomplete", "none")
    assert v.false_claim is v.error_quote is v.misconception is None


@pytest.mark.parametrize(
    ("answer", "quote", "condition"),
    [
        ("Suppose the list is sorted. Then binary search works.", "the list is sorted", True),
        ("If B must be next to C, one order.", "If B must be next to C", True),
        ("If it is full, lookup is O(1).", "If it is full, lookup is O(1)", False),
        ("If it is full lookup is O(1). Then I stop.", "If it is full lookup is O(1)", False),
        ("If it is balanced, lookup is O(n).", "lookup is O(n)", False),
        ("B must be next to C. If B must be next to C, one order.", "B must be next to C", False),
        ("I'd say a hash map is sorted.", "a hash map is sorted", False),
        ("anything", "not in it", False),
        ("anything", None, False),
    ],
)
def test_only_the_condition_itself_is_let_go(answer, quote, condition):
    assert is_condition(quote, answer) is condition


# ── "I said that already" ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "answer",
    [
        "I think I said that already. Two orders then.",
        "I already told you, it is a rate.",
        "I've just explained that.",
        "As I said, we need the base.",
        "I mentioned that earlier.",
    ],
)
def test_it_is_heard(answer):
    assert said_already(answer)


@pytest.mark.parametrize(
    "answer",
    ["The array is already sorted.", "He said the server was down before.", "I would say a rate."],
)
def test_ordinary_answers_are_not(answer):
    assert not said_already(answer)


def test_they_had_said_it_so_the_interview_moves_on():
    ctx = Context(said_already=True)
    out = go(thread(1, categories=["correct"]), said("vague"), ctx=ctx)
    assert (out.move.kind, out.left, out.said_already) == ("move_on", "held", True)


def test_they_had_not_or_it_did_not_hold_so_nothing_changes():
    ctx = Context(said_already=True)
    for before in ([], ["incorrect"], ["dont_know"]):
        assert not go(thread(1, categories=before), said("vague"), ctx=ctx).said_already
    new = go(thread(1, categories=["correct"]), said("incorrect", severity="material"), ctx=ctx)
    assert new.move.kind == "challenge"


def test_the_panel_agrees_and_goes_on(db):
    engine, row = live(db, model_says("correct"), model_says("vague"), RIGHT)
    reply(engine, row, "It is a rate, so we need how many sat.")
    line = last_line(reply(engine, row, "I think I said that already, it is a rate."))
    assert any(line.text.startswith(lines.already_said) for lines in LINES.values()), line.text


# ── a greeting that fits the interview ───────────────────────────────────


@pytest.mark.parametrize(
    ("title", "own"), [("Aptitude and reasoning", False), ("Machine learning", True)]
)
def test_an_interviewer_names_their_subject_only_when_it_is_the_subject(title, own):
    part = SimpleNamespace(dropped_reason=None, persona_id="ml_isha", kind="technical", title=title)
    state = SimpleNamespace(plan=SimpleNamespace(segments=[part]))
    assert _on_own_subject(state, personas()["ml_isha"]) is own


def test_every_register_can_greet_by_name_alone():
    for lines in LINES.values():
        assert "Asha" in lines.greeting_plain.format(name="Asha")
