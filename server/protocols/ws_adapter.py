"""
WebSocket protocol adapter (Protocol 1) for real-time full-duplex messaging.
"""

import json
from aiohttp import web, WSMsgType
from server.protocols.base import BaseProtocolAdapter
from server.protocols.validation import parse_and_validate


async def send_error(ws: web.WebSocketResponse, reason: str) -> None:
    """Send a standardized JSON error frame to the connected WebSocket client."""
    await ws.send_str(json.dumps({"v": 1, "type": "error", "reason": reason}))


class WebSocketAdapter(BaseProtocolAdapter):
    """Full-duplex WebSocket adapter implementing BaseProtocolAdapter."""

    @property
    def protocol_name(self) -> str:
        return "websocket"

    def register_routes(self, app: web.Application) -> None:
        """Mount the /ws endpoint on the aiohttp application."""
        app.router.add_get("/ws", self.handle)

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        """Upgrade the HTTP connection to WebSocket and process JSON frames."""
        ws = web.WebSocketResponse()
        await ws.prepare(request)

        core = request.app["core"]
        query_token = request.query.get("token")
        current_user: str | None = None

        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    await send_error(ws, "Only text JSON frames are supported")
                    continue

                frame, err = parse_and_validate(msg.data)
                if err:
                    await send_error(ws, err)
                    continue

                msg_type = frame["type"]

                if msg_type == "hello":
                    candidate_user = frame["user"].strip()
                    token = frame.get("token") or query_token

                    if not await self.verify_auth(core, candidate_user, token):
                        await send_error(ws, "Authentication failed")
                        await ws.close(code=4001, message=b"Unauthorized")
                        break

                    current_user = candidate_user
                    await core.register_ws(current_user, ws)
                    await ws.send_str(
                        json.dumps({"v": 1, "type": "hello_ok", "user": current_user})
                    )

                elif not current_user:
                    await send_error(ws, "Must send 'hello' frame first")

                elif msg_type == "msg":
                    body = frame.get("body") if "body" in frame else frame["text"]
                    await core.handle_message(
                        sender=current_user,
                        recipient=frame["to"].strip(),
                        text=body,
                    )

                elif msg_type == "ack":
                    msg_id = frame.get("id") if "id" in frame else frame["msg_id"]
                    await core.handle_ack(current_user, msg_id.strip())

                elif msg_type == "sync":
                    missed = await core.handle_sync(current_user, frame["last_seq"])
                    await ws.send_str(
                        json.dumps({"v": 1, "type": "sync_res", "messages": missed})
                    )

        finally:
            if current_user:
                await core.unregister_ws(current_user, ws)

        return ws


_default_ws_adapter = WebSocketAdapter()
websocket_handler = _default_ws_adapter.handle