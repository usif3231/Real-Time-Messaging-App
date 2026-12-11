"""WebSocket protocol adapter (Protocol 1) using Person 1's Core API."""

import asyncio
import json
import time
import uuid
from typing import Any
from aiohttp import web, WSMsgType
from server.protocols.base import BaseProtocolAdapter
from server.protocols.validation import (
    get_hello_user,
    get_sync_seq,
    make_error,
    normalize_msg,
    parse_and_validate,
)


class WebSocketAdapter(BaseProtocolAdapter):
    """Full-duplex WebSocket adapter mounted at GET /ws."""

    @property
    def protocol_name(self) -> str:
        return "websocket"

    def register_routes(self, app: web.Application) -> None:
        app.router.add_get("/ws", self.handle)

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse()
        await ws.prepare(request)

        core = request.app["core"]
        query_token = request.query.get("token")
        user: str | None = None
        session: Any = None
        send_lock = asyncio.Lock()

        # Callback passed to core.connect() so core can push messages to this socket
        async def send_json(payload: dict[str, Any]) -> None:
            async with send_lock:
                if ws.closed:
                    raise ConnectionError("WebSocket is closed")
                await ws.send_str(json.dumps(payload))

        try:
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break
                if msg.type != WSMsgType.TEXT:
                    await send_json(make_error("Only text JSON frames are supported"))
                    continue

                frame, err = parse_and_validate(msg.data)
                if err or frame is None:
                    await send_json(make_error(err or "Invalid frame"))
                    continue

                msg_type = frame["type"]

                if msg_type == "hello":
                    candidate = get_hello_user(frame)
                    token = frame.get("token") or query_token
                    if not candidate or not await self.verify_auth(core, candidate, token):
                        await send_json(make_error("Authentication failed"))
                        await ws.close(code=4001, message=b"Unauthorized")
                        break

                    if session is not None:
                        core.disconnect(session)
                    user = candidate
                    session = core.connect(user, send_json)
                    await send_json({
                        "v": 1, "type": "hello_ok", "id": frame.get("id") or str(uuid.uuid4()),
                        "from": "server", "to": user, "seq": 0, "ts": int(time.time()),
                        "body": "", "user": user, "db_id": getattr(core, "db_id", None),
                    })

                elif session is None or user is None:
                    await send_json(make_error("Must send 'hello' frame first"))

                elif msg_type == "msg":
                    normalized = normalize_msg(frame, user)
                    auth = request.app.get("auth")
                    if auth is not None and not auth.user_exists(normalized["to"]):
                        err_frame = make_error(f"User '{normalized['to']}' does not exist")
                        err_frame["id"] = normalized["id"]
                        await send_json(err_frame)
                        continue
                    ack = await core.submit(session, normalized)
                    await send_json(ack)

                elif msg_type == "sync":
                    # core.sync() pushes each missed "type": "msg" frame directly via send_json
                    await core.sync(session, get_sync_seq(frame))

        except ConnectionError:
            # Abrupt disconnect (e.g., phone lost Wi-Fi mid-send); clean up in finally
            pass
        finally:
            if session is not None:
                core.disconnect(session)

        return ws


_default_ws_adapter = WebSocketAdapter()
websocket_handler = _default_ws_adapter.handle
