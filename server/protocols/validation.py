import json 
def parse_and_validate(raw_data: str) -> tuple[dict | None, str | None]:
    try:
        frame = json.loads(raw_data)
    except json.JSONDecodeError :
        return None, "Invalid JSON format"
    
    if not isinstance(frame, dict):
        return None, "Frame must be a JSON object"
    
    msg_type = frame.get("type")
    if msg_type not in {"hello", "msg","ack", "sync"}:
        return None, f"Unsupported frame type: {msg_type}"
    if msg_type == "hello":
        if not isinstance(frame.get("user"), str) or not frame["user"].strip():
            return None, "hello frame requires a non-empty 'user' string"

    elif msg_type == "msg":
        if not isinstance(frame.get("to"), str) or not frame["to"].strip():
            return None, "msg frame requires a non-empty 'to' recipient"
        if not isinstance(frame.get("text"), str) or not frame["text"].strip():
            return None, "msg frame requires non-empty 'text'"

    elif msg_type == "ack":
        if not isinstance(frame.get("msg_id"), str) or not frame["msg_id"].strip():
            return None, "ack frame requires 'msg_id'"

    elif msg_type == "sync":
        if type(frame.get("last_seq")) is not int:
            return None, "sync frame requires integer 'last_seq'"
    return frame, None