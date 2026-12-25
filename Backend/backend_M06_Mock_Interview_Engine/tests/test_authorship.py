"""The concern card (26 Dec): typed answers that read as an AI tool's, raised once at the end.

A false alarm tells a student who wrote their own answer that they did not, so most of these are
about what must NOT raise it.
"""

from __future__ import annotations

import uuid

import pytest

from backend_M06_Mock_Interview_Engine import adapters, report, store
from backend_M06_Mock_Interview_Engine.authorship import LAYOUT, MIN_WORDS, PASTED, seen_in

from .stubs import BankQuestions, NoClaims, StubLLM, verdict
from .test_engine import make

#: The shape of a real pasted reply from a test interview.
CHATBOT = (
    "Yes, it's overfitting. I would focus on **controlling the complexity of the tree**.\n\n"
    "1\\. **Limit the depth:** Restrict how deep the tree can grow so it does not learn patterns "
    "that are only in the training data.\n\n"
    "2\\. **Minimum samples per leaf:** Make sure every leaf holds enough samples that one odd "
    "row cannot decide the prediction by itself."
)
#: Written well, by a person: long words, a dash, a numbered list, no layout.
OWN = (
    "It is overfitting — the tree has memorised the training rows. I would do three things. "
    "1. Limit the depth, so it cannot keep splitting until every leaf is one row. 2. Ask for a "
    "minimum number of samples in a leaf. 3. Prune with cost-complexity pruning and choose alpha "
    "by cross-validation, because the validation score is the one that generalises."
)


def test_a_chatbots_layout_is_seen():
    assert seen_in(CHATBOT) == [LAYOUT]
    assert seen_in("### Why\n" + OWN) == [LAYOUT]


def test_a_well_written_answer_is_not():
    assert len(OWN.split()) >= MIN_WORDS
    assert seen_in(OWN) == []


def test_pasting_is_seen_only_when_most_of_the_answer_was_pasted():
    assert seen_in(OWN, pasted_chars=len(OWN)) == [PASTED]
    assert seen_in(OWN, pasted_chars=len(OWN) // 3) == [], "a pasted term or line is not an answer"


@pytest.mark.parametrize(
    "line",
    [
        "Here's a concise answer you could use:",
        "Here is a clear, structured explanation:",
        "As an AI language model, I can explain it.",
        "In an interview, you could say this.",
        "Sample answer:",
    ],
)
def test_the_lines_a_chatbot_writes_around_an_answer(line):
    (seen,) = seen_in(f"{line} {OWN}")
    assert "It has a line chatbots write" in seen


@pytest.mark.parametrize(
    "line",
    [
        "Sure, here's how I would answer that.",
        "Here is the version we shipped in the end, and why.",
        "Here's an example from my project.",
        "Certainly. Let me explain it with a small case.",
        "The model's answer was wrong for a week before we saw it.",
        "Let me know if you want me to go deeper.",
    ],
)
def test_what_people_say_in_an_interview_is_not_one_of_them(line):
    assert seen_in(f"{line} {OWN}") == []


def test_code_and_the_canvas_are_never_looked_at():
    code = "```\n# read the rows\n## then sort\n" + "x = 1\n" * 60 + "```"
    assert seen_in(code, pasted_chars=len(code)) == []
    said = "I would put a cache before the database."
    canvas = (
        f"{said}\n\n---\nMy design, as drawn on the canvas:\n# NODES\n" + "**api** **db** " * 40
    )
    assert seen_in(canvas) == []


def test_a_short_answer_is_left_alone():
    assert seen_in("**Overfitting** and **high variance**.", pasted_chars=38) == []


# ── in a session ──────────────────────────────────────────────────────────


def live(db):
    engine = make(db, llm=StubLLM([verdict()] * 40), m05=BankQuestions(), m01=NoClaims())
    row, _ = store.create_session(
        engine.db, candidate_id=uuid.uuid4(), kind="mock", mode="mock", minutes=30
    )
    engine.start(row.id)
    return engine, row


def answered(engine, row, text, **kw):
    return engine.answer(row.id, engine.state(row.id).open_turn_id, text, **kw)


def notes(engine, row):
    state = engine.state(row.id)
    return report.build(state, store.events_for(engine.db, row.id), engine.clock())


def test_the_concern_is_raised_once_the_interview_is_over(db):
    engine, row = live(db)
    answered(engine, row, CHATBOT)
    assert notes(engine, row).concern is None, "never mid-interview"
    engine.end(row.id, "ended_by_student")

    raised = notes(engine, row).concern
    assert raised is not None
    (one,) = raised.answers
    assert one.question == notes(engine, row).questions[0].question
    assert one.seen == [LAYOUT]
    assert "One answer looks" in raised.text and "If you wrote it yourself" in raised.text
    assert "Learning with AI is a good thing" in raised.text
    assert "changed nothing" in raised.assurance


def test_a_question_and_its_follow_ups_are_listed_once(db):
    engine, row = live(db)
    answered(engine, row, CHATBOT)
    answered(engine, row, OWN, pasted_chars=len(OWN))
    engine.end(row.id, "ended_by_student")
    raised = notes(engine, row).concern
    assert [a.seen for a in raised.answers] == [[LAYOUT, PASTED]]


def test_the_concern_changes_no_judgement(db):
    """Two interviews, the same words, one pasted: the notes are the same but for the card."""
    built = []
    for pasted in (None, len(OWN)):
        engine, row = live(db)
        answered(engine, row, OWN, pasted_chars=pasted)
        engine.end(row.id, "ended_by_student")
        built.append(notes(engine, row))
    plain, card = built
    assert plain.concern is None and card.concern is not None
    assert [q.status for q in plain.questions] == [q.status for q in card.questions]
    assert plain.summary.status_counts == card.summary.status_counts


def test_a_spoken_answer_raises_nothing(db):
    engine, row = live(db)
    answered(engine, row, CHATBOT, asr={"mean_confidence": 0.9, "unsure": []}, pasted_chars=400)
    engine.end(row.id, "ended_by_student")
    assert notes(engine, row).concern is None


def test_the_room_sends_a_count_and_the_log_keeps_only_that(client, as_student):
    adapters.set_upstreams(adapters.fixture_upstreams(m05=BankQuestions(), m01=NoClaims()))
    sid = client.post("/v1/interviews", json={"minutes": 30}, headers=as_student).json()["id"]
    state = client.post(f"/v1/interviews/{sid}/start", headers=as_student).json()
    body = {"question_turn_id": state["open_turn_id"], "text": OWN, "pasted_chars": len(OWN)}
    assert client.post(f"/v1/interviews/{sid}/answer", json=body, headers=as_student).is_success
    client.post(f"/v1/interviews/{sid}/end", headers=as_student)
    raised = client.get(f"/v1/interviews/{sid}/report", headers=as_student).json()["concern"]
    assert raised["answers"][0]["seen"] == [PASTED]
