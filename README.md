# CSEN 503 — Real-Time Client-Server Messaging System

A real-time, multi-device mobile messaging application built for **CSEN 503 (Computer Networks, Winter 2026)**. One laptop runs a Python `aiohttp` + SQLite server, and each team member's phone connects as a mobile web client over the same local Wi-Fi network.

> **3-Page Design & Evaluation Report PDF:** [`docs/report.pdf`](docs/report.pdf)

---

## 1. Team Members & Ownership

| Member | Owned Paths | Responsibilities |
| :--- | :--- | :--- |
| **Youssef Mohamed** | `server/core/`, `bench/udp_tcp/` | Core engine, delivery guarantees, scalability benchmark, UDP vs. TCP comparison |
| **Ismail Mashaly** | `server/protocols/`, `server/net/`, `server/main.py`, `bench/load/`, `docs/protocol.md` | WebSocket & HTTP Long-Poll adapters, AuthManager, LAN/QR setup, load testing |
| **Belal Nader** | `client/` | Mobile web UI, login/register screen, offline outbox & reconnect sync, protocol switcher |
| **Ahmed Wessam** | `server/storage/`, `server/metrics/`, `tests/test_storage_metrics.py`, `docs/report.pdf` | SQLite persistence, salted accounts, live `/stats` dashboard, demo checklist & 3-page PDF report |

---

## 2. System Architecture & 3 Agreed Interfaces

```text
+----------------+ JSON Envelope +------------------+  Core API  +----------------+ MessageStore +----------------+
| Mobile Client  | <===========> | Protocol Adapter | <========> | Messaging Core | <==========> | SQLite Storage |
|   (client/)    | WS/HTTP Poll  | server/protocols | conn/sync  |  server/core/  | append/since | server/storage |
| UI, outbox,rtt |               | WS,HTTP,Auth,QR  | subm/stats | dedupe,seq,Q   | has, users   | msgs & auth    |
+----------------+               +------------------+            +-------+--------+              +----------------+
                                                                         | core.stats()
                                                                         v
                                                                 +----------------+
                                                                 | Live /stats UI |
                                                                 | server/metrics |
                                                                 +----------------+
```

- **Interface 1 — Shared JSON Envelope (`docs/protocol.md`):**
  ```json
  {"v": 1, "type": "msg", "id": "<uuid-v4>", "from": "alice", "to": "bob", "seq": 42, "ts": 1764000000, "body": "hi"}
  ```
- **Interface 2 — Core API (`server/core/core.py` — `ServerCore`):**
  `connect(user, send_fn) -> Session`, `disconnect(session)`, `await submit(session, msg) -> ack`, `await sync(session, last_seq) -> list[dict]`, `stats() -> dict`.
- **Interface 3 — Store API (`server/core/store.py` — `MessageStore`):**
  `append(msg) -> int`, `since(user, seq) -> list[dict]`, `has(msg_id) -> bool`.

---

## 3. Quick Start — Connect a Phone in 3 Steps

1. **Allow TCP port `8080` in Windows Firewall (first time only, Admin PowerShell):**
   ```powershell
   netsh advfirewall firewall add rule name="CSEN503 Chat 8080" dir=in action=allow protocol=TCP localport=8080
   ```
2. **Start the server on the laptop** (same Wi-Fi or phone hotspot):
   ```bash
   pip install -r requirements.txt
   python -m server.main --host 0.0.0.0 --port 8080 --db chat.db
   ```
   - Prints the laptop's LAN URL (`http://<laptop-ip>:8080/`) and a scannable ASCII **QR code**.
   - Open `http://127.0.0.1:8080/stats` on the laptop for the live auto-refreshing metrics dashboard.
3. **Join from each phone:**
   - Scan the QR code, register or log in, start a chat, and switch between **WebSocket** and **HTTP Long-Poll** anytime in the top bar.

---

## 4. Repository Structure

