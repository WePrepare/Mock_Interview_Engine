"""Per-topic difficulty — answer-driven, temporary, inspectable (2026-10-22).

The user's spec: when a student struggles, stop escalating that topic; when
they do well, go further *in that topic* — and "a candidate demonstrating
expertise in distributed systems should not automatically receive harder
questions about databases". Before this, the only memory of how a topic was
going was the ladder of the open question, and it went one rung deeper on any
answer that was not an outright failure.

So each topic carries a `TopicState` (contracts.py), folded from the answers
given in it, and nothing else:

    level   -2 … +2   where the next follow-up in this topic is pitched
    recent  the last few answers' QUALITY, 0–1

**How it moves** (`update`), on each judged answer in the topic:

    mean of the last two ≥ 0.85   one level up    (two strong answers running)
    mean of the last two ≤ 0.30   one level down  (two weak answers running)
    otherwise                     one step back toward 0 when the newest
                                  answer disagrees with the level

One answer is never a trend, so the first answer in a topic moves nothing.
And it is temporary by construction: it lives in this interview's state,
is keyed by concept, and is recomputed from that concept's own recent
answers — so a level earned on hashing never reaches DBMS, and a level left
behind by a bad patch walks back as soon as the answers improve.

**What it changes** — three things, each a plain function a test can hold:

* how deep a question may go (`allowed_depth`): one rung further when the
  topic is going well, one rung shorter when it is not;
* what kind of follow-up comes next (`angle_for`): edge cases, failure and
  scale when it is going well; the mechanism, plainly, when it is not;
* where M05 pitches the NEXT question in the topic (`selection_offset`),
  sent per concept as `difficulty_offset`.

Not an ability estimate. That is M05's θ, which M06 never holds (FR-6.25);
this is the interviewer's sense of how the conversation in one topic is
going, and the trace shows it on every decision.
"""

from __future__ import annotations

import re
from statistics import mean

from .contracts import DEPTH_CAP, TopicState

#: How many of a topic's answers the level is computed over.
WINDOW = 4
UP_AT = 0.85
DOWN_AT = 0.30
#: The newest answer "disagrees" with a raised level below this, and with a
#: lowered one at or above it.
AGREES_AT = 0.6
LEVEL_MIN, LEVEL_MAX = -2, 2
#: Logits per level, for M05's selection — half a logit is one difficulty
#: band's spacing in M05's band table (`models_irt.BAND_LOGITS`).
LOGITS_PER_LEVEL = 0.5

#: The kinds of harder follow-up, in the order a good interviewer reaches for
#: them on a topic that is going well…
HARDER = ("edge_case", "failure", "trade_off", "scale", "alternative")
#: …on a topic held at its level…
AS_ASKED = ("mechanism", "edge_case", "trade_off", "failure", "alternative")
#: …and on one that is not going well: the idea itself, plainly.
EASIER = ("mechanism", "example")
#: On the student's own resume: what they built, why, and what it cost.
RESUME = (
    "implementation",
    "decision",
    "trade_off",
    "failure",
    "measurement",
    "scale",
    "alternative",
)

#: In an HR or behavioural round: what they did, never the theory of it. "Why does a call two
#: days later raise conversion?" and "what psychological principle…?" were asked of a student who
#: had just told a good story, and the story was then marked vague (26 Dec live run).
PEOPLE = ("their_part", "their_reason", "result", "again")

_WORD = re.compile(r"[a-z0-9]+")
#: Two misconception labels name the same misunderstanding at this overlap.
SAME_MISCONCEPTION_AT = 0.5

#: The least time between the student's last word and the next question on
#: screen (2026-12-27). The user's rule: 3 seconds at the easiest, shrinking
#: to 1.5 as questions reach the hardest. A question that lands the moment an
#: answer ends reads as a form; a quicker one is part of what makes a hard
#: round hard.
GAP_EASIEST_MS = 3000
GAP_HARDEST_MS = 1500
#: M05's bands, easiest first, in even steps. `stretch` shares the shortest
#: gap with `hard`: an interview asks at most one, and the bank may hold none.
GAP_BANDS = ("intro", "easy", "core", "hard")


