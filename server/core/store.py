"""
Agreed store interface and in-memory implementation (Person 1).

Agreed interface between Person 1 (Server Core) and Person 4 (Storage):
- store.append(msg) -> seq
- store.since(user, seq) -> list
- store.has(id) -> bool

Person 1 builds ``InMemoryStore`` behind this interface so the core can run
and pass tests independently; Person 4 drops in ``SqliteStore`` behind the
exact same three methods.
"""

from abc import ABC, abstractmethod
import threading
from typing import Any


class MessageStore(ABC):
    """Abstract persistence contract implemented by InMemoryStore and SqliteStore."""

    @abstractmethod
    def append(self, msg: dict[str, Any]) -> int:
        """
        Assigns the next monotonically increasing sequence number, persists
        ``msg``, and returns its ``seq``. Idempotent for repeated ``msg["id"]``.
        """

    @abstractmethod
    def since(self, user: str, seq: int) -> list[dict[str, Any]]:
        """
        Returns all stored messages addressed to OR sent by ``user`` with
        ``msg["seq"] > seq``, ordered by ascending ``seq``.
        """

    @abstractmethod
    def has(self, msg_id: str) -> bool:
        """Returns True if a message with UUID ``msg_id`` is already stored."""


class InMemoryStore(MessageStore):
    """Thread-safe in-memory message store implementing ``MessageStore``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next_seq: int = 0
        self._messages: list[dict[str, Any]] = []
        self._id_to_seq: dict[str, int] = {}

    def append(self, msg: dict[str, Any]) -> int:
        """Stores a copy of ``msg`` with the next ``seq`` (idempotent by ``id``)."""
        if not isinstance(msg, dict):
            raise TypeError("msg must be a dict")
        msg_id = msg.get("id")
        if not isinstance(msg_id, str) or not msg_id.strip():
            raise ValueError("msg['id'] must be a non-empty string")

        with self._lock:
            existing_seq = self._id_to_seq.get(msg_id)
            if existing_seq is not None:
                msg["seq"] = existing_seq
                return existing_seq

            self._next_seq += 1
            assigned_seq = self._next_seq
            msg["seq"] = assigned_seq

            # Store a shallow copy so later external mutations cannot alter history.
            self._messages.append(dict(msg))
            self._id_to_seq[msg_id] = assigned_seq
            return assigned_seq

    def since(self, user: str, seq: int) -> list[dict[str, Any]]:
        """Returns copies of all messages involving ``user`` with ``seq`` > given value."""
        if not isinstance(user, str) or not user.strip():
            return []

        with self._lock:
            return [
                dict(m)
                for m in self._messages
                if m["seq"] > seq and (m.get("to") == user or m.get("from") == user)
            ]

    def has(self, msg_id: str) -> bool:
        """O(1) duplicate check by client-generated UUID."""
        if not isinstance(msg_id, str):
            return False
        with self._lock:
            return msg_id in self._id_to_seq

    def __len__(self) -> int:
        """Returns the number of unique messages currently stored."""
        with self._lock:
            return len(self._messages)
