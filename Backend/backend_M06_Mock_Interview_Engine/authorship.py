"""Typed answers that read as an AI tool's: the concern card at the end (26 Dec).

A tester pasted a chatbot's replies into the answer box, headings and all, and nothing was said.
The panel now raises it once, after the interview, as an honest concern and never an accusation:
nobody can tell for certain who wrote a text, so each answer listed says exactly what was seen, and
a student who wrote it is told they can ignore the card.

**What counts**, on a typed answer of `MIN_WORDS` words or more:

* most of it was pasted, not typed. The room counts pasted characters; it never sends what was
  pasted, and a paste from the student's own notes beside the conversation is not counted;
* it carries a chatbot's layout: markdown headings, bold marks, escaped list numbers;
* it has a line a chatbot writes around an answer ("Here's a concise answer", "As an AI").

**What does not:** good English, long words, dashes, a numbered list, a quick or a perfect answer.
Those say nothing about who wrote it, and guessing from them accuses the students who write well.
Spoken answers, code and the canvas's own text are never looked at.

It changes nothing else: no event, no mark, no follow-up. It is read off the log when the notes are
built, so an interview from before today shows it too.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from .models import SessionEvent

#: Shorter than this, layout and pasting say nothing.
MIN_WORDS = 40
#: The share of an answer that has to have been pasted for the answer to be called pasted.
MOSTLY = 0.6

PASTED = "It was pasted in, not typed."
LAYOUT = "It has the headings or bold marks a chatbot puts in its replies."
WRAPPER = "It has a line chatbots write around an answer: “{said}”."

_CODE = re.compile(r"```.*?(?:```|\Z)", re.S)
#: What the room adds under a design answer (`design.ts`): the canvas, in M08's words.
_CANVAS = re.compile(r"\n+---\nMy design, as drawn on the canvas:.*\Z", re.S)
_HEADING = re.compile(r"^#{1,6}\s+\S", re.M)
_BOLD = re.compile(r"\*\*[^*\n]{2,}\*\*")
_ESCAPED = re.compile(r"^\s*\d+\\[.)]", re.M)
_WRAPPERS = re.compile(
    r"\bas an ai(?: language)?(?: model| assistant)?\b"
    r"|\bhere(?:'|’)?(?:s| is) (?:an?|the|your) (?:[\w-]+,? ){0,3}"
    r"(?:answer|response|explanation|breakdown|version)\b"
    r"(?= (?:you|to|for|that|suitable)|\s*[:.\n])"
    r"|\bin an interview,? you (?:can|could|might|should) (?:say|answer)\b"
    r"|\b(?:sample|model|interview-ready|suggested) answer\s*:",
    re.I,
)


class ConcernedAnswer(BaseModel):
    question: str
    #: What was seen, one plain sentence each.
    seen: list[str]


class Concern(BaseModel):
    title: str
    text: str
    #: What it does not do, said apart so it is not missed.
    assurance: str
    answers: list[ConcernedAnswer] = Field(default_factory=list)


def seen_in(text: str, *, pasted_chars: int = 0) -> list[str]:
    """What an AI tool's answer shows in this one, or nothing."""
    prose = _CANVAS.sub("", _CODE.sub(" ", text)).strip()
    if len(prose.split()) < MIN_WORDS:
        return []
    out = []
    if pasted_chars >= MOSTLY * len(prose):
        out.append(PASTED)
    if _HEADING.search(prose) or _ESCAPED.search(prose) or len(_BOLD.findall(prose)) >= 2:
        out.append(LAYOUT)
    if wrapper := _WRAPPERS.search(prose):
        out.append(WRAPPER.format(said=wrapper.group(0).strip(" :")))
    return out


def concern(events: list[SessionEvent]) -> Concern | None:
    """The card, or None when nothing was seen: one entry per question, in the order asked."""
    asked: dict[str, str] = {}
    question = ""
    found: dict[str, list[str]] = {}
    for event in sorted(events, key=lambda e: e.seq):
        p = event.payload
        if event.kind == "question.asked":
            if p.get("question_source") == "closing":
                question = ""
            elif p.get("new_question", p.get("probe_move") is None):
                question = str((p.get("item") or {}).get("stem") or p.get("text") or "")
            asked[str(p.get("turn_id"))] = question
        elif event.kind == "answer.received" and not p.get("asr"):
            about = asked.get(str(p.get("question_turn_id")), "")
            seen = seen_in(str(p.get("text") or ""), pasted_chars=int(p.get("pasted_chars") or 0))
            if about and seen:
                kept = found.setdefault(about, [])
                kept.extend(line for line in seen if line not in kept)
    if not found:
        return None
    many = len(found) != 1
    return Concern(
        title="An honest concern from the panel",
        text=(
            f"{'Answers to ' + str(len(found)) + ' questions look' if many else 'One answer looks'}"
            " like an AI tool may have written "
            f"{'them' if many else 'it'}. If you wrote {'them' if many else 'it'} yourself, that's "
            "fine, and you can ignore this. Learning with AI is a good thing. Depending on it "
            "during an assessment won't help you the way it should, because the real interview "
            "won't have it. We're saying so because WePrepare wants only the best for you."
        ),
        assurance="It changed nothing about how your answers were marked.",
        answers=[ConcernedAnswer(question=q, seen=seen) for q, seen in found.items()],
    )


__all__ = ["Concern", "ConcernedAnswer", "concern", "seen_in"]
