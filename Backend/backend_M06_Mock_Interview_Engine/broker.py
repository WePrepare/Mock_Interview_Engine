"""Transient per-session channels for what is not on the event log yet.

The SSE stream is two sources merged (spec §7):

* **the event log**, tailed by `seq` — durable, replayable, and the only thing
  a reconnecting client needs (`Last-Event-ID` is a seq);
* **interviewer tokens**, published here while a step is still running, so a
  student sees the interviewer start talking before the step has finished
  (the AC-6.4 gate is time to the first visible token).

Tokens are a preview. The `question.asked` event that follows carries the text
of record, and a client replaces the preview with it — which is also what
happens when the guard swaps a model line for its template mid-stream.

In-process on purpose: one API process in Phase 1. Several processes need a
shared channel (the master plan's Redis), and this class is the seam for it.
"""

from __future__ import annotations

import asyncio
import threading
from collections import defaultdict, deque
from uuid import UUID


class Listener:
    """One live stream's mailbox. Filled from any thread, read on the event loop.

    Waiting costs nothing but this object. It was a `queue.Queue` read in a worker thread
    until 25 Dec 2026, and a thread per open interview is six interviews on two processors.
    """

    def __init__(self, maxsize: int):
        self._loop = asyncio.get_running_loop()
        self._messages: deque[dict] = deque()
        self._maxsize = maxsize
        self._ready = asyncio.Event()

    def put(self, message: dict) -> None:
        try:
            self._loop.call_soon_threadsafe(self._add, message)
        except RuntimeError:
            pass  # the loop has closed: nobody is listening

    def _add(self, message: dict) -> None:
        # A client that stopped reading loses previews, never events: the log is still
        # there when it catches up.
        if len(self._messages) < self._maxsize:
            self._messages.append(message)
            self._ready.set()

    async def get(self, timeout: float) -> dict | None:
        """The next message, or None when `timeout` seconds pass without one."""
        if not self._messages:
            self._ready.clear()
            try:
                await asyncio.wait_for(self._ready.wait(), timeout)
            except TimeoutError:
                return None
        return self._messages.popleft() if self._messages else None


class TokenBroker:
    def __init__(self, maxsize: int = 1000):
        self._subscribers: dict[UUID, list[Listener]] = defaultdict(list)
        self._lock = threading.Lock()
        self._maxsize = maxsize

    def subscribe(self, session_id: UUID) -> Listener:
        """Called on the event loop that will read it."""
        q = Listener(self._maxsize)
        with self._lock:
            self._subscribers[session_id].append(q)
        return q

    def unsubscribe(self, session_id: UUID, q: Listener) -> None:
        with self._lock:
            subscribers = self._subscribers.get(session_id, [])
            if q in subscribers:
                subscribers.remove(q)
            if not subscribers:
                self._subscribers.pop(session_id, None)

    def publish(self, session_id: UUID, message: dict) -> None:
        with self._lock:
            targets = list(self._subscribers.get(session_id, []))
        for q in targets:
            q.put(message)


broker = TokenBroker()

__all__ = ["Listener", "TokenBroker", "broker"]
