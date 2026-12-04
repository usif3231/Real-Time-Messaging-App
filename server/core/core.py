"""
Core API interface, Day-1 stub, and production delivery engine (Person 1).

Agreed Core API (Work Split Section 4):
- core.connect(user, send_fn) -> session
- core.disconnect(session)
- core.submit(session, msg)      # dedupe, assign seq, store, route, ack
- core.sync(session, last_seq)   # replay missed messages in order
- core.stats() -> dict           # connections, msgs/sec, totals, bytes, latency

Protocol adapters (WebSocket and HTTP long-poll) only translate wire formats
into calls on this core; all deduplication, ordering, replay, fault-isolated
routing, and live metrics live here.
"""

from abc import ABC, abstractmethod
import asyncio
from collections import deque
import inspect
import json
import time
from typing import Any

from server.core.models import (
    PROTOCOL_VERSION,
    TYPE_MSG,
    SendFn,
    Session,
    make_ack,
)
from server.core.store import InMemoryStore, MessageStore


class ServerCore(ABC):
    """Agreed Core API contract used by Person 2 (adapters) and Person 4 (stats)."""

    @abstractmethod
    def connect(self, user: str, send_fn: SendFn) -> Session:
        """Registers a connected client session and returns its Session handle."""

    @abstractmethod
    def disconnect(self, session: Session | None) -> None:
        """Gracefully removes only ``session`` without affecting other clients."""

    @abstractmethod
    async def submit(self, session: Session, msg: dict[str, Any]) -> dict[str, Any]:
        """Deduplicates, sequences, stores, routes, and acknowledges a chat message."""

    @abstractmethod
    async def sync(self, session: Session, last_seq: int) -> list[dict[str, Any]]:
        """Replays all messages for ``session.user`` with ``seq > last_seq`` in order."""

    @abstractmethod
    def stats(self) -> dict[str, Any]:
        """Returns live metrics for the ``/stats`` page."""


class CoreStub(ServerCore):
    """Day-1 stub implementation allowing protocol adapters to test early."""

    def __init__(self, store: MessageStore | None = None) -> None:
        self.store = store

    def connect(self, user: str, send_fn: SendFn) -> Session:
        return Session(user=user, send_fn=send_fn)

    def disconnect(self, session: Session | None) -> None:
        pass

    async def submit(self, session: Session, msg: dict[str, Any]) -> dict[str, Any]:
        msg_id = msg.get("id", "") if isinstance(msg, dict) else ""
        return make_ack(msg_id, 0)

    async def sync(self, session: Session, last_seq: int) -> list[dict[str, Any]]:
        return []

    def stats(self) -> dict[str, Any]:
        return {
            "active_connections": 0,
            "messages_per_sec": 0.0,
            "total_messages": 0,
            "total_bytes": 0,
            "avg_latency_ms": 0.0,
        }


class _SessionDispatcher:
    """
    Per-session FIFO async queue + background worker task.

    Guarantees two critical transport properties at the same time:
    1. Non-blocking: a slow or hung recipient socket never stalls the sender
       or any other connected client.
    2. Strict per-client ordering: messages queued for one client are always
       sent in exact FIFO sequence order.
    """

    def __init__(
        self,
        session: Session,
        on_failure: Any,
    ) -> None:
        self._session = session
        self._on_failure = on_failure
        self._queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None
        self._closed: bool = False

    def enqueue(self, msg: dict[str, Any]) -> None:
        """Queues ``msg`` for asynchronous in-order delivery without blocking."""
        if self._closed:
            return
        self._queue.put_nowait(msg)
        if self._task is None or self._task.done():
            loop = asyncio.get_running_loop()
            self._task = loop.create_task(self._drain())

    def close(self) -> None:
        """Marks the dispatcher closed and cancels any pending background send."""
        self._closed = True
        if self._task is not None and not self._task.done():
            self._task.cancel()

    async def _drain(self) -> None:
        """Pops messages one by one and delivers them to the session's callback."""
        try:
            while not self._closed:
                msg = await self._queue.get()
                try:
                    result = self._session.send_fn(msg)
                    if inspect.isawaitable(result):
                        await result
                except asyncio.CancelledError:
                    raise
                except Exception:
                    # Broken socket: remove ONLY this failed session; others keep running.
                    self._on_failure(self._session)
                    return
        except asyncio.CancelledError:
            pass


