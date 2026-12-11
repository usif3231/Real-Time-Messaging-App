"""HTTP Long-Polling protocol adapter (Protocol 2) using Person 1's Core API."""

import asyncio
from typing import Any
from aiohttp import web
from server.protocols.base import BaseProtocolAdapter
from server.protocols.validation import make_error, normalize_msg, parse_and_validate

MAX_POLL_TIMEOUT = 60.0  # Upper bound so one /poll request cannot hang indefinitely


def _extract_token(request: web.Request, frame: dict[str, Any] | None = None) -> str | None:
    """Read an optional auth token from Bearer header, query string, or JSON body."""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:].strip()
    if request.query.get("token"):
        return request.query["token"].strip()
    if frame and isinstance(frame.get("token"), str):
        return frame["token"].strip()
    return None


class HTTPAdapter(BaseProtocolAdapter):
    """HTTP POST /send + GET /poll long-polling adapter."""

    @property
    def protocol_name(self) -> str:
        return "http-long-poll"

    def register_routes(self, app: web.Application) -> None:
        app.router.add_post("/send", self.handle_send)
        app.router.add_get("/poll", self.handle_poll)

    async def handle_send(self, request: web.Request) -> web.Response:
        """Accept a JSON 'msg' frame via POST /send and return core's 'ack' frame."""
        frame, err = parse_and_validate(await request.text())
        if err or frame is None:
            return web.json_response(make_error(err or "Invalid frame"), status=400)
        if frame["type"] != "msg":
            return web.json_response(make_error("POST /send only accepts 'msg' frames"), status=400)

        sender = frame["from"].strip() if isinstance(frame.get("from"), str) else ""
        if not sender:
            return web.json_response(make_error("HTTP 'msg' frame requires 'from' field"), status=400)

        core = request.app["core"]
        if not await self.verify_auth(core, sender, _extract_token(request, frame)):
            return web.json_response(make_error("Authentication failed"), status=401)

        normalized = normalize_msg(frame, sender)
        auth = request.app.get("auth")
        if auth is not None and not auth.user_exists(normalized["to"]):
            err_frame = make_error(f"User '{normalized['to']}' does not exist")
            err_frame["id"] = normalized["id"]
            return web.json_response(err_frame, status=404)

        # Short-lived session so core.submit() can store, route, and return an ack
        session = core.connect(sender, lambda _msg: None)
        try:
            ack = await core.submit(session, normalized)
        finally:
            core.disconnect(session)

        return web.json_response(ack)

    async def handle_poll(self, request: web.Request) -> web.Response:
        """Long-poll GET /poll?user=<name>&since=<seq>&timeout=<sec> (also accepts last_seq)."""
        user = request.query.get("user", "").strip()
        if not user:
            return web.json_response(make_error("Query parameter 'user' is required"), status=400)

        since_raw = request.query.get("since", request.query.get("last_seq", "0"))
        try:
            last_seq = int(since_raw)
            timeout = min(max(0.0, float(request.query.get("timeout", "20"))), MAX_POLL_TIMEOUT)
        except ValueError:
            return web.json_response(make_error("'since'/'last_seq' and 'timeout' must be numeric"), status=400)

        core = request.app["core"]
        if not await self.verify_auth(core, user, _extract_token(request)):
            return web.json_response(make_error("Authentication failed"), status=401)

        arrived = asyncio.Event()
        received: list[dict[str, Any]] = []

        def on_deliver(msg: dict[str, Any]) -> None:
            if msg.get("seq", 0) > last_seq:
                received.append(msg)
                arrived.set()

        # Connect before sync() so no message can slip in between checking and waiting
        session = core.connect(user, on_deliver)
        try:
            missed = await core.sync(session, last_seq)
            if missed:
                return web.json_response({"v": 1, "type": "poll_res", "messages": missed})

            if timeout > 0:
                try:
                    await asyncio.wait_for(arrived.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    pass

            # Sort by seq and drop any duplicate id
            seen: set[str] = set()
            messages = []
            for m in sorted(received, key=lambda x: x.get("seq", 0)):
                mid = m.get("id")
                if not isinstance(mid, str) or mid not in seen:
                    if isinstance(mid, str):
                        seen.add(mid)
                    messages.append(m)

            return web.json_response({"v": 1, "type": "poll_res", "messages": messages})
        finally:
            core.disconnect(session)


_default_http_adapter = HTTPAdapter()
http_send_handler = _default_http_adapter.handle_send
http_poll_handler = _default_http_adapter.handle_poll
