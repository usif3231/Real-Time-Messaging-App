"""
Abstract base classes and backend contracts for Person 2 protocol adapters.

Defines:
- CoreBackendInterface: The methods Student 1's core router exposes to adapters.
- BaseProtocolAdapter: The unified interface implemented by WebSocket and HTTP adapters.
"""

from abc import ABC, abstractmethod
from typing import Any, Protocol, runtime_checkable
from aiohttp import web


@runtime_checkable
class CoreBackendInterface(Protocol):
    """Contract expected from Student 1's core message router."""

    async def register_ws(self, user: str, ws: web.WebSocketResponse) -> None: ...
    async def unregister_ws(self, user: str, ws: web.WebSocketResponse) -> None: ...
    async def handle_message(
        self, sender: str, recipient: str, text: str, msg_id: str | None = None
    ) -> Any: ...
    async def handle_ack(self, user: str, msg_id: str) -> None: ...
    async def handle_sync(self, user: str, last_seq: int) -> list[dict]: ...
    async def wait_for_message(self, user: str) -> None: ...


class BaseProtocolAdapter(ABC):
    """
    Abstract base class for all application-layer protocol adapters.
    Ensures WebSocket and HTTP long-polling adapters register routes
    and authenticate clients consistently.
    """

    @property
    @abstractmethod
    def protocol_name(self) -> str:
        """Human-readable identifier for this protocol (e.g., 'websocket', 'http-long-poll')."""

    @abstractmethod
    def register_routes(self, app: web.Application) -> None:
        """Attach this adapter's HTTP/WebSocket endpoints to the aiohttp Application."""

    @staticmethod
    async def verify_auth(core: Any, user: str, token: str | None) -> bool:
        """
        Verify a client's session token if Student 1's core provides an
        `authenticate(user, token)` method. Falls back to True when auth
        is not yet enabled on the core backend.
        """
        auth_fn = getattr(core, "authenticate", None)
        if callable(auth_fn):
            result = auth_fn(user, token)
            if hasattr(result, "__await__"):
                return bool(await result)
            return bool(result)
        return True