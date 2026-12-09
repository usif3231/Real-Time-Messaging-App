# Person 1 Report Bullets (Transport, Scalability & UDP vs. TCP)

> Ready to paste into the team's 3-page bullet-point PDF report (11–12 pt, single-spaced).

---

## Transport Layer & Delivery Guarantees (`server/core/`)

- **Protocol-agnostic core engine (`MessagingCore`):** Both application-layer adapters (WebSocket and HTTP Long-Polling) call the same 5-method Core API (`connect`, `disconnect`, `submit`, `sync`, `stats`) against a pluggable `MessageStore` (`InMemoryStore` for tests, Person 4's `SqliteMessageStore` in production).
- **No message duplication (idempotent `submit`):** Every client attaches a UUID v4 `id`; before storing or routing, `MessagingCore.submit()` checks `store.has(id)`. Re-sent messages (e.g., after an offline retry) skip storage and recipient delivery and simply return the original `ack` with the original `seq`.
- **No message loss & strict ordering (`seq` + `sync`):** `MessageStore.append()` assigns a strictly monotonic global sequence number (`seq`) under a lock and persists the message before acknowledging the sender. On reconnect, `core.sync(session, last_seq)` replays all messages involving that user with `seq > last_seq` in ascending `seq` order.
- **Non-blocking, fault-isolated multi-client delivery (`_SessionDispatcher`):** Each active session has its own `asyncio.Queue` and background drain task. A slow, stalled, or dead recipient socket never blocks the sender or other clients, while per-session FIFO draining preserves message order.
- **Graceful single-socket close (`disconnect`):** When one client closes a tab or loses Wi-Fi (or a send raises an exception), `disconnect(session)` cancels and removes only that `session_id` (supporting multiple devices per username) while all other connections continue uninterrupted.
- **Automated verification (`server/core/test_core.py`):** 12/12 unit test suites pass, covering deduplication, monotonic ordering, offline reconnect replay, slow/failing client isolation, bounded-queue backpressure, graceful single-session disconnect, multi-device mirroring, input normalization, store immutability, and live metrics.

---

## Performance Evaluation: Scalability (1 to 50 Concurrent Clients)

- **Method (`server/core/scalability_bench.py`):** Reused Person 2's `bench/load/load_test.py` against the full integrated backend (`MessagingCore` + `SqliteMessageStore` + WebSocket & HTTP adapters + `/stats`), sweeping **1, 5, 10, 25, and 50** concurrent clients (10 messages/client, fresh DB per step). Full CSV in `docs/scalability_results.csv` and chart in `docs/scalability_chart.svg`.

| Clients | WS Throughput | WS Avg RTT | WS p95 RTT | HTTP Throughput | HTTP Avg RTT | HTTP p95 RTT | Leaked Conns |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 1,303.48 msg/s | 0.36 ms | 0.36 ms | 765.73 msg/s | 1.25 ms | 1.14 ms | 0 |
| 5 | 1,907.58 msg/s | 1.59 ms | 1.71 ms | 939.95 msg/s | 5.02 ms | 8.63 ms | 0 |
| 10 | 1,833.13 msg/s | 3.23 ms | 3.57 ms | 854.00 msg/s | 11.05 ms | 15.64 ms | 0 |
| 25 | 1,862.97 msg/s | 7.74 ms | 8.54 ms | 919.28 msg/s | 25.00 ms | 35.72 ms | 0 |
| 50 | 1,739.32 msg/s | 13.87 ms | 17.76 ms | 900.07 msg/s | 48.37 ms | 93.74 ms | 0 |

- **Takeaways:**
  - `MessagingCore` scaled smoothly from 1 to 50 concurrent clients with **0 dropped messages** and **0 leaked connections** after teardown.
  - At **50 concurrent clients**, WebSocket sustained **1.93× higher throughput** (1,739 vs. 900 msg/s), **3.49× lower average latency** (13.87 vs. 48.37 ms), and **5.28× lower p95 tail latency** (17.76 vs. 93.74 ms) than HTTP Long-Polling because WebSocket reuses one persistent full-duplex TCP stream instead of issuing two HTTP requests (`POST /send` + `GET /poll`) per message.

---

## Extra Feature 2: UDP vs. TCP Performance Comparison (`bench/udp_tcp/`)

- **Design:** Two standalone Python socket benchmarks (`tcp_bench.py` using `SOCK_STREAM` with `TCP_NODELAY` + newline framing; `udp_bench.py` using `SOCK_DGRAM` with optional simulated wireless packet drop) send the same 300 JSON chat payloads (64-byte body) and record handshake time, RTT (`avg`/`p50`/`p95`), packet loss, out-of-order count, and throughput (`bench/udp_tcp/compare.py`, `results.csv`, `comparison_chart.svg`).

| Transport | Sent / Recv | Loss | Out-of-Order | Handshake | Avg RTT | p95 RTT | Throughput |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **TCP** | 300 / 300 | 0.00% | 0 | 12.785 ms | 0.093 ms | 0.132 ms | 8,167.18 msg/s |
| **UDP (clean LAN)** | 300 / 300 | 0.00% | 0 | 0.000 ms | 0.089 ms | 0.144 ms | 8,435.92 msg/s |
| **UDP (5% loss)** | 300 / 287 | 4.33% (13 lost) | 0 | 0.000 ms | 0.094 ms | 0.151 ms | 349.89 msg/s |

- **Takeaways:**
  - On a clean loopback/LAN link, **UDP avoids TCP's 3-way handshake** (0.00 ms vs. 12.79 ms) and is slightly faster (~4% lower avg RTT, ~3.3% higher throughput) due to lighter headers and no connection state.
  - Under **5% simulated Wi-Fi packet loss**, UDP silently loses **4.33% of messages** (13/300 dropped) and effective throughput collapses by **~96%** (to 349.89 msg/s) because waiting for missing replies hits socket timeouts.
  - **Architectural conclusion:** Real-time text messaging requires guaranteed delivery and ordering (zero loss), justifying **TCP** (under WebSocket and HTTP) for our chat app, whereas raw UDP is better suited to loss-tolerant media like voice/video or gaming telemetry.
