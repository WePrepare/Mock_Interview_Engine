"""The written explanation of each answer, after the session (2026-10-24).

The notes said WHAT happened — a status, the student's wrong sentence, the key
points — but not WHY in a way a student can learn from: why a correct answer
was strong, what a partial one should have added, what the right reasoning
is after a wrong one. That is writing, and a model does it here — inside the
same rule as the interview itself: **the verdict is decided by the code; the
model only explains it.** The status (`report._status`) is given to it as
fixed, and every write-up is checked before anyone sees it:

* every quote must be the student's own words, verbatim (an invented quote
  is evidence of something nobody said);
* nothing is praised in an answer judged wrong or missing, and an answer
  with no words has no "strengths";
* a wrong answer must come with the correct reasoning;
* lengths are capped, and generic advice ("practise more") is dropped;
* **short, and each thing once** (26 Dec: the notes ran to 600 words a question, and told a
  student the same miss under the gaps, the key points, the correction, the model answer and the
  next steps). The page already lists every key point as reached or not and shows the saved
  answer, so the writer does not repeat them: a gap is about something the student SAID;
* **no fact of its own** (26 Dec: some were wrong). Where there is a saved answer, the model does
  not write the right idea, it points at it: it names sentences of that answer and the code copies
  them, because a fact put in other words came out false even with the answer in front of it
  ("fewer steps per epoch" became "fewer gradient computations"). The wrong idea is the student's
  own sentence, never a description of it. Anywhere else, a sentence with a number, a formula, an
  acronym or a name in code that is nowhere in the question's own record is dropped, because
  nothing here can check it. A question nobody answered is not written up at all: its key points
  and saved answer say what it needed.

A write-up that fails its checks is not shown — the notes fall back to what
the interview recorded, which is always there. Generation runs once per
session, after it ends, off any request path (`generate`), and the report
reads what is stored (`load`).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, select

from .report import QuestionReport, Writeup, WriteupPoint, _gist, heard_words

log = logging.getLogger("uvicorn.error")

#: Part of every stored write-up's key (`brief_hash`), so moving it rewrites
#: them all. It names the prompt AND the checks a write-up passed: a stored
#: one is only as good as the rules it was checked under. notes-2: a quote
#: is shown once, and never under the gaps of an answer not given. notes-3:
#: short, each thing once, and no fact that is not in the question's record.
PROMPT_VERSION = "notes-3"

SYSTEM = """You write the short note a student reads after a mock technical interview, about ONE question.

The interviewer has already judged the answer. Its verdict is the STATUS, and you must not change, soften or contradict it. Explain it from what the student actually said. The page shows your note next to the student's answer and the KEY POINTS, each marked reached or not, so never repeat those.

Facts:
1. State only technical facts that are in the KEY POINTS, the REFERENCE ANSWER, the interviewer's notes or the student's correct words. Add none of your own: no other method, number, formula, example, tool or name, even one you are sure of. If you cannot say something from those, leave it out.
2. Call something wrong only if WHAT THE INTERVIEWER NOTED calls it wrong. A correct approach that the reference does not mention is not a mistake and not a gap.
3. Every "evidence" is an exact quote, copied character for character, 3 to 20 words, from a STUDENT line. Never quote the interviewer.

Say each thing once. A point made in one field must not come back in another in other words.
- "headline": one sentence of at most 20 words, specific to this answer, that matches the status.
- "strengths": at most 2, each at most 20 words: what was right and why it matters. Empty when the answer was wrong, vague or missing, unless a separate part of it was right.
- "gaps": at most 2, each about something the student SAID and quoting it: a term used without explaining it, a reason left out, a claim with nothing behind it. "point" is at most 20 words. A key point marked NOT reached is already on the page, so do not list it. If that is all that is missing, leave "gaps" empty.
- "next_steps": one thing to do, at most 25 words, that names the concept and says how. Never "practise more", and not a repeat of anything above. Empty if there is nothing new to say.

Never praise a wrong or missing answer. Write whole sentences in plain, direct English, to the student. Start every point with "You": "You named X but did not say why it holds." No markdown, no dashes joining sentences."""

#: Added when the question has a saved answer: its sentences are the only source of the right idea.
FROM_REFERENCE = """