class MessagingCore(ServerCore):
    """
    Production implementation of ``ServerCore`` (Person 1).

    Provides deduplication, strict sequence ordering, offline reconnect replay,
    non-blocking fault-isolated multi-client routing, graceful single-session
    disconnect, and live server statistics.
    """

    STATS_WINDOW_SEC: float = 5.0

    def __init__(self, store: MessageStore | None = None) -> None:
        self._store: MessageStore = store if store is not None else InMemoryStore()
        self._sessions_by_id: dict[str, Session] = {}
        self._sessions_by_user: dict[str, set[Session]] = {}
        self._dispatchers: dict[str, _SessionDispatcher] = {}

        # Live server metrics
        self._started_at: float = time.monotonic()
        self._total_messages: int = 0
        self._total_bytes: int = 0
        self._total_latency_ms: float = 0.0
        self._recent_delivery_times: deque[float] = deque()

    def connect(self, user: str, send_fn: SendFn) -> Session:
        """
        Registers a connected client session. Supports multiple simultaneous
        devices per user (e.g., phone + laptop).
        """
        if not isinstance(user, str) or not user.strip():
            raise ValueError("user must be a non-empty string")
        if not callable(send_fn):
            raise TypeError("send_fn must be callable")

        session = Session(user=user, send_fn=send_fn)
        self._sessions_by_id[session.session_id] = session
        self._dispatchers[session.session_id] = _SessionDispatcher(
            session=session,
            on_failure=self.disconnect,
        )
        self._sessions_by_user.setdefault(user, set()).add(session)
        return session

    def disconnect(self, session: Session | None) -> None:
        """
        Gracefully removes ONLY the given session (tab closed or Wi-Fi dropped),
        leaving every other client—and any other device of the same user—active.
        """
        if session is None:
            return
        removed = self._sessions_by_id.pop(session.session_id, None)
        if removed is None:
            return

        dispatcher = self._dispatchers.pop(session.session_id, None)
        if dispatcher is not None:
            dispatcher.close()

        user_sessions = self._sessions_by_user.get(removed.user)
        if user_sessions is not None:
            user_sessions.discard(removed)
            if not user_sessions:
                del self._sessions_by_user[removed.user]

    async def submit(self, session: Session, msg: dict[str, Any]) -> dict[str, Any]:
        """
        Handles an outgoing chat message:
        1. Normalize missing envelope defaults (v, type, from, ts).
        2. Skip repeated UUIDs (no duplicate storage or delivery), returning original ack.
        3. Assign next ``seq`` and store via ``MessageStore``.
        4. Push non-blockingly to every active session of the recipient (and
           sender's other devices, if any).
        5. Update live metrics and return ``ack``.
        """
        if session is None:
            raise ValueError("session must not be None")
        if not isinstance(msg, dict):
            raise TypeError("msg must be a dict")

        msg_id = msg.get("id")
        if not isinstance(msg_id, str) or not msg_id.strip():
            raise ValueError("msg['id'] must be a non-empty string")

        start = time.perf_counter()

        # Work on a normalized copy so we don't surprise callers.
        normalized = dict(msg)
        if not normalized.get("v"):
            normalized["v"] = PROTOCOL_VERSION
        if not normalized.get("type"):
            normalized["type"] = TYPE_MSG
        if not normalized.get("from"):
            normalized["from"] = session.user
        if not normalized.get("ts"):
            normalized["ts"] = int(time.time())

        # Check for duplicate UUID before storing.
        is_duplicate = self._store.has(msg_id)
        assigned_seq = self._store.append(normalized)
        normalized["seq"] = assigned_seq

        if is_duplicate:
            return make_ack(msg_id, assigned_seq)

        # Push asynchronously to every online session of the recipient.
        recipient = normalized.get("to")
        if isinstance(recipient, str) and recipient.strip():
            for target in list(self._sessions_by_user.get(recipient, ())):
                self._enqueue_delivery(target, dict(normalized))

        # Mirror to sender's other devices (avoid double-delivery on self-chat).
        sender = normalized.get("from")
        if isinstance(sender, str) and sender != recipient:
            for other_device in list(self._sessions_by_user.get(sender, ())):
                if other_device != session:
                    self._enqueue_delivery(other_device, dict(normalized))

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        payload_bytes = len(json.dumps(normalized).encode("utf-8"))
        self._record_metric(payload_bytes, elapsed_ms)

        return make_ack(msg_id, assigned_seq)

    async def sync(self, session: Session, last_seq: int) -> list[dict[str, Any]]:
        """
        Replays all messages involving ``session.user`` with ``seq > last_seq``
        in strictly ascending ``seq`` order.

        Enqueues each missed message onto ``session``'s FIFO dispatcher (for
        WebSocket push) and also returns the ordered list (for HTTP long-poll).
        """
        if session is None:
            raise ValueError("session must not be None")

        missed = self._store.since(session.user, last_seq)
        for m in missed:
            self._enqueue_delivery(session, dict(m))
        return missed

    def stats(self) -> dict[str, Any]:
        """Returns a live snapshot of all 5 agreed server metrics."""
        now = time.monotonic()
        self._prune_old_metrics(now)

        elapsed = max(0.001, min(self.STATS_WINDOW_SEC, now - self._started_at))
        msgs_per_sec = round(len(self._recent_delivery_times) / elapsed, 2)
        avg_latency = (
            0.0
            if self._total_messages == 0
            else round(self._total_latency_ms / self._total_messages, 2)
        )

        return {
            "active_connections": len(self._sessions_by_id),
            "messages_per_sec": msgs_per_sec,
            "total_messages": self._total_messages,
            "total_bytes": self._total_bytes,
            "avg_latency_ms": avg_latency,
        }

    def close(self) -> None:
        """Cancels all session dispatcher tasks and clears active sessions."""
        for dispatcher in list(self._dispatchers.values()):
            dispatcher.close()
        self._dispatchers.clear()
        self._sessions_by_id.clear()
        self._sessions_by_user.clear()

    def _enqueue_delivery(self, target: Session, msg: dict[str, Any]) -> None:
        dispatcher = self._dispatchers.get(target.session_id)
        if dispatcher is not None:
            dispatcher.enqueue(msg)

    def _record_metric(self, payload_bytes: int, latency_ms: float) -> None:
        now = time.monotonic()
        self._total_messages += 1
        self._total_bytes += max(0, payload_bytes)
        self._total_latency_ms += max(0.0, latency_ms)
        self._recent_delivery_times.append(now)
        self._prune_old_metrics(now)

    def _prune_old_metrics(self, now: float) -> None:
        cutoff = now - self.STATS_WINDOW_SEC
        while self._recent_delivery_times and self._recent_delivery_times[0] < cutoff:
            self._recent_delivery_times.popleft()
