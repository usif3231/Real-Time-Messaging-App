"""
JSON frame parser and schema validator for the CSEN 503 messaging protocol.

Agreed message schema:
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

import json

SUPPORTED_TYPES = {"hello", "msg", "ack", "sync"}


def parse_and_validate(raw_data: str) -> tuple[dict | None, str | None]:
    """
    Parse a raw JSON string and validate required fields for each frame type.

    Returns:
        (validated_frame_dict, None) on success, or (None, error_reason_str) on failure.
    """
    try:
        frame = json.loads(raw_data)
    except json.JSONDecodeError:
        return None, "Invalid JSON format"

    if not isinstance(frame, dict):
        return None, "Frame must be a JSON object"

    # Optional protocol version check
    if "v" in frame and frame["v"] is not None:
        if type(frame["v"]) is not int or frame["v"] != 1:
            return None, "Unsupported protocol version 'v' (expected 1)"

    # Optional sequence number & timestamp checks
    if "seq" in frame and frame["seq"] is not None:
        if type(frame["seq"]) is not int:
            return None, "'seq' must be an integer"

    if "ts" in frame and frame["ts"] is not None:
        if type(frame["ts"]) not in (int, float):
            return None, "'ts' must be a numeric timestamp"

    msg_type = frame.get("type")
    if msg_type not in SUPPORTED_TYPES:
        return None, f"Unsupported frame type: {msg_type}"

    if msg_type == "hello":
        if not isinstance(frame.get("user"), str) or not frame["user"].strip():
            return None, "hello frame requires a non-empty 'user' string"
        if "token" in frame and frame["token"] is not None:
            if not isinstance(frame["token"], str) or not frame["token"].strip():
                return None, "hello frame 'token' must be a non-empty string"

    elif msg_type == "msg":
        if not isinstance(frame.get("to"), str) or not frame["to"].strip():
            return None, "msg frame requires a non-empty 'to' recipient"

        body = frame.get("body") if "body" in frame else frame.get("text")
        if not isinstance(body, str) or not body.strip():
            return None, "msg frame requires non-empty 'body'"

        msg_id = frame.get("id") if "id" in frame else frame.get("msg_id")
        if msg_id is not None:
            if not isinstance(msg_id, str) or not msg_id.strip():
                return None, "msg frame 'id' must be a non-empty string"

    elif msg_type == "ack":
        msg_id = frame.get("id") if "id" in frame else frame.get("msg_id")
        if not isinstance(msg_id, str) or not msg_id.strip():
            return None, "ack frame requires non-empty 'id'"

    elif msg_type == "sync":
        if type(frame.get("last_seq")) is not int:
            return None, "sync frame requires integer 'last_seq'"

    return frame, None