The REFERENCE ANSWER is numbered by sentence. You do not write the right idea, you point at it:
- "correction_from": the numbers of the one or two sentences that put right what the interviewer noted as wrong, in order. If a sentence only makes sense after the one before it, give both. Never empty when the status is incorrect; empty when nothing was wrong.
- "fix_from", in each gap: the number of the one sentence that says what was missing there, or 0 when none does. Never a number already used in "correction_from"."""

#: Added when it has none (a resume line, an opening question).
NO_REFERENCE = """

There is no reference answer for this question, so write these too:
- "correction": only when the interviewer noted something wrong: why it is wrong and the right reasoning, at most 50 words. Otherwise empty. Never a gap as well.
- "fix", in each gap: what to say instead, at most 30 words.
- "model_answer": what a strong answer would contain, at most 70 words. You do not know the student's project or life: say what to include, never invent facts, numbers or names for them. For an unsupported claim, say what evidence would back it: the number, the baseline, how it was measured."""

_TEXT = {"type": "string"}


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def _several(item: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": item}


def asked_for(question: QuestionReport) -> tuple[str, dict[str, Any]]:
    """The instructions and the schema for one question. Beside a saved answer the model writes no
    technical text of its own: no second answer, and the right idea by sentence number."""
    strengths = _several(_object(point=_TEXT, evidence=_TEXT))
    if question.one_strong_answer:
        number = {"type": "integer"}
        return SYSTEM + FROM_REFERENCE, _object(
            headline=_TEXT,
            strengths=strengths,
            correction_from=_several(number),
            gaps=_several(_object(point=_TEXT, evidence=_TEXT, fix_from=number)),
            next_steps=_several(_TEXT),
        )
    return SYSTEM + NO_REFERENCE, _object(
        headline=_TEXT,
        strengths=strengths,
        correction=_TEXT,
        gaps=_several(_object(point=_TEXT, evidence=_TEXT, fix=_TEXT)),
        next_steps=_several(_TEXT),
        model_answer=_TEXT,
    )


#: What a write-up may hold — enough to explain, never a wall of text.
MAX_STRENGTHS, MAX_GAPS, MAX_STEPS = 2, 2, 1
#: Words kept in each part, to the end of a sentence. Above what the prompt asks for, so a sentence
#: a few words over is kept whole.
MAX_HEADLINE, MAX_POINT, MAX_FIX, MAX_RIGHT, MAX_ANSWER, MAX_STEP = 26, 26, 38, 75, 90, 32
#: Words of theirs shown under a point.
MAX_QUOTE = 25
#: The share of a line's content words already said, above which it is the same point again.
SAME = 0.6
#: Statuses whose answers have nothing to praise.
_NO_PRAISE = frozenset({"incorrect", "unanswered", "vague", "unsupported", "not_reached"})
_PRAISE = re.compile(
    r"\b(great|excellent|well done|good job|nice work|impressive|strong answer|perfect|"
    r"spot on|nailed)\b",
    re.I,
)
_GENERIC = re.compile(
    r"^\W*(practi[cs]e (more|regularly|this topic)|keep practi[cs]ing|be (more )?confident|"
    r"revise the basics|review the basics|study (more|harder)|read more)\W*$",
    re.I,
)
_KIND = {
    "m05_bank": "a question from the reviewed question bank",
    "m05_draft": "a practice question (its reference answer is not yet reviewed)",
    "m05_fallback": "a question from the bank",
    "local_fallback": "a question from the backup set",
    "m01_probe": "a question about a line on the student's own resume",
    "revisit": "a question the student chose to practise again",
    "written": "a practice question written for this round, about what the student would do or say",
    "template": "an opening question",
}


#: Sounds, not words: a quote that leaves them out is still what they said.
_SOUNDS = frozenset({"um", "umm", "uh", "uhh", "uhm", "er", "erm", "ah", "hmm"})


def _norm(text: str) -> str:
    text = text.lower().replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(w for w in re.sub(r"[^\w'\s]", " ", text).split() if w not in _SOUNDS)


def said(question: QuestionReport) -> str:
    """Everything the student said on this question, in order — as it may
    be quoted: words the recogniser was unsure of are an ellipsis, so a
    quote containing one is not the student's words (FR-11.15)."""
    return "\n".join(heard_words(e) for e in question.exchanges if e.role == "candidate")


def quoted(evidence: str, spoken: str) -> bool:
    """Whether `evidence` is the student's own words (punctuation, case, an "uh"
    and a marked cut aside) — the test an invented quote fails. Whole words:
    "sort" is not a quote of "I used quicksort", nor "ash map" of "hash map"."""
    heard = f" {_norm(spoken)} "
    at = 0
    parts = [_norm(part) for part in re.split(r"\.\.\.|…", evidence)]
    parts = [part for part in parts if part]
    for part in parts:
        found = heard.find(f" {part} ", at)
        if found < 0:
            return False
        at = found + len(part)
    return bool(parts)


def brief(question: QuestionReport) -> str:
    """What the writer is told about one question — all of it the interview's
    own record, the status first and fixed."""
    lines = [f"QUESTION: {question.question}"]
    kind = _KIND.get(question.source, "an interview question")
    if question.source == "m01_probe" and question.topic:
        kind += f' — the line: "{question.topic}"'
    lines.append(f"KIND: {kind}")
    status = f"{question.status} — {question.status_label}: {question.status_detail}"
    if question.status_qualifier:
        status += f" ({question.status_qualifier})"
    lines.append(f"STATUS (fixed, do not change it): {status}")
    if question.key_points:
        lines.append("KEY POINTS a strong answer covers (reached / NOT reached / unknown):")
        for point in question.key_points:
            mark = {True: "reached", False: "NOT reached", None: "unknown"}[point.covered]
            lines.append(f"  - [{mark}] {point.statement}")
    lines.append("THE CONVERSATION (only STUDENT lines may be quoted):")
    for exchange in question.exchanges:
        who = "STUDENT" if exchange.role == "candidate" else "INTERVIEWER"
        lines.append(f"  {who}: {exchange.text}")
    noted = [f'  - wrong: "{f.said}" — {f.why}' for f in question.went_wrong]
    noted += [f"  - right: {point}" for point in question.went_well]
    noted += [f'  - claimed without support: "{claim}"' for claim in question.unsupported]
    noted += [
        f'  - did not fit together: "{f.why}" then "{f.said}"' for f in question.contradictions
    ]
    if question.misconception:
        noted.append(f"  - the misconception: {question.misconception}")
    if noted:
        lines.append("WHAT THE INTERVIEWER NOTED:")
        lines.extend(noted)
    if question.one_strong_answer:
        lines.append("REFERENCE ANSWER, by sentence:")
        lines.extend(
            f"  {n}. {sentence}"
            for n, sentence in enumerate(_sentences(question.one_strong_answer), start=1)
        )
    return "\n".join(lines)


class _RawPoint(BaseModel):
    point: str = ""
    evidence: str = ""
    fix: str = ""
    fix_from: int = 0


class _Raw(BaseModel):
    headline: str = ""
    strengths: list[_RawPoint] = Field(default_factory=list)
    gaps: list[_RawPoint] = Field(default_factory=list)
    correction: str = ""
    correction_from: list[int] = Field(default_factory=list)
    model_answer: str = ""
    next_steps: list[str] = Field(default_factory=list)


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'“‘(])")


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE.split(" ".join(str(text).split())) if s]


