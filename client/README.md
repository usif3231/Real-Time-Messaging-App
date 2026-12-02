# Client (Person 3)

A mobile-friendly web chat client in plain HTML, CSS and JavaScript. It runs in a phone browser on the same Wi-Fi network as the server laptop.

## Message format

Every message, on both protocols, is this JSON (defined in `server/core/Message.java`):

```json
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
```

| Field | Meaning |
| --- | --- |
| `v` | Protocol version, always `1` |
| `type` | `hello`, `msg`, `ack`, `sync` or `error` |
| `id` | UUID created by the client for each message, used by the server to ignore repeats |
| `from`, `to` | Sender and recipient usernames (`to` is empty on acks) |
| `seq` | Number assigned by the server; the client sends `0` |
| `ts` | Unix time in seconds |
| `body` | Chat text, or the reason for an `error` |

## Message types

| Type | Direction | Meaning |
| --- | --- | --- |
| `hello` | client to server | "I am this user; the last `seq` I saw is N" |
| `msg` | both ways | A chat message. The client sets `id`; the server sets `seq` |
| `ack` | server to client | "Message `id` is stored as `seq`" |
| `sync` | client to server | "Replay everything after this `seq`" |
| `error` | server to client | Bad input, with a reason in `body` |

How `hello` and `sync` carry the last seen `seq` is defined with Person 2's protocol adapters; this file will be updated when that is fixed.

## Delivery rules the client follows

1. Create a unique `id` for every message and keep it in an outbox until its `ack` arrives.
2. After any disconnect, resend the unacked messages, then ask the server to replay what was missed.
3. Remember the last `seq` seen and store it in `localStorage`.
4. Ignore any incoming message whose `id` or `seq` is already shown, so nothing appears twice.

## Files

Built:

- `index.html`, `style.css`: the page and how it looks
- `js/util.js`: unique ids, timestamps, building a message
- `js/chatlog.js`: one separate chat log per person, with unread counts
- `js/connection.js`: opens the WebSocket, sends `hello`, sends and receives
- `js/mock-socket.js`: a fake in-page server for testing (`?mock=1`)
- `js/app.js`: draws the contact bar and open chat, sends messages

Planned:

- `js/outbox.js`: unacked messages saved in `localStorage` and resent
- Reconnect with backoff, connection banner and round-trip-time readout (in `connection.js` and `app.js`)

## How to run

To be written once the server's protocol adapters exist.
