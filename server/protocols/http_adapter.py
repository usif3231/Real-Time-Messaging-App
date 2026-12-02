import asyncio
import json
from aiohttp import web
from server.protocols.validation import parse_and_validate


async def http_send_handler(request: web.Request) -> web.Response:
    """
    Receives a JSON message over standard HTTP POST /send.
    Useful when a client/network blocks WebSockets.
    """
    raw_body = await request.text()
    frame, err = parse_and_validate(raw_body)
    if err:
        return web.json_response({"type": "error", "reason": err}, status=400)

    if frame["type"] != "msg":
        return web.json_response(
            {"type": "error", "reason": "POST /send only accepts 'msg' frames"},
            status=400,
        )

    sender = frame.get("from", "").strip()
    if not sender:
        return web.json_response(
            {"type": "error", "reason": "HTTP 'msg' frame requires 'from' field"},
            status=400,
        )

    core = request.app["core"]
    await core.handle_message(
        sender=sender,
        recipient=frame["to"].strip(),
        text=frame["text"],
    )
    return web.json_response({"type": "send_ok"})


async def http_poll_handler(request: web.Request) -> web.Response:
    """
    HTTP Long-Polling endpoint: GET /poll?user=alice&last_seq=0&timeout=20
    Waits up to `timeout` seconds for new messages instead of making the
    client spam requests every 100ms.
    """
    user = request.query.get("user", "").strip()
    if not user:
        return web.json_response(
            {"type": "error", "reason": "Query parameter 'user' is required"},
            status=400,
        )

    try:
        last_seq = int(request.query.get("last_seq", "0"))
        timeout = float(request.query.get("timeout", "20"))
    except ValueError:
        return web.json_response(
            {"type": "error", "reason": "'last_seq' and 'timeout' must be numeric"},
            status=400,
        )

    core = request.app["core"]

    # Check if there are already unread messages waiting
    messages = await core.handle_sync(user, last_seq)
    if messages:
        return web.json_response({"type": "poll_res", "messages": messages})

    # Otherwise, wait until Core notifies us that a message arrived (or timeout)
    try:
        await asyncio.wait_for(core.wait_for_message(user), timeout=timeout)
        messages = await core.handle_sync(user, last_seq)
    except asyncio.TimeoutError:
        messages = []

    return web.json_response({"type": "poll_res", "messages": messages})