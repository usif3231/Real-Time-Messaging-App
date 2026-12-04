# CSEN 503 Messaging Wire Protocol (Person 2)

## Transport Endpoints
- **Static Web Client:** `GET /`, `GET /index.html`, `GET /style.css`, `GET /js/*` — Serves Person 3's mobile client.
- **WebSocket (Primary):** `ws://<host>:8080/ws` — Full-duplex persistent connection.
- **HTTP Send (Fallback):** `POST http://<host>:8080/send` — Submits a JSON `msg` frame and returns the server's `ack` frame.
- **HTTP Long-Poll (Fallback):** `GET http://<host>:8080/poll?user=<name>&since=<int>&timeout=<sec>` — Waits for messages with `seq > since` (`last_seq` is also accepted as an alias for `since`).

## Agreed JSON Envelope (Work Split Section 2)
```json
{"v": 1, "type": "msg", "id": "9f1c2e7a-4b1d-4c8e-9a3f-2d7e5b6c1a40", "from": "alice", "to": "bob", "seq": 42, "ts": 1764000000, "body": "hi"}
```

| Field | Meaning |
| :--- | :--- |
| `v` | Protocol version (`1`) |
| `type` | `hello`, `hello_ok`, `msg`, `ack`, `sync`, `poll_res`, or `error` |
| `id` | Client UUID v4 (preserved end-to-end for core deduplication and ack matching) |
| `from`, `to` | Sender and recipient usernames (`to` is `null` on control frames) |
| `seq` | Server-assigned monotonic sequence number (`0` when sent by client; last seen seq on `hello`/`sync`) |
| `ts` | Unix timestamp in seconds |
| `body` | Message text, or error description on `error` frames |

## Frame Types & JSON Examples

| Type | Direction | Key Fields | Purpose |
| :--- | :--- | :--- | :--- |
| `hello` | Client -> Server | `from` (or `user`), optional `seq`, `token` | Registers active WS session via `core.connect()` |
| `hello_ok` | Server -> Client | `to`, `user` | Confirms WS registration |
| `msg` | Both ways | `id`, `from`, `to`, `seq`, `ts`, `body` | Sends a chat message (`core.submit`) or delivers/replays one to a recipient |
| `ack` | Server -> Client | `id`, `seq` | Confirms message `id` was stored with sequence `seq` (on WS and `POST /send`) |
| `sync` | Client -> Server | `seq` (or `last_seq`) | Replays missed messages via `core.sync()` as individual `msg` frames |
| `poll_res` | Server -> Client | `messages` (list of `msg` frames) | Response from `GET /poll` |
| `error` | Server -> Client | `body` (and `reason`) | Invalid JSON, missing fields, auth error, or frame sent before `hello` |

```json
// Client -> Server: hello
{"v": 1, "type": "hello", "id": "uuid-1", "from": "alice", "to": null, "seq": 0, "ts": 1764000000, "body": ""}

// Server -> Client: hello_ok
{"v": 1, "type": "hello_ok", "id": "uuid-1", "from": "server", "to": "alice", "seq": 0, "ts": 1764000000, "body": "", "user": "alice"}

// Client -> Server: msg (WS or POST /send)
{"v": 1, "type": "msg", "id": "uuid-2", "from": "alice", "to": "bob", "seq": 0, "ts": 1764000000, "body": "hi"}

// Server -> Sender: ack (WS and POST /send response)
{"v": 1, "type": "ack", "id": "uuid-2", "from": "server", "to": null, "seq": 42, "ts": 1764000001, "body": ""}

// Client -> Server: sync (server pushes each missed msg frame directly)
{"v": 1, "type": "sync", "id": "uuid-3", "from": "bob", "to": null, "seq": 40, "ts": 1764000005, "body": ""}

// Server -> Client: poll_res (GET /poll?user=bob&since=40&timeout=20)
{"v": 1, "type": "poll_res", "messages": [{"v": 1, "type": "msg", "id": "uuid-2", "from": "alice", "to": "bob", "seq": 42, "ts": 1764000000, "body": "hi"}]}

// Server -> Client: error
{"v": 1, "type": "error", "id": "uuid-4", "from": "server", "to": null, "seq": 0, "ts": 1764000006, "body": "msg frame requires non-empty 'body'", "reason": "msg frame requires non-empty 'body'"}
```

## Core API Contract (Work Split Section 4)
```python
session = core.connect(user, send_fn)
core.disconnect(session)
ack = await core.submit(session, frame)
missed = await core.sync(session, last_seq)
stats = core.stats()
```