#: A grade's share of the scale's best (M04 `grade_points`) -> where its topics
#: start (2026-12-22). The founders' rule: an A+ in operating systems means hard
#: operating-systems questions from the first interview; middle grades start
#: as asked. A low grade starts one step easier and never at the bottom: a
#: mark from a year ago says little about today, so no grade starts at -2.
#: On the UGC ten-point scale: O and A+ start at +2, A at +1, B+ and B at 0,
#: C, P and F at -1.
SEED_LEVELS: tuple[tuple[float, int], ...] = ((0.9, 2), (0.8, 1), (0.6, 0))
SEED_FLOOR = -1


def seed_level(grade_points: float) -> int:
    """Where a topic starts from the student's grade in a course that taught it."""
    for at, level in SEED_LEVELS:
        if grade_points >= at:
            return level
    return SEED_FLOOR


def seeded(concept_id: str, grade_points: float, grade: str, course: str) -> TopicState | None:
    """A topic's starting state from a grade, or None when it starts as asked
    anyway (nothing to record)."""
    level = seed_level(grade_points)
    if level == 0:
        return None
    return TopicState(concept_id=concept_id, level=level, seeded_from=f"your {grade} in {course}")


#: Where a coding topic starts for a student with no coding profile yet, who
#: said "just getting started" at the welcome (2026-12-22): a step easier, and
#: one good answer lifts it (`_first_answer`), as for any seeded level.
STARTING_OUT_LEVEL = -1
STARTING_OUT_FROM = 'your "just getting started"'


def starting_out(concept_id: str) -> TopicState:
    """A coding topic's starting state for a student just getting started."""
    return TopicState(
        concept_id=concept_id, level=STARTING_OUT_LEVEL, seeded_from=STARTING_OUT_FROM
    )


def update(
    topic: TopicState | None,
    concept_id: str,
    *,
    quality: float | None,
    misconception: str | None = None,
    decision: str = "",
) -> TopicState:
    """The topic after one more answer. Pure: same inputs, same state."""
    state = topic.model_copy(deep=True) if topic is not None else TopicState(concept_id=concept_id)
    if decision:
        state.last_decision = decision
    if misconception:
        label = misconception.strip()
        if any(same_misconception(label, seen) for seen in state.misconceptions):
            if not any(same_misconception(label, seen) for seen in state.repeated):
                state.repeated.append(label)
        else:
            state.misconceptions.append(label)
    if quality is None:
        return state
    state.answers += 1
    state.recent = [*state.recent, round(float(quality), 2)][-WINDOW:]
    if state.seeded_from and state.answers == 1:
        # High at the start and uncertain: a level a grade set, not one the
        # answers earned, so one answer that disagrees is enough to move it.
        state.level = _first_answer(state.level, state.recent[-1])
    else:
        state.level = _relevel(state.level, state.recent)
    return state


def _first_answer(level: int, quality: float) -> int:
    if level > 0 and quality < AGREES_AT:
        return level - 1
    if level < 0 and quality >= AGREES_AT:
        return level + 1
    return level


def _relevel(level: int, recent: list[float]) -> int:
    if len(recent) < 2:
        return level
    last_two = mean(recent[-2:])
    if last_two >= UP_AT:
        return min(level + 1, LEVEL_MAX)
    if last_two <= DOWN_AT:
        return max(level - 1, LEVEL_MIN)
    newest = recent[-1]
    if level > 0 and newest < AGREES_AT:
        return level - 1
    if level < 0 and newest >= AGREES_AT:
        return level + 1
    return level


def allowed_depth(persona_max: int, level: int) -> int:
    """How deep a question in this topic may go, by the persona's own depth."""
    bonus = 1 if level >= 1 else (-1 if level <= -1 else 0)
    return max(1, min(DEPTH_CAP, persona_max + bonus))