```text
Real-Time-Messaging-App/
├── server/
│   ├── main.py                    # Unified entrypoint wiring SQLite, Core, WS/HTTP, Auth, Stats & QR
│   ├── core/                      # Youssef Mohamed — MessagingCore, InMemoryStore, scalability_bench, 12/12 tests
│   ├── protocols/                 # Ismail Mashaly — WebSocket (/ws), HTTP (/send, /poll), AuthManager, validation
│   ├── net/                       # Ismail Mashaly — 0.0.0.0 bind, LAN IP detection, QR printing & static hosting
│   ├── storage/                   # Ahmed Wessam — SqliteMessageStore (WAL mode) & salted UserStore
│   └── metrics/                   # Ahmed Wessam — Thread-safe rolling metrics & live /stats dashboard
├── client/                        # Belal Nader — Mobile-first HTML/CSS/JS client (login, outbox, sync, WS/HTTP switch)
├── bench/
│   ├── load/load_test.py          # Ismail Mashaly — N-client WS vs. HTTP load generator & CSV exporter
│   └── udp_tcp/                   # Youssef Mohamed — Extra Feature 2: raw TCP vs. UDP benchmark, CSV & SVG chart
├── tests/
│   ├── test_person2.py            # 8/8 protocol, HTTP/WS, auth, static serving & load tests
│   └── test_storage_metrics.py    # 10/10 SQLite, UserStore, Metrics & live /stats integration tests
├── docs/
│   ├── report.pdf                 # Final 3-page bullet-point design & evaluation report (print copy for TA)
│   ├── protocol.md                # Full wire protocol specification & JSON frame examples
│   ├── scalability_results.csv    # Measured 1 -> 50 client scalability results
│   ├── scalability_chart.svg      # Scalability throughput & latency chart
│   ├── test-checklist.pdf         # Demo run-of-show (0:00 -> 4:15) & rehearsal clock
│   └── qa.pdf                     # Oral defense Q&A prep
├── requirements.txt               # Minimal runtime dependencies (aiohttp, qrcode)
└── README.md                      # Repository overview & quick-start guide
```

---

## 5. Performance Evaluation Summary

### Scalability & Protocol Comparison (1 to 50 Clients, Real Core + SQLite)
| Clients | WS Throughput | WS Avg / p95 RTT | HTTP Throughput | HTTP Avg / p95 RTT | Lost / Leaked |
| :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | 1,303.48 msg/s | 0.36 / 0.36 ms | 765.73 msg/s | 1.25 / 1.14 ms | 0 / 0 |
| 5 | 1,907.58 msg/s | 1.59 / 1.71 ms | 939.95 msg/s | 5.02 / 8.63 ms | 0 / 0 |
| 10 | 1,833.13 msg/s | 3.23 / 3.57 ms | 854.00 msg/s | 11.05 / 15.64 ms | 0 / 0 |
| 25 | 1,862.97 msg/s | 7.74 / 8.54 ms | 919.28 msg/s | 25.00 / 35.72 ms | 0 / 0 |
| **50** | **1,739.32 msg/s** | **13.87 / 17.76 ms** | **900.07 msg/s** | **48.37 / 93.74 ms** | **0 / 0** |

### Extra Feature 2 — UDP vs. TCP Comparison (300 Messages, 64-Byte Payload)
| Transport | Recv / Sent | Packet Loss | Handshake | Avg RTT | p95 RTT | Throughput |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **TCP (`SOCK_STREAM`)** | 300 / 300 | 0.00% | 12.785 ms | 0.093 ms | 0.132 ms | 8,167.18 msg/s |
| **UDP (Clean LAN)** | 300 / 300 | 0.00% | 0.000 ms | 0.089 ms | 0.144 ms | 8,435.92 msg/s |
| **UDP (5% Simulated Loss)** | 287 / 300 | **4.33% (13)** | 0.000 ms | 0.094 ms | 0.151 ms | **349.89 msg/s** |

---

## 6. Running Automated Tests & Benchmarks (30/30 Suites)

```bash
python -B -m server.core.test_core           # 12/12 suites (Core, dedupe, ordering, backpressure)
python -B -m tests.test_person2              # 8/8 suites (WebSocket, HTTP Long-Poll, Auth, static files)
python -B -m tests.test_storage_metrics      # 10/10 suites (SQLite WAL, salted UserStore, Metrics, /stats)

python -B -m bench.udp_tcp.compare --count 300
python -B -m server.core.scalability_bench
python -B -m bench.load.load_test --clients 10 --messages 10 --csv load_results.csv
```