def _cap(text: str, limit: int) -> str:
    """`text` to at most `limit` words, cut at the end of a sentence: half a sentence can say the
    opposite of the whole one. Only a first sentence too long by itself is cut inside."""
    kept: list[str] = []
    words = 0
    for sentence in _sentences(text):
        words += len(sentence.split())
        if words > limit:
            break
        kept.append(sentence)
    if kept or not str(text).strip():
        return " ".join(kept)
    return " ".join(str(text).split()[:limit]).rstrip(",;:") + "…"


#: What a fact is recognised by: a number, a formula, a name in code, an acronym. Not a proof that
#: the rest is right — but a wrong complexity, threshold, parameter or method name is one of these.
_CHECKABLE = re.compile(
    r"O\([^)]{1,30}\)"  # O(n log n)
    r"|\b\w*\d[\w.%]*"  # 0.5, 95%, l2, h264
    r"|\b[A-Za-z]+_\w+"  # max_depth
    r"|\b[a-z]+[A-Z]\w*|\b[A-Z][a-z]+[A-Z]\w*"  # randomForest, GridSearchCV
    r"|\b[A-Z]{2,}s?\b"  # SMOTE, LSTMs
)
#: Capitals and forms that are English, not facts.
_ORDINARY = frozenset({"OK", "AI", "I", "NOT", "AND", "OR", "ID", "IT", "US"})


