"""
HTTP Long-Polling protocol adapter (Protocol 2) for environments where
WebSockets are unavailable or for side-by-side protocol benchmarking.
"""

import asyncio
from aiohttp import web
from server.protocols.base import BaseProtocolAdapter
from server.protocols.validation import parse_and_validate


def _extract_token(request: web.Request, frame: dict | None = None) -> str | None:
    """Extract an auth token from Authorization header, query string, or JSON body."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:].strip()
    if request.query.get("token"):
        return request.query.get("token").strip()
    if frame and isinstance(frame.get("token"), str):
        return frame["token"].strip()
    return None


class HTTPAdapter(BaseProtocolAdapter):
    """HTTP POST + Long-Polling adapter implementing BaseProtocolAdapter."""

    @property
    def protocol_name(self) -> str:
        return "http-long-poll"

    def register_routes(self, app: web.Application) -> None:
        """Mount the /send and /poll endpoints on the aiohttp application."""
        app.router.add_post("/send", self.handle_send)
        app.router.add_get("/poll", self.handle_poll)

    async def handle_send(self, request: web.Request) -> web.Response:
        """Receive and route a JSON 'msg' frame over HTTP POST /send."""
        raw_body = await request.text()
        frame, err = parse_and_validate(raw_body)
        if err:
            return web.json_response({"v": 1, "type": "error", "reason": err}, status=400)

        if frame["type"] != "msg":
            return web.json_response(
                {"v": 1, "type": "error", "reason": "POST /send only accepts 'msg' frames"},
                status=400,
            )

        sender = frame.get("from", "").strip()
        if not sender:
            return web.json_response(
                {"v": 1, "type": "error", "reason": "HTTP 'msg' frame requires 'from' field"},
                status=400,
            )

        core = request.app["core"]
        token = _extract_token(request, frame)
        if not await self.verify_auth(core, sender, token):
            return web.json_response(
                {"v": 1, "type": "error", "reason": "Authentication failed"}, status=401
            )

        body = frame.get("body") if "body" in frame else frame["text"]
        await core.handle_message(
            sender=sender,
            recipient=frame["to"].strip(),
            text=body,
        )
        return web.json_response({"v": 1, "type": "send_ok"})

    async def handle_poll(self, request: web.Request) -> web.Response:
        """
        HTTP Long-Polling endpoint: GET /poll?user=alice&last_seq=0&timeout=20
        Returns immediately if unread messages exist; otherwise waits up to `timeout` seconds.
        """
        user = request.query.get("user", "").strip()
        if not user:
            return web.json_response(
                {"v": 1, "type": "error", "reason": "Query parameter 'user' is required"},
                status=400,
            )

        try:
            last_seq = int(request.query.get("last_seq", "0"))
            timeout = float(request.query.get("timeout", "20"))
        except ValueError:
            return web.json_response(
                {"v": 1, "type": "error", "reason": "'last_seq' and 'timeout' must be numeric"},
                status=400,
            )

        core = request.app["core"]
        token = _extract_token(request)
        if not await self.verify_auth(core, user, token):
            return web.json_response(
                {"v": 1, "type": "error", "reason": "Authentication failed"}, status=401
            )

        messages = await core.handle_sync(user, last_seq)
        if messages:
            return web.json_response({"v": 1, "type": "poll_res", "messages": messages})

        try:
            await asyncio.wait_for(core.wait_for_message(user), timeout=timeout)
            messages = await core.handle_sync(user, last_seq)
        except asyncio.TimeoutError:
            messages = []

        return web.json_response({"v": 1, "type": "poll_res", "messages": messages})


_default_http_adapter = HTTPAdapter()
http_send_handler = _default_http_adapter.handle_send
http_poll_handler = _default_http_adapter.handle_poll