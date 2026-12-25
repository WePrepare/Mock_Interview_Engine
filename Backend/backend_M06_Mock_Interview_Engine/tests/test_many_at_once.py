"""Many students at once (25 Dec 2026).

About fifteen open interviews used to stop the whole service: each live stream kept
a database connection and a worker thread until it closed. These hold the pieces of
the fix in place, one by one.
"""

from __future__ import annotations

import asyncio
import threading
import uuid
from types import SimpleNamespace

from ai_core.identity import Role
from starlette.requests import Request

from backend_M06_Mock_Interview_Engine import access, store
from backend_M06_Mock_Interview_Engine.adapters.live import NOBODY, LiveQuestions
from backend_M06_Mock_Interview_Engine.agents import guard
from backend_M06_Mock_Interview_Engine.broker import TokenBroker

from .conftest import student


def test_the_access_check_gives_its_connection_back(engine, db):
    candidate = uuid.uuid4()
    row, _ = store.create_session(db, candidate_id=candidate, kind="mock", mode="mock", minutes=15)
    db.commit()
    path = f"/v1/interviews/{row.id}/events"
    request = Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "query_string": b"",
            "headers": [(k.lower().encode(), v.encode()) for k, v in student(candidate).items()],
            "path_params": {"session_id": str(row.id)},
            "client": ("127.0.0.1", 1),
        }
    )
    who = access.enforce_access(request, db)
    assert who is not None and who.role is Role.student
    assert not db.in_transaction(), "a stream would hold it for the whole interview"


def test_a_message_from_another_thread_reaches_a_waiting_stream():
    broker, session = TokenBroker(), uuid.uuid4()

    async def one_stream() -> dict | None:
        mailbox = broker.subscribe(session)
        threading.Timer(0.05, broker.publish, (session, {"token": "Hello"})).start()
        return await mailbox.get(5)

    assert asyncio.run(one_stream()) == {"token": "Hello"}


def test_three_hundred_waiting_streams_need_no_threads():
    broker, sessions = TokenBroker(), [uuid.uuid4() for _ in range(300)]

    async def everyone() -> list[dict | None]:
        mailboxes = [broker.subscribe(s) for s in sessions]
        waiting = [asyncio.create_task(m.get(10)) for m in mailboxes]
        await asyncio.sleep(0)
        before = threading.active_count()
        for n, session in enumerate(sessions):
            broker.publish(session, {"token": str(n)})
        got = await asyncio.gather(*waiting)
        assert threading.active_count() <= before
        return got

    assert [m["token"] for m in asyncio.run(everyone())] == [str(n) for n in range(300)]


def test_a_stream_that_stopped_reading_loses_previews_and_nothing_else():
    broker, session = TokenBroker(maxsize=2), uuid.uuid4()

    async def slow() -> list[dict | None]:
        mailbox = broker.subscribe(session)
        for n in range(5):
            broker.publish(session, {"token": n})
        await asyncio.sleep(0)
        return [await mailbox.get(0.01) for _ in range(3)]

    assert asyncio.run(slow()) == [{"token": 0}, {"token": 1}, None]


class Bank(LiveQuestions):
    """M05 with one round type shared by all, and one item written for one student."""

    def __init__(self, owner: str):
        super().__init__("http://m05.invalid")
        self.owner, self.asked = owner, []

    def select(self, request):
        self.asked.append((request["round_type"], request["candidate_id"]))
        shared = request["round_type"] == "dsa"
        return {"question": {}} if shared or request["candidate_id"] == self.owner else None


def _ask(round_type: str, candidate: str) -> dict:
    return {"round_type": round_type, "time_remaining_s": 900, "candidate_id": candidate}


def test_what_the_bank_serves_is_asked_once_for_everybody():
    bank = Bank(owner="a")
    assert all(bank.serves(_ask("dsa", str(n))) for n in range(50))
    assert bank.asked == [("dsa", str(NOBODY))]


def test_an_item_written_for_one_student_counts_for_that_student_only():
    bank = Bank(owner="a")
    assert bank.serves(_ask("resume", "a")) is True
    assert bank.serves(_ask("resume", "b")) is False
    assert bank.serves(_ask("resume", "a")) is True


def test_what_nobody_has_said_is_worked_out_once_per_question():
    points = ["Names uniform distribution or a bounded load factor as a condition"]
    allowed = ["Why is a hash table lookup constant time on average?"]
    guard._unsaid.cache_clear()
    line = "What about the table's load"
    assert guard.names_a_point(line, points, allowed) is None
    assert guard.names_a_point(line + " factor", points, allowed) == "load factor"
    assert guard._unsaid.cache_info().misses == 1
    # Something the student says next changes the answer, never the old one served again.
    said = [*allowed, "The load factor stays bounded."]
    assert guard.names_a_point(line + " factor", points, said) is None


def test_the_model_pools_are_sized_for_people_waiting():
    from backend_M06_Mock_Interview_Engine import llm

    pools = SimpleNamespace(live=llm._CALLS._max_workers, notes=llm._BACKGROUND_CALLS._max_workers)
    assert pools.live >= 100, "one waiting student is one thread"
    assert pools.notes < pools.live