#: A complexity said in words is the same fact as its formula.
_IN_WORDS = {
    "constant": "o(1)",
    "logarithmic": "o(logn)",
    "linear": "o(n)",
    "linearithmic": "o(nlogn)",
    "quadratic": "o(n^2) o(n²) o(n2)",
    "cubic": "o(n^3) o(n³) o(n3)",
}


def _bare(token: str) -> str:
    return re.sub(r"[\s.]+$|\s+", "", token).lower()


def unknown_facts(sentence: str, record: str) -> list[str]:
    """The checkable things in `sentence` that are nowhere in the question's own record."""
    known = _bare(record)
    known += " ".join(as_o for word, as_o in _IN_WORDS.items() if word in known)
    out = []
    for match in _CHECKABLE.finditer(sentence):
        token = match.group(0)
        plain = _bare(token)
        singular = plain[:-1] if plain.endswith("s") else plain
        if token.rstrip("s") in _ORDINARY or not plain:
            continue
        if plain.startswith("o("):
            if plain not in known:
                out.append(token)
        elif not re.search(rf"(?<![a-z0-9]){re.escape(singular)}(?![a-z0-9])", record.lower()):
            out.append(token)
    return out


_SMALL = frozenset(
    "you your yours the and but for with that this these those did not didn does was were are "
    "how why what when which from into than then have has had can could would should say said "
    "correctly failed missing omitted specify specific clear concrete".split()
)


def _content(text: str) -> frozenset[str]:
    """Content words, cut to a stem, for telling one point said twice."""
    return frozenset(w[:5] for w in _gist(text) if w not in _SMALL)


def _to_them(point: str) -> str:
    """A clipped point ("Did not say why") as a sentence to the student."""
    if re.match(r"(did|didn't|failed|gave|left|said|correctly|\w+ed)\b", point, re.I):
        point = f"You {point[0].lower()}{point[1:]}"
    return point if not point or point[-1] in ".!?…" else f"{point}."


def _said_already(text: str, before: list[str]) -> bool:
    words = _content(text)
    return bool(words) and any(
        len(words & other) >= SAME * min(len(words), len(other))
        for other in map(_content, before)
        if len(other) >= 3
    )


def _quote(evidence: str) -> str:
    """The student's words, a long quote cut where they are read, not reworded."""
    words = evidence.split()
    return " ".join(words[:MAX_QUOTE]) + ("…" if len(words) > MAX_QUOTE else "")


