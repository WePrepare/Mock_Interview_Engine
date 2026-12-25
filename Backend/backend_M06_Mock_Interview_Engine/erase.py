"""Erase one student: the right to erasure behind Settings' "Delete everything" (2026-12-10).

Settings promised "delete all of it" and called only M04, so every answer a student had
given stayed here in `TurnRecord.text`. This removes every row M06 holds about the student:
their interviews, and every row keyed by one of those interviews (turns, events, checkpoints,
write-ups, the model-call log, the outboxes that had not sent yet), their library, attempts
and question-bank seeds, and the question-bank PDF drawn for them on disk.

One table names nobody: `m06_qbank_answer` keeps an answer once for everyone who was asked
the same thing. But an answer about a line of the student's own resume, or to the follow-ups
put to their own words, is about them alone. Those are worked out from their interviews
before the interviews go (`_written_for`, 2026-12-25).

The tables are found from the schema, not listed by hand: a row with this `candidate_id`, or
with a `session_id`, `first_session_id` or `last_session_id` of one of their interviews. A
table added later is covered without touching this file. What other modules hold (marks in
M13, the skill graph in M04) is theirs to erase; the shell asks each.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from dataclasses import replace

from sqlalchemy import delete, or_
from sqlmodel import Session, SQLModel, select

from . import qbank
from .models import InterviewSession, QBankAnswer, TurnRecord
from .qbank.answers import brief_hash
from .qbank.book import prepare

log = logging.getLogger("uvicorn.error")

#: Columns that hold one of the student's interview ids.
SESSION_KEYS = ("session_id", "first_session_id", "last_session_id")


def _written_for(db: Session, candidate_id: uuid.UUID) -> tuple[set[str], set[str]]:
    """The question bank's answers that are about this student: (question keys, brief hashes).

    A question about their resume goes by its key, whatever was asked after it. Any other goes
    by its hash, once for each length its follow-ups have had, because every new follow-up
    wrote a new row. A bank question with no follow-ups is everyone's, and stays."""
    keys: set[str] = set()
    hashes: set[str] = set()
    for question in prepare(db, candidate_id)[0]:
        if question.resume:
            keys.add(question.key)
            continue
        for n in range(1, len(question.follow_ups) + 1):
            hashes.add(brief_hash(replace(question, follow_ups=question.follow_ups[:n])))
    return keys, hashes


def had_a_design_round(db: Session, candidate_id: uuid.UUID) -> bool:
    """Whether a room was ever opened for this student on the design canvas (M08)."""
    found = select(TurnRecord.id).where(
        TurnRecord.candidate_id == candidate_id, TurnRecord.question_source == "m08_problem"
    )
    return db.exec(found.limit(1)).first() is not None


def erase(db: Session, candidate_id: uuid.UUID) -> dict[str, int]:
    """Delete everything M06 holds on `candidate_id`. Returns rows removed per table."""
    try:
        keys, hashes = _written_for(db, candidate_id)
    except Exception:  # noqa: BLE001 - an interview that cannot be read must still be erased
        log.exception("M06: could not work out the question bank answers to erase")
        db.rollback()
        keys, hashes = set(), set()
    sessions = list(
        db.exec(
            select(InterviewSession.id).where(InterviewSession.candidate_id == candidate_id)
        ).all()
    )
    removed: dict[str, int] = {}
    if keys or hashes:
        table = QBankAnswer.__table__  # type: ignore[attr-defined]
        theirs = or_(table.c.question_key.in_(keys), table.c.brief_hash.in_(hashes))
        if count := db.execute(delete(table).where(theirs)).rowcount or 0:
            removed[QBankAnswer.__tablename__] = count
    # Children before parents, and the interviews last: they say which rows are the student's.
    for table in reversed(SQLModel.metadata.sorted_tables):
        if not table.name.startswith("m06_") or table.name == InterviewSession.__tablename__:
            continue
        found = []
        if "candidate_id" in table.c:
            found.append(table.c.candidate_id == candidate_id)
        if sessions:
            found += [table.c[key].in_(sessions) for key in SESSION_KEYS if key in table.c]
        if not found:
            continue
        count = db.execute(delete(table).where(or_(*found))).rowcount or 0
        if count:
            removed[table.name] = count
    count = (
        db.execute(
            delete(InterviewSession.__table__).where(  # type: ignore[arg-type]
                InterviewSession.__table__.c.candidate_id == candidate_id  # type: ignore[attr-defined]
            )
        ).rowcount
        or 0
    )
    if count:
        removed[InterviewSession.__tablename__] = count
    db.commit()

    folder = qbank.storage_dir() / str(candidate_id)
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
        removed["question_bank_files"] = 1
    return removed
