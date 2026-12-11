"""The system design round, run on M08's canvas. Pure: no I/O, no clock.

One problem from M08's bank, asked by a panelist, drawn by the student on the
canvas beside the room, and followed up with the problem's own questions.

**Not the probe ladder.** The ladder leaves a question after one weak answer
and finds a simpler one, which is right for a three-minute verbal question and
wrong here: a design is built over several minutes and the first thing said
about it is rarely complete. So every answer moves to the problem's next
prepared follow-up until they, or the part's time, run out. What the design
was worth is M08's rubric to say, after the part ends, not the interviewer's
to guess turn by turn.
"""

from __future__ import annotations

import random
import re
from typing import Any

from .contracts import Move, ProbeLadderState, StrategistVerdict
from .items import Item, Part
from .ladder import Context, Outcome

#: The segment's and the item's source.
SOURCE = "m08_canvas"
#: What the setup page offers, beside M05's tracks.
TRACK = "design_canvas"

#: A design cannot be drawn in less, and a mock has other things to do.
MIN_MINUTES = 10.0
MAX_MINUTES = 25.0

#: M08 levels its problems 1 (a URL shortener) to 4.
LEVEL_BY_MODE = {"practice": 1, "mock": 2, "real_drive": 3, "final_boss": 4}

#: Follow-ups asked at most: about one per this many minutes of the part.
MINUTES_PER_FOLLOW_UP = 4.0
MIN_FOLLOW_UPS, MAX_FOLLOW_UPS = 2, 5

#: How much of the drawing, as text, a model is shown each turn.
DIAGRAM_CHARS = 3000
#: M08 grades at most this much written text.
TRANSCRIPT_CHARS = 18000

OPENING = (
    "Draw it on the canvas, then send it and walk me through it. "
    "Ask me anything about the requirements first, if you like."
)
YOUR_CALL = "That one is your call: say what you are assuming and design for it."

_STOP = frozenset(
    "a about an and any are as assume at be can could do does for from how i if in is it its "
    "many me much my need of on or our per should so than that the there they this to us use "
    "we what when which who will with would you your".split()
)


def concept_key(concept: str) -> str:
    """M08 writes `load-balancing`; the platform's ontology `load_balancing`."""
    return str(concept).strip().lower().replace("-", "_")


def choose_problem(
    problems: list[dict[str, Any]],
    *,
    mode: str,
    concepts: list[str],
    done: set[str],
    seed: str,
) -> dict[str, Any] | None:
    """The problem for this session: one not met before, at the mode's level,
    sharing the most concepts with what the posting asks about."""
    if not problems:
        return None
    fresh = [p for p in problems if str(p["id"]) not in done] or problems
    level = LEVEL_BY_MODE.get(mode, 2)
    wanted = {concept_key(c) for c in concepts}

    def rank(problem: dict[str, Any]) -> tuple[int, int]:
        shared = wanted & {concept_key(c) for c in problem.get("concepts") or []}
        return (abs(int(problem.get("difficulty") or level) - level), -len(shared))

    best = min(rank(p) for p in fresh)
    candidates = sorted((p for p in fresh if rank(p) == best), key=lambda p: str(p["id"]))
    return random.Random(seed).choice(candidates)


def _spoken_prompt(prompt: str) -> str:
    """The prompt without the bank's notes to whoever runs it."""
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(str(prompt).split()))
    return " ".join(s for s in sentences if not s.startswith("Students should"))


def build_item(problem: dict[str, Any], *, minutes: float) -> Item:
    """M08's problem, as the interviewer's item. Its follow-ups are the
    question's later parts; what a good answer contains goes where the guard
    already looks, so a line that gives it away is refused."""
    title = str(problem.get("title") or "A system design problem").rstrip(" .")
    stem = (
        f"{title}. {_spoken_prompt((problem.get('statement') or {}).get('prompt', ''))} {OPENING}"
    )
    follow_ups = sorted(
        enumerate(problem.get("followUps") or []), key=lambda f: (f[1].get("tier", 1), f[0])
    )
    count = max(MIN_FOLLOW_UPS, min(MAX_FOLLOW_UPS, round(minutes / MINUTES_PER_FOLLOW_UP)))
    asked = [f for _, f in follow_ups[:count]]
    points = [str(p) for f in asked for p in f.get("expectedPoints") or []]
    for criterion in problem.get("rubric") or []:
        points += [str(p) for p in (criterion.get("check") or {}).get("expectedPoints") or []]
    return Item(
        stem=stem,
        source=SOURCE,
        concept_id=f"design:{problem['id']}",
        parts=tuple(Part(index=i, text=str(f["question"])) for i, f in enumerate(asked, 1)),
        expects={0: tuple(dict.fromkeys(points))},
        hint_ladder=tuple(str(h) for h in problem.get("hints") or ())[:3],
        time_budget_s=int(minutes * 60),
        label=title,
        reference_answer=str((problem.get("referenceSolution") or {}).get("summary") or ""),
        clarifications=tuple(
            (str(c["question"]), str(c["answer"]))
            for c in (problem.get("statement") or {}).get("clarifyingQuestions") or []
        ),
    )