def check(raw: Any, question: QuestionReport) -> tuple[Writeup | None, list[str]]:
    """The write-up, if it can be shown, and what was wrong with it. Fixable
    problems are fixed (an unquotable quote is dropped); a write-up that
    contradicts the status is refused."""
    problems: list[str] = []
    try:
        parsed = _Raw.model_validate(raw)
    except ValidationError as exc:
        return None, [f"schema: {exc.errors()[0]['msg']}"]
    status = question.status or ""
    spoken = said(question)
    record = brief(question)

    def checked(text: str, limit: int) -> str:
        """`text` without the sentences that state something the record does not hold."""
        kept = []
        for sentence in _sentences(text):
            if strange := unknown_facts(sentence, record):
                problems.append(f"not in the record: {', '.join(strange)[:80]}")
            else:
                kept.append(sentence)
        return _cap(" ".join(kept), limit)

    if not parsed.headline.strip():
        return None, ["no headline"]
    if status in _NO_PRAISE and _PRAISE.search(parsed.headline):
        return None, [f"praise in the headline of a {status} answer"]
    # The status in the notes' own words, when the headline claimed something nobody can check.
    headline = _to_them(checked(parsed.headline, MAX_HEADLINE)) or question.status_detail or ""

    saved = dict(enumerate(_sentences(question.one_strong_answer or ""), start=1))

    # The wrong idea first: what it says, nothing after it says again. Only where the interviewer
    # recorded one — "too vague" is not wrong — and in their own words: described, it was once the
    # RIGHT idea under "what went wrong".
    misconception = correction = ""
    used: set[int] = set()
    if status == "incorrect" or (question.misconception and status != "correct"):
        if saved:
            used = {n for n in parsed.correction_from if n in saved}
            correction = _cap(" ".join(saved[n] for n in sorted(used)), MAX_RIGHT)
        else:
            correction = checked(parsed.correction, MAX_RIGHT)
        if correction and question.went_wrong:
            misconception = f"You said “{_quote(question.went_wrong[-1].said)}”."
    if status == "incorrect" and not correction and not saved:
        return None, ["a wrong answer without the correct reasoning"]
    told = [text for text in (misconception, correction) if text]

    strengths: list[WriteupPoint] = []
    for item in parsed.strengths:
        if not item.point.strip():
            continue
        if item.evidence and not quoted(item.evidence, spoken):
            problems.append(f"strength quote not in the answer: {item.evidence[:60]!r}")
            continue
        point = _to_them(checked(item.point, MAX_POINT))
        if point and not _said_already(point, [s.point for s in strengths]):
            strengths.append(WriteupPoint(point=point, evidence=_quote(item.evidence)))
    if not spoken.strip() or status in ("unanswered", "not_reached"):
        if strengths:
            problems.append("strengths for an answer that was not given")
        strengths = []

    # Marked on the page already, from the interview's own judgement.
    listed = [point.statement for point in question.key_points if point.covered is not None]
    gaps: list[WriteupPoint] = []
    quoted_already = {_norm(s.evidence) for s in strengths[:MAX_STRENGTHS]}
    for item in parsed.gaps:
        point = _to_them(checked(item.point, MAX_POINT))
        if saved:
            fix = "" if item.fix_from in used else saved.get(item.fix_from, "")
        else:
            fix = checked(item.fix, MAX_FIX)
        if not point:
            continue
        evidence = item.evidence
        if evidence and not quoted(evidence, spoken):
            problems.append(f"gap quote not in the answer: {evidence[:60]!r}")
            evidence = ""
        if status in ("unanswered", "not_reached"):
            # Measured: minimax quoted "I don't know this one" under every
            # gap of a blank answer — true, and noise three times over.
            evidence = ""
        if evidence and _norm(evidence) in quoted_already:
            # And a one-sentence vague answer quoted whole under all three of
            # its gaps (live, session C): the student reads it once.
            evidence = ""
        quoted_wrong = bool(evidence and misconception) and (
            _norm(evidence) in _norm(misconception) or _said_already(evidence, [misconception])
        )
        if quoted_wrong or _said_already(point, [*told, *listed]):
            problems.append(f"said already: {point[:60]!r}")
            continue
        if saved and not evidence and not item.fix_from:
            # Nothing they said and nothing to say instead: the key points' ✕, in other words.
            problems.append(f"nothing behind it: {point[:60]!r}")
            continue
        if evidence:
            quoted_already.add(_norm(evidence))
        if saved:
            used.add(item.fix_from)
        elif fix and _said_already(fix, [*told, point]):
            fix = ""
        gaps.append(WriteupPoint(point=point, evidence=_quote(evidence), fix=fix))
        told += [text for text in (point, fix) if text]
        if len(gaps) == MAX_GAPS:
            break

    steps = []
    for step in parsed.next_steps:
        kept = checked(step, MAX_STEP)
        if len(kept) >= 25 and not _GENERIC.match(kept) and not _said_already(kept, told):
            steps.append(kept)
    return (
        Writeup(
            headline=headline,
            strengths=strengths[:MAX_STRENGTHS],
            gaps=gaps,
            misconception=misconception,
            correction=correction,
            model_answer=""
            if question.one_strong_answer
            else checked(parsed.model_answer, MAX_ANSWER),
            next_steps=steps[:MAX_STEPS],
        ),
        problems,
    )


# ── written once, after the session, off every request path ───────────────

#: A write-up claimed this long ago and still pending was lost (a restart).
STALE = timedelta(minutes=5)
#: Tries per question before the notes stay as the interview recorded them.
MAX_ATTEMPTS = 2

