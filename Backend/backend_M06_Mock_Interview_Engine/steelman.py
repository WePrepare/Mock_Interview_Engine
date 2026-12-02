"""Steelman probes (FR-6.20, spec §6.5), 2026-12-02.

Final Boss only. Once in an interview at most, after a strong answer, the
interviewer states something about the topic that is false — on purpose — and
listens for whether the student pushes back. "Hash maps guarantee O(1) worst
case, right?" is the spec's example.

The false statement is one of the question's AUTHORED misconceptions (M05's
`misconceptions`): written as false by a person, so it is false by
construction. A model asked to invent one could produce something true, and
the student would then be marked for disagreeing with a fact.

The line does not telegraph. No "correct me if I'm wrong", no "is it true
that": the claim is said as a colleague would say it, and the panel does not
say afterwards whether the student caught it. The notes do (`report.py`), and
M13 scores the reply under its `push_back` rubric, where agreeing is a note
and never a penalty (M13 EC-13.10).
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

#: Said as a colleague would, so the claim sounds like something to agree with.
FRAMES: tuple[str, ...] = (
    "Just so we're on the same page: {claim} Would you agree?",
    "Most people I've worked with would tell you that {claim} Fair?",
    "So it follows that {claim} Right?",
)


def _pick(options: Sequence[str], seed: str, salt: str) -> str:
    digest = hashlib.sha256(f"{salt}:{seed}".encode()).digest()
    return options[int.from_bytes(digest[:4], "big") % len(options)]


def as_clause(sentence: str) -> str:
    """The misconception as it follows "…that": its first letter lowered,
    unless the first word is an acronym or a name ("SQL", "LangChain"), and
    ending in a full stop."""
    text = " ".join(sentence.split()).strip()
    if not text:
        return text
    first, _, rest = text.partition(" ")
    if first[1:] == first[1:].lower() and not first[:1].isdigit():
        first = first[:1].lower() + first[1:]
    text = f"{first} {rest}".strip()
    if text[-1] not in ".!?":
        text += "."
    return text


def claim_for(misconceptions: Sequence[str], seed: str) -> str | None:
    """Which authored misconception this interview asserts — stable per seed,
    so a replayed step says the same thing."""
    usable = [m for m in misconceptions if m and m.strip()]
    if not usable:
        return None
    return _pick(usable, seed, "claim")


def line(claim: str, seed: str) -> str:
    """The interviewer's sentence around the claim."""
    return _pick(FRAMES, seed, "frame").format(claim=as_clause(claim))


__all__ = ["FRAMES", "as_clause", "claim_for", "line"]
