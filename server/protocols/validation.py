"""JSON frame parsing, validation, and normalization for the CSEN 503 protocol."""

import json
import time
import uuid
from typing import Any

SUPPORTED_TYPES = {"hello", "msg", "ack", "sync"}


def make_error(reason: str) -> dict[str, Any]:
    """Build a standard error frame (includes 'body' for Person 3's client and 'reason')."""
    return {
        "v": 1, "type": "error", "id": str(uuid.uuid4()),
        "from": "server", "to": None, "seq": 0, "ts": int(time.time()),
        "body": reason, "reason": reason,
    }


def get_hello_user(frame: dict[str, Any]) -> str | None:
    """Get username from a hello frame: Person 3 uses 'from', fallback 'user'."""
    raw = frame.get("from") if frame.get("from") is not None else frame.get("user")
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


def get_sync_seq(frame: dict[str, Any]) -> int | None:
    """Get sequence cursor from a sync frame: accepts 'seq' (Person 3) or 'last_seq'."""
    val = frame["last_seq"] if frame.get("last_seq") is not None else frame.get("seq")
    return val if type(val) is int else None


def normalize_msg(frame: dict[str, Any], sender: str) -> dict[str, Any]:
    """Build a standard 8-field msg dict for core.submit(), keeping frame['id'] intact."""
    raw_id = frame.get("id") if frame.get("id") is not None else frame.get("msg_id")
    msg_id = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else str(uuid.uuid4())
    body = frame["body"] if "body" in frame else frame["text"]
    return {
        "v": 1,
        "type": "msg",
        "id": msg_id,
        "from": sender,
        "to": frame["to"].strip(),
        "seq": frame["seq"] if type(frame.get("seq")) is int else 0,
        "ts": frame["ts"] if type(frame.get("ts")) in (int, float) else int(time.time()),
        "body": body,
    }


def parse_and_validate(raw_data: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse raw JSON and validate required fields. Returns (frame, None) or (None, error)."""
    try:
        frame = json.loads(raw_data)
    except json.JSONDecodeError:
        return None, "Invalid JSON format"

    if not isinstance(frame, dict):
        return None, "Frame must be a JSON object"

    if frame.get("v") is not None and (type(frame["v"]) is not int or frame["v"] != 1):
        return None, "Unsupported protocol version 'v' (expected 1)"
    if frame.get("seq") is not None and type(frame["seq"]) is not int:
        return None, "'seq' must be an integer"
    if frame.get("ts") is not None and type(frame["ts"]) not in (int, float):
        return None, "'ts' must be a numeric timestamp"

    msg_type = frame.get("type")
    if msg_type not in SUPPORTED_TYPES:
        return None, f"Unsupported frame type: {msg_type}"

    if msg_type == "hello":
        if not get_hello_user(frame):
            return None, "hello frame requires a non-empty 'from' (or 'user') string"
        if frame.get("token") is not None and (not isinstance(frame["token"], str) or not frame["token"].strip()):
            return None, "hello frame 'token' must be a non-empty string"

    elif msg_type == "msg":
        if not isinstance(frame.get("to"), str) or not frame["to"].strip():
            return None, "msg frame requires a non-empty 'to' recipient"
        body = frame.get("body") if "body" in frame else frame.get("text")
        if not isinstance(body, str) or not body.strip():
            return None, "msg frame requires non-empty 'body'"
        msg_id = frame.get("id") if "id" in frame else frame.get("msg_id")
        if msg_id is not None and (not isinstance(msg_id, str) or not msg_id.strip()):
            return None, "msg frame 'id' must be a non-empty string"

    elif msg_type == "ack":
        msg_id = frame.get("id") if "id" in frame else frame.get("msg_id")
        if not isinstance(msg_id, str) or not msg_id.strip():
            return None, "ack frame requires non-empty 'id'"

    elif msg_type == "sync":
        if get_sync_seq(frame) is None:
            return None, "sync frame requires integer 'seq' (or 'last_seq')"

    return frame, None