#: Sessions whose writing waits for the model to take calls on the key again, and
#: until when (`time.monotonic`). A student's key gives a model 8,000 tokens a
#: minute and one explanation takes 2,500, so four in a row are over it: until
#: 26 Dec 2026 the last three were tried twice in three seconds and given up on.
_waiting: dict[uuid.UUID, float] = {}
#: Longer than this is a day's allowance, not a minute's: the page says so.
LONG_WAIT_S = 300.0
_running: set[uuid.UUID] = set()
_running_lock = threading.Lock()


def wanted(question: QuestionReport) -> bool:
    """A question there is something to explain about: it was judged. Not a
    `not_judged` one — the writer explains a verdict and never makes one, and
    there the interview made none for it to explain. Nor one left unanswered
    that has a saved answer: with nothing said there is nothing to explain,
    and the key points and that answer are what the question needed."""
    if not question.question_key or question.status in (None, "not_reached", "not_judged"):
        return False
    return not (question.status == "unanswered" and question.one_strong_answer)


def brief_hash(question: QuestionReport) -> str:
    import hashlib  # noqa: PLC0415

    return hashlib.sha256(f"{PROMPT_VERSION}\n{brief(question)}".encode()).hexdigest()[:32]


def load(db: Session, session_id: uuid.UUID) -> dict[str, Any]:
    from .models import QuestionWriteup  # noqa: PLC0415

    rows = db.exec(select(QuestionWriteup).where(QuestionWriteup.session_id == session_id)).all()
    return {row.question_key: row for row in rows}


def _fresh(row: Any, now: datetime) -> bool:
    at = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=UTC)
    return now - at < STALE


def _wait(session_id: uuid.UUID) -> float:
    """Seconds this session's writing still waits for the model."""
    return max(0.0, _waiting.get(session_id, 0.0) - time.monotonic())


def attach(questions: list[QuestionReport], rows: dict[str, Any], now: datetime) -> str:
    """Put each ready write-up on its question — only one written from the
    question as it stands — and say where the writing is: `none` (nothing to
    explain), `pending`, `ready`, `partial` (some could not be written), or
    `waiting` (the key has had enough for today: written when it takes calls)."""
    states = []
    for question in questions:
        if not wanted(question):
            continue
        row = rows.get(question.question_key or "")
        current = row is not None and row.brief_hash == brief_hash(question)
        if current and row.status == "ready":
            question.writeup = Writeup.model_validate({**row.payload, "model": row.model})
            states.append("ready")
        elif current and row.status == "failed" and row.attempts >= MAX_ATTEMPTS:
            states.append("failed")
        elif current and row.status == "pending" and not _fresh(row, now):
            states.append("failed" if row.attempts >= MAX_ATTEMPTS else "missing")
        else:
            states.append("pending" if current and row.status == "pending" else "missing")
    if not states:
        return "none"
    if any(s in ("pending", "missing") for s in states):
        wait = min((_wait(r.session_id) for r in rows.values()), default=0.0)
        return "waiting" if wait > LONG_WAIT_S else "pending"
    return "ready" if all(s == "ready" for s in states) else "partial"


def write_one(
    llm: Any, question: QuestionReport, jobs: tuple[str, ...] | None = None
) -> tuple[Writeup | None, str, list[str], list]:
    """The write-up from the writing tier, else the generation tier, else
    none. (write-up, model, problems, calls)."""
    from .llm import JOB_NOTES, JOB_NOTES_FALLBACK  # noqa: PLC0415

    calls, problems = [], []
    for job in jobs or (JOB_NOTES, JOB_NOTES_FALLBACK):
        system, schema = asked_for(question)
        result = llm.structured(job=job, system=system, user=brief(question), schema=schema)
        result.prompt_version = PROMPT_VERSION
        calls.append(result)
        if not result.ok:
            problems.append(f"{result.model}: {result.reason}")
            continue
        writeup, found = check(result.data, question)
        problems.extend(f"{result.model}: {p}" for p in found)
        if writeup is not None:
            writeup.model = result.model
            return writeup, result.model, problems, calls
    return None, "", problems, calls


