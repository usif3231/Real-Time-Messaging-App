import json
from aiohttp import web, WSMsgType
from server.protocols.validation import parse_and_validate


async def send_error(ws: web.WebSocketResponse, reason: str) -> None:
    await ws.send_str(json.dumps({"type": "error", "reason": reason}))


async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    core = request.app["core"]
    current_user = None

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
                current_user = frame["user"].strip()
                await core.register_ws(current_user, ws)
                await ws.send_str(json.dumps({"type": "hello_ok", "user": current_user}))

            elif not current_user:
                await send_error(ws, "Must send 'hello' frame first")

            elif msg_type == "msg":
                await core.handle_message(
                    sender=current_user,
                    recipient=frame["to"].strip(),
                    text=frame["text"],
                )

            elif msg_type == "ack":
                await core.handle_ack(current_user, frame["msg_id"].strip())

            elif msg_type == "sync":
                missed = await core.handle_sync(current_user, frame["last_seq"])
                await ws.send_str(json.dumps({"type": "sync_res", "messages": missed}))

    finally:
        if current_user:
            await core.unregister_ws(current_user, ws)

    return ws