"""Base protocol adapter and Person 1 Core API contract (Work Split Section 4)."""

from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Protocol, runtime_checkable
from aiohttp import web

SendFn = Callable[[dict[str, Any]], Awaitable[None] | None]


@runtime_checkable
class CoreBackendInterface(Protocol):
    """Methods exposed by Person 1's MessagingCore."""

    def connect(self, user: str, send_fn: SendFn) -> Any: ...
    def disconnect(self, session: Any) -> None: ...
    async def submit(self, session: Any, msg: dict[str, Any]) -> dict[str, Any]: ...
    async def sync(self, session: Any, last_seq: int) -> list[dict[str, Any]]: ...
    def stats(self) -> dict[str, Any]: ...


class BaseProtocolAdapter(ABC):
    """Common interface for WebSocket and HTTP Long-Polling adapters."""

    @property
    @abstractmethod
    def protocol_name(self) -> str: ...

    @abstractmethod
    def register_routes(self, app: web.Application) -> None: ...

    @staticmethod
    async def verify_auth(core: Any, user: str, token: str | None) -> bool:
        """Check core.authenticate(user, token) if available; allow by default."""
        auth_fn = getattr(core, "authenticate", None)
        if not callable(auth_fn):
            return True
        result = auth_fn(user, token)
        return bool(await result) if hasattr(result, "__await__") else bool(result)