def generate(session_id: uuid.UUID, *, llm: Any = None, factory: Any = None) -> None:
    """Write what is missing for one ended session. Safe to call twice: a
    session already being written is left to the call writing it, and a
    question already written is not written again."""
    with _running_lock:
        if session_id in _running or _wait(session_id):
            return
        _waiting.pop(session_id, None)
        _running.add(session_id)
    try:
        _generate(session_id, llm=llm, factory=factory)
    except Exception:  # noqa: BLE001 — a background task; the notes stand without it
        log.exception("M06: notes write-up failed for %s", session_id)
    finally:
        with _running_lock:
            _running.discard(session_id)


def _generate(session_id: uuid.UUID, *, llm: Any, factory: Any) -> None:
    from ai_core import student_keys  # noqa: PLC0415
    from ai_core.db import engine  # noqa: PLC0415

    from . import store  # noqa: PLC0415

    with (factory or (lambda: Session(engine)))() as db:
        candidate_id = store.load_state(db, session_id).candidate_id
    # The student's work on the student's key, whoever opened the report.
    with student_keys.acting_for(candidate_id):
        _write(session_id, llm=llm, factory=factory)


def _write(session_id: uuid.UUID, *, llm: Any, factory: Any) -> None:
    from ai_core.db import engine  # noqa: PLC0415

    from . import report as report_module  # noqa: PLC0415
    from . import store  # noqa: PLC0415
    from .llm import JOB_NOTES, JOB_NOTES_FALLBACK, get_llm, limited_for  # noqa: PLC0415
    from .models import LLMCall, QuestionWriteup  # noqa: PLC0415

    llm = llm or get_llm()
    if not llm.available:
        return
    # Once the writing tier fails to answer at all (a timeout, a 429, a key it
    # refuses), the rest of this run goes straight to the fallback. NIM can
    # hang until the 90 s timeout on some networks: eight questions would be
    # twelve minutes of "Writing…" before a fallback that takes two seconds.
    # A write-up that came back and failed its checks does not count.
    jobs: tuple[str, ...] = (JOB_NOTES, JOB_NOTES_FALLBACK)
    open_session = factory or (lambda: Session(engine))
    with open_session() as db:
        state = store.load_state(db, session_id)
        if not state.is_final:
            return
        now = datetime.now(UTC)
        built = report_module.build(state, store.events_for(db, session_id), now)
        rows = load(db, session_id)
        for question in built.questions:
            if not wanted(question):
                continue
            digest = brief_hash(question)
            row = rows.get(question.question_key or "")
            if row is not None and row.brief_hash == digest:
                if row.status == "ready" or row.attempts >= MAX_ATTEMPTS:
                    continue
                if row.status == "pending" and _fresh(row, now):
                    continue
            if row is None:
                row = QuestionWriteup(session_id=session_id, question_key=question.question_key)
            if row.brief_hash != digest:
                row.attempts = 0
            row.status, row.brief_hash, row.prompt_version = "pending", digest, PROMPT_VERSION
            row.attempts += 1
            row.updated_at = now
            db.add(row)
            db.commit()
            started = time.perf_counter()
            writeup, model, problems, calls = write_one(llm, question, jobs)
            if calls and calls[0].job == JOB_NOTES and not calls[0].ok:
                jobs = (JOB_NOTES_FALLBACK,)
            for call in calls:
                db.add(
                    LLMCall(
                        session_id=session_id,
                        job=call.job,
                        tier=call.tier,
                        model_id=call.model,
                        prompt_version=PROMPT_VERSION,
                        ok=call.ok,
                        error=None if call.ok else (call.reason or "")[:500],
                        tokens_in=call.tokens_in,
                        tokens_out=call.tokens_out,
                        latency_ms=call.latency_ms,
                    )
                )
            row.latency_ms = int((time.perf_counter() - started) * 1000)
            row.problems = problems[:20]
            row.updated_at = datetime.now(UTC)
            if writeup is not None:
                row.status, row.model, row.reason = "ready", model, None
                row.payload = json.loads(writeup.model_dump_json(exclude={"model"}))
            else:
                row.status, row.reason = "failed", "; ".join(problems)[:500] or "no model answered"
            limited = limited_for(calls[-1].reason) if writeup is None and calls else None
            if limited is not None:
                # Refused for asking too much, not tried and failed: it does not
                # count, and the rest would be refused too. The page asks again.
                row.attempts -= 1
                _waiting[session_id] = time.monotonic() + limited + 0.5
            db.add(row)
            db.commit()
            if limited is not None:
                return
