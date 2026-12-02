# CSEN 503 Messaging Wire Protocol (Person 2)

## Transport Endpoints
- **WebSocket (Primary):** `ws://<host>:8080/ws` — Full-duplex persistent connection.
- **HTTP Send (Fallback):** `POST http://<host>:8080/send` — Sends a single JSON `msg` frame.
- **HTTP Long-Poll (Fallback):** `GET http://<host>:8080/poll?user=<username>&last_seq=<int>&timeout=<sec>` — Holds connection open until new messages arrive or `timeout` expires.

## JSON Frame Schema
| Frame Type | Direction | Required Fields | Purpose |
| :--- | :--- | :--- | :--- |
| `hello` | Client -> Server | `type`, `user` | Registers active user session on WebSocket |
| `hello_ok` | Server -> Client | `type`, `user` | Confirms session registration |
| `msg` | Client -> Server | `type`, `to`, `text` (`from` required on HTTP) | Sends a message to a recipient |
| `deliver` | Server -> Client | `type`, `message` (`seq`, `msg_id`, `from`, `to`, `text`) | Real-time push delivery over WebSocket |
| `ack` | Client -> Server | `type`, `msg_id` | Confirms message receipt |
| `sync` | Client -> Server | `type`, `last_seq` | Requests missed messages after reconnect |
| `sync_res` / `poll_res` | Server -> Client | `type`, `messages` (list) | Returns ordered missed/new messages |
| `error` | Server -> Client | `type`, `reason` | Reports malformed JSON, missing fields, or unauthenticated frames |