def _words(text: str) -> set[str]:
    return {
        w.rstrip("s") for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP and w
    }


def clarification(item: Item, asked: str) -> str:
    """The problem's prepared answer to what the student asked, or the honest
    one: nothing is invented about the requirements."""
    said = _words(asked)
    best, score = None, 0.0
    for question, answer in item.clarifications:
        words = _words(question)
        shared = len(said & words)
        found = shared / len(words) if words else 0.0
        if shared and found > score:
            best, score = answer, found
    return best if best is not None and score >= 0.3 else YOUR_CALL


def decide(
    ladder: ProbeLadderState,
    verdict: StrategistVerdict,
    *,
    ctx: Context,
    hints_available: bool,
    hints_left: int,
    conduct_warnings: int,
    out_of_time: bool,
) -> Outcome:
    """What follows an answer in the design round."""
    moves = ladder.moves
    if verdict.abusive:
        if conduct_warnings == 0:
            return Outcome(Move(kind="redirect_conduct"), success=None, conduct=True,
                           reason="conduct: one neutral redirect")
        return Outcome(Move(kind="end_session"), success=None, conduct=True,
                       reason="conduct, a second time")
    nxt = ctx.parts_left[0] if ctx.parts_left and not out_of_time else None
    done = Outcome(
        Move(kind="move_on"),
        success=None,
        left="unjudged",
        reason="the design round's time or follow-ups are spent",
    )
    if not out_of_time:
        if verdict.asks_interviewer:
            return Outcome(Move(kind="answer_briefly"), success=None,
                           reason="asked about the requirements")
        if verdict.asks_for_answer and hints_available and hints_left > 0:
            return Outcome(Move(kind="hint"), success=None, reason="asked for help: a hint")
        if verdict.asks_to_rephrase and moves.count("rephrase") < 2:
            return Outcome(Move(kind="rephrase"), success=None,
                           reason="did not follow the question")
        if verdict.asks_for_time and "give_time" not in moves:
            return Outcome(Move(kind="give_time"), success=None, reason="asked for a moment")
        if ctx.cut_off and "resume_cut" not in moves:
            return Outcome(Move(kind="resume_cut"), success=None, reason="the answer was cut off")
    if nxt is None:
        return done
    return Outcome(
        Move(kind="next_part", text=nxt.text, part=nxt.index, tone="neutral"),
        success=None,
        reason="the next design follow-up",
    )


def with_diagram(answer: str, diagram: str) -> str:
    """What the student said, with what is on their canvas, for the model that
    phrases the next line."""
    if not diagram:
        return answer
    return f"{answer}\n\nTHEIR DIAGRAM ON THE CANVAS NOW:\n{diagram[:DIAGRAM_CHARS]}"


def results(score: dict[str, Any]) -> dict[str, Any]:
    """M08's evaluation as the notes show it: each criterion covered, partly
    covered or missed, and no total (the notes show no scores)."""
    evaluation = score.get("design") or {}
    criteria = []
    for item in evaluation.get("items") or []:
        weight = float(item.get("weight") or 0)
        share = float(item.get("earned") or 0) / weight if weight else 0.0
        criteria.append(
            {
                "category": str(item.get("category") or ""),
                "description": str(item.get("description") or ""),
                "status": "covered" if share >= 0.75 else "partial" if share > 0 else "missed",
                "missing": [str(m) for m in item.get("missing") or []][:4],
            }
        )
    return {
        "criteria": criteria,
        "approximate": (evaluation.get("llm") or {}).get("mode") != "llm",
    }


__all__ = [
    "DIAGRAM_CHARS",
    "LEVEL_BY_MODE",
    "MAX_MINUTES",
    "MIN_MINUTES",
    "SOURCE",
    "TRACK",
    "TRANSCRIPT_CHARS",
    "build_item",
    "choose_problem",
    "clarification",
    "concept_key",
    "decide",
    "results",
    "with_diagram",
]
