"""Erase one student: the right to erasure behind Settings' "Delete everything" (2026-12-10).

Settings promised "delete all of it" and called only M04, so every answer a student had
given stayed here in `TurnRecord.text`. This removes every row M06 holds about the student:
their interviews, and every row keyed by one of those interviews (turns, events, checkpoints,
write-ups, the model-call log, the outboxes that had not sent yet), their library, attempts
and question-bank seeds, and the question-bank PDF drawn for them on disk.

The tables are found from the schema, not listed by hand: a row with this `candidate_id`, or
with a `session_id`, `first_session_id` or `last_session_id` of one of their interviews. A
table added later is covered without touching this file. What other modules hold (marks in
M13, the skill graph in M04) is theirs to erase; the shell asks each.
"""

from __future__ import annotations

import shutil
import uuid

from sqlalchemy import delete, or_
from sqlmodel import Session, SQLModel, select

from . import qbank
from .models import InterviewSession

#: Columns that hold one of the student's interview ids.
SESSION_KEYS = ("session_id", "first_session_id", "last_session_id")


def erase(db: Session, candidate_id: uuid.UUID) -> dict[str, int]:
    """Delete everything M06 holds on `candidate_id`. Returns rows removed per table."""
    sessions = list(
        db.exec(
            select(InterviewSession.id).where(InterviewSession.candidate_id == candidate_id)
        ).all()
    )
    removed: dict[str, int] = {}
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
