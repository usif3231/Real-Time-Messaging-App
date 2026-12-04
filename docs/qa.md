# CSEN 503 Oral Defense Q&A (`docs/qa.md`)

Each team member contributes 5 likely TA oral-defense questions with concise, code-backed answers (target: ~30–60 seconds each).

---

## Person 1 — Server Core, Delivery Guarantees & UDP vs. TCP

### Q1. How does your server guarantee zero duplicate messages and zero message loss?
- **Answer:** Every message created by the client carries a unique UUID v4 `id` and stays in the client's outbox until acknowledged. In `server/core/core.py` (`MessagingCore.submit()`), we first check `self._store.has(msg_id)` before storing or routing: if the `id` already exists, we do **not** insert or re-deliver it and simply return an `ack` containing its original `seq`. If it is new, `MessageStore.append()` atomically assigns the next monotonic `seq` and persists it (in SQLite) before returning the `ack`. If a client disconnects mid-flight, it resends unacked outbox items (deduplicated safely by `id`) and calls `sync(last_seq)` to replay every missed message with `seq > last_seq` in ascending order.

### Q2. How do you ensure one slow or crashed client never blocks or crashes the other clients?
- **Answer:** Inside `server/core/core.py`, `MessagingCore.connect()` creates a dedicated `_SessionDispatcher` per active session—each with its own `asyncio.Queue` and background `_drain()` task. When `submit()` routes a message, it only calls `queue.put_nowait(msg)` and returns immediately without waiting for network I/O. If one recipient's socket hangs, only its own queue waits; if its `send_fn` raises an exception, `_drain()` catches it and invokes `self.disconnect(session)` to remove **only that single `session_id`** while all other clients (and even other devices logged in as the same user) stay online.

### Q3. Why do both WebSocket and HTTP Long-Polling share the exact same delivery guarantees without duplicated routing code?
- **Answer:** Because we separated wire translation from core messaging logic behind the 5-method `ServerCore` interface (`connect`, `disconnect`, `submit`, `sync`, `stats`) in `server/core/core.py`. Both `WebSocketAdapter` and `HTTPAdapter` simply parse/validate incoming JSON and call `core.submit()` or `core.sync()`. All deduplication, sequence assignment, persistence, multi-device routing, and metrics live in one place (`MessagingCore`), so switching protocols changes only how bytes move on the wire—not delivery semantics.

### Q4. How did your server scale from 1 to 50 concurrent clients, and why did WebSocket outperform HTTP Long-Polling?
- **Answer:** Using `server/core/scalability_bench.py` (which reuses Person 2's `bench/load/load_test.py` against the real `MessagingCore` + `SqliteMessageStore`), we scaled from 1 to 50 concurrent clients with **0 lost messages** and **0 leaked connections**. At 50 clients, WebSocket achieved **1,739 msg/s** (`13.87 ms` avg / `17.76 ms` p95) versus HTTP Long-Polling at **900 msg/s** (`48.37 ms` avg / `93.74 ms` p95)—nearly **2× throughput** and **3.5× lower average latency**. WebSocket keeps one persistent full-duplex TCP connection open per client, whereas HTTP incurs two full HTTP request/response cycles (`POST /send` + `GET /poll`) plus per-request session registration overhead for every message.

### Q5. What did your UDP vs. TCP benchmark show, and why did we use TCP for the chat application?
- **Answer:** In `bench/udp_tcp/` (`tcp_bench.py`, `udp_bench.py`, `compare.py`), we sent 300 identical 64-byte JSON payloads over TCP (`SOCK_STREAM` + `TCP_NODELAY`) and UDP (`SOCK_DGRAM`). On a clean link, UDP skipped TCP's **12.79 ms** 3-way handshake and had slightly lower average RTT (**0.089 ms** vs. **0.093 ms**) and higher throughput (**8,436** vs. **8,167 msg/s**). However, with **5% simulated Wi-Fi packet loss**, UDP silently dropped **4.33%** of messages (13/300) and effective throughput fell to **350 msg/s** due to receive timeouts. Since chat requires zero loss and strict ordering, TCP (backing both WebSocket and HTTP) is the right transport choice.

---

## Person 2 — Protocols, Network Setup & Load Testing
*(Person 2 to add 5 Q&As here.)*

---

## Person 3 — Mobile Web Client & Offline Reconnect
*(Person 3 to add 5 Q&As here.)*

---

## Person 4 — Storage, Accounts, Stats & Report
*(Person 4 to add 5 Q&As here.)*
