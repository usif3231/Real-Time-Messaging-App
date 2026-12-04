"""
Agreed data models and message-format helpers for the server core (Person 1).

Agreed JSON wire format across both protocols (Work Split Section 2):
{
    "v": 1,
    "type": "msg",
    "id": "9f1c2e7a-4b1d-4c8e-9a3f-2d7e5b6c1a40",
    "from": "alice",
    "to": "bob",
    "seq": 42,
    "ts": 1764000000,
    "body": "hi"
}
"""

from dataclasses import dataclass, field
import time
from typing import Any, Awaitable, Callable
import uuid

PROTOCOL_VERSION = 1

# Supported message types from the agreed format
TYPE_HELLO = "hello"
TYPE_MSG = "msg"
TYPE_ACK = "ack"
TYPE_SYNC = "sync"
TYPE_ERROR = "error"

VALID_TYPES = frozenset({TYPE_HELLO, TYPE_MSG, TYPE_ACK, TYPE_SYNC, TYPE_ERROR})

# A send callback provided by a protocol adapter (WebSocket or HTTP long-poll).
# May be either an async coroutine function (`async def`) or a plain function (`def`).
SendFn = Callable[[dict[str, Any]], Awaitable[None] | None]


def make_ack(msg_id: str, seq: int) -> dict[str, Any]:
    """Builds a server-to-client acknowledgment message for a stored message."""
    return {
        "v": PROTOCOL_VERSION,
        "type": TYPE_ACK,
        "id": msg_id,
        "from": "server",
        "to": None,
        "seq": seq,
        "ts": int(time.time()),
        "body": "",
    }


def make_error(reason: str) -> dict[str, Any]:
    """Builds a server-to-client error message describing invalid input."""
    return {
        "v": PROTOCOL_VERSION,
        "type": TYPE_ERROR,
        "id": str(uuid.uuid4()),
        "from": "server",
        "to": None,
        "seq": 0,
        "ts": int(time.time()),
        "body": reason,
    }


@dataclass(eq=False)
class Session:
    """
    Represents one active client connection registered with the server core.

    Each connection receives its own unique ``session_id`` so a user logged in
    on two devices simultaneously has two distinct sessions, and closing one
    browser tab removes only that session.
    """

    user: str
    send_fn: SendFn
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    connected_at_ms: int = field(default_factory=lambda: int(time.time() * 1000))

    def __hash__(self) -> int:
        return hash(self.session_id)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Session):
            return False
        return self.session_id == other.session_id

    def __repr__(self) -> str:
        return f"Session(session_id={self.session_id!r}, user={self.user!r})"
