# Client (Person 3)

A mobile-friendly web chat client in plain HTML, CSS and JavaScript. It runs in a phone browser on the same Wi-Fi network as the server laptop.

## Message format

Every message, on both protocols, is this JSON (defined in `docs/protocol.md`):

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

- `index.html`, `style.css`: the page and how it looks (username screen, status bar, contact bar, chat, send bar)
- `js/util.js`: unique ids, timestamps, building a message
- `js/chatlog.js`: one separate chat log per person, with unread counts, saved in `localStorage`
- `js/outbox.js`: my messages that are not confirmed yet, saved in `localStorage`
- `js/rtt.js`: measures round-trip time (send until ack) for the status bar and the report
- `js/connection.js`: opens the connection with the chosen protocol, sends `hello` and `sync`, reconnects automatically
- `js/http-socket.js`: the HTTP long-poll protocol, built to look like a WebSocket so `connection.js` treats both the same
- `js/mock-socket.js`: a fake in-page server for testing (`?mock=1`), for both protocols
- `js/app.js`: connects everything to the page, sends messages

## Two protocols

The drop-down in the top bar switches between them (the choice is remembered; `?protocol=http` also selects it). Switching reconnects at once and resets the round-trip statistics, so the two can be compared fairly.

| | WebSocket | HTTP long-poll |
| --- | --- | --- |
| Connection | One permanent connection to `ws://<host>/ws` | None; separate HTTP requests |
| Sending | A `msg` frame on the socket | `POST /send` with the `msg` as JSON; the reply is the `ack` |
| Receiving | The server pushes frames | `GET /poll?user=..&since=<seq>&timeout=20` is held open until a message arrives, then the client asks again |
| Missed messages | `sync` frame | `since` in the next `/poll` |

In `js/http-socket.js` the `since` value only moves forward when a chat `msg` arrives, never on an `ack`, for the same reason as above. The HTTP address is `http://<host>`, or `?http=http://<host>:<port>`.

## What happens when the connection drops

1. The status bar turns red and shows when the next try will happen. The wait doubles after each failed try (1, 2, 4, 8, then 10 seconds). It also tries at once when the phone's network returns or the screen wakes up.
2. A message sent while offline is saved in the outbox and shown faded as "waiting for connection".
3. When the connection opens again the client sends `hello`, resends everything still in the outbox, then sends `sync` with the highest `seq` it has received.
4. The server ignores any message `id` it already stored (and acks it again), so resending never creates a duplicate. The client also ignores any incoming message `id` it already shows.
5. Chats, the outbox and the last `seq` are saved in `localStorage`, so a page refresh loses nothing.

Only chat messages (`msg`) move the saved last `seq`. An `ack` carries the `seq` of my own message, and counting it could make the client skip a message that someone else sent me just before.

## Accounts and authentication

- On the real server, create an account with **Create account**, then log in with the same username and password on each device.
- The client stores the issued bearer token in local storage and sends it with WebSocket `hello` frames and HTTP long-poll requests.
- Tokens are held in server memory. If the server restarts, log in again when the client reports an expired session.
- Mock mode (`?mock=1`) skips account authentication.

## How to run

Without a server, using the fake server built into the page: open `client/index.html` in a browser with `?mock=1` on the end, for example

`index.html?mock=1&user=alice`

Leave out `&user=alice` to get the username screen. In mock mode two extra buttons appear in the top bar: "Go offline" / "Go online" (simulates the network dropping) and "Bob says hi" (a message arrives, even while offline). The fake server is meant for one user per browser tab.

Against the real server: open the page served by the server (for example `http://<laptop-address>:8080/`). The WebSocket endpoint defaults to `ws://<same-host>/ws`; the HTTP long-poll base defaults to the page origin. Optional `?server=...` and `?http=...` parameters override those defaults.

See `TESTING.md` for the test checklist and the near-vs-far Wi-Fi test.

## Still waiting on Person 2

- The real WebSocket address and path.
- How `hello` and `sync` carry the last seen `seq`. The client currently puts it in the `seq` field.
- Confirming the HTTP long-poll paths and reply shape (`/send`, `/poll`, `poll_res` with a `messages` list) against the real adapter. They match the protocol document, but have only been tested against the fake server.