#: What an answer says when it has already covered an angle. "What does that cost you, compared with
#: the alternative?" straight after an answer about the cost and the alternatives read as a script
#: that had not listened (20 Dec live run, row 13). Whole words and phrases only; a miss costs
#: nothing but the old behaviour.
_COMPARES = r"compared (?:to|with)|instead of|rather than|versus|vs"
_COVERED: dict[str, re.Pattern[str]] = {
    "trade_off": re.compile(
        rf"\b(trade[- ]?offs?|costs?|downsides?|drawbacks?|{_COMPARES})\b", re.IGNORECASE
    ),
    "alternative": re.compile(
        rf"\b(alternatives?|another way|other options?|{_COMPARES})\b", re.IGNORECASE
    ),
    "edge_case": re.compile(
        r"\b(edge cases?|corner cases?|empty|null|none|extreme|boundar(?:y|ies)|overflow)\b",
        re.IGNORECASE,
    ),
    "failure": re.compile(
        r"\b(fail(?:s|ed|ure|ures)?|break(?:s|ing)?|crash(?:es|ed)?|error cases?)\b", re.IGNORECASE
    ),
    "scale": re.compile(
        r"\b(scal(?:e|es|ing|ability)|millions?|billions?|larger inputs?|big inputs?)\b",
        re.IGNORECASE,
    ),
    "example": re.compile(
        r"\b(for example|for instance|e\.g\.|an example|say we have)\b", re.IGNORECASE
    ),
    "measurement": re.compile(
        r"\b(measured|benchmark(?:ed|s)?|profil(?:ed|ing)|latency|throughput)\b", re.IGNORECASE
    ),
}


def covered_by(angle: str, answer: str) -> bool:
    """Has this answer already said what that follow-up would ask?"""
    pattern = _COVERED.get(angle)
    return bool(pattern and answer and pattern.search(answer))


def angle_for(
    level: int, used: list[str], *, resume: bool = False, people: bool = False, answer: str = ""
) -> str:
    """The next kind of follow-up in this question: never one it already used, and not one the
    answer just covered."""
    order = HARDER if level >= 1 else EASIER if level <= -1 else AS_ASKED
    if resume or people:
        order = RESUME if resume else PEOPLE
    fresh = [a for a in order if a not in used]
    new = [a for a in fresh if not covered_by(a, answer)]
    return (new or fresh or list(order))[0]


def selection_offset(level: int) -> float:
    """Where M05 should pitch the next question in this topic, in logits."""
    return round(level * LOGITS_PER_LEVEL, 2)


def same_misconception(a: str, b: str) -> bool:
    words_a = set(_WORD.findall(a.lower()))
    words_b = set(_WORD.findall(b.lower()))
    if not words_a or not words_b:
        return False
    return len(words_a & words_b) / len(words_a | words_b) >= SAME_MISCONCEPTION_AT


def explain(topic: TopicState) -> str:
    """The level in plain words, for the notes, read after the interview.
    It said "going well: a harder follow-up next" — the interviewer's note to
    itself, which a student read as "thinking aloud: going well: a harder
    follow-up next" (walkthrough, 2026-10-29)."""
    said = _explain_level(topic)
    return f"{said}; it started there from {topic.seeded_from}" if topic.seeded_from else said


def _explain_level(topic: TopicState) -> str:
    if topic.level >= 2:
        return "strong — the follow-ups went to the hard end"
    if topic.level == 1:
        return "going well — the follow-ups got harder"
    if topic.level == -1:
        return "shaky — the follow-ups went back to the core idea"
    if topic.level <= -2:
        return "a gap to work on — the interviewer stopped going deeper"
    return "as asked"


def gap_ms(band: str, *, level: int = 0, shift: float = 0.0) -> int:
    """The least gap before a question this hard, in milliseconds.

    By its own band where M05 graded it. A question nobody graded (a resume
    probe, a written one) is taken as hard as the interview is pitched: the
    middle band, moved by the topic's level and the mode's shift exactly as
    M05's selection is (`selection_offset`, `difficulty_shift`)."""
    hardest = len(GAP_BANDS) - 1
    if band in GAP_BANDS:
        step = float(GAP_BANDS.index(band))
    elif band == "stretch":
        step = float(hardest)
    else:
        step = GAP_BANDS.index("core") + (selection_offset(level) + shift) / LOGITS_PER_LEVEL
    share = min(max(step / hardest, 0.0), 1.0)
    return round(GAP_EASIEST_MS - share * (GAP_EASIEST_MS - GAP_HARDEST_MS))


__all__ = [
    "GAP_EASIEST_MS",
    "GAP_HARDEST_MS",
    "gap_ms",
    "SEED_LEVELS",
    "seed_level",
    "seeded",
    "starting_out",
    "DOWN_AT",
    "UP_AT",
    "WINDOW",
    "allowed_depth",
    "angle_for",
    "explain",
    "same_misconception",
    "selection_offset",
    "update",
]
