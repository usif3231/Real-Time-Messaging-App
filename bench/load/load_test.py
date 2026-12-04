"""
Load-testing and protocol comparison benchmark for CSEN 503.

Measures throughput (messages/sec), average latency (ms), and P95 latency (ms)
for both WebSocket (/ws) and HTTP Long-Polling (/send + /poll) adapters,
and appends results to bench/load/results.csv.
"""

import asyncio
import csv
import json
import os
import statistics
import time
import uuid
import aiohttp


async def run_ws_client(
    session: aiohttp.ClientSession,
    ws_url: str,
    client_id: int,
    messages_per_client: int,
    latencies_ms: list[float],
) -> int:
    """Connect one simulated WebSocket client and measure send-to-delivery latency."""
    user = f"load_ws_user_{client_id}"
    sent_count = 0

    async with session.ws_connect(ws_url) as ws:
        await ws.send_str(json.dumps({"v": 1, "type": "hello", "user": user}))
        hello_res = json.loads(await ws.receive_str())
        if hello_res.get("type") != "hello_ok":
            return 0

        for i in range(messages_per_client):
            t0 = time.perf_counter()
            await ws.send_str(
                json.dumps(
                    {
                        "v": 1,
                        "type": "msg",
                        "id": str(uuid.uuid4()),
                        "from": user,
                        "to": user,
                        "ts": int(time.time()),
                        "body": f"ws-bench-{client_id}-{i}",
                    }
                )
            )
            await ws.receive_str()
            t1 = time.perf_counter()
            latencies_ms.append((t1 - t0) * 1000.0)
            sent_count += 1

    return sent_count


async def run_http_client(
    session: aiohttp.ClientSession,
    base_url: str,
    client_id: int,
    messages_per_client: int,
    latencies_ms: list[float],
) -> int:
    """Simulate one HTTP client sending via POST /send and receiving via GET /poll."""
    user = f"load_http_user_{client_id}"
    send_url = f"{base_url}/send"
    poll_url = f"{base_url}/poll"
    sent_count = 0
    last_seq = 0

    for i in range(messages_per_client):
        t0 = time.perf_counter()
        async with session.post(
            send_url,
            json={
                "v": 1,
                "type": "msg",
                "id": str(uuid.uuid4()),
                "from": user,
                "to": user,
                "ts": int(time.time()),
                "body": f"http-bench-{client_id}-{i}",
            },
        ) as resp:
            if resp.status != 200:
                continue

        async with session.get(
            poll_url, params={"user": user, "last_seq": last_seq, "timeout": 5}
        ) as poll_resp:
            if poll_resp.status == 200:
                data = await poll_resp.json()
                msgs = data.get("messages", [])
                if msgs and isinstance(msgs[-1], dict) and "seq" in msgs[-1]:
                    last_seq = msgs[-1]["seq"]
                else:
                    last_seq += len(msgs)
                t1 = time.perf_counter()
                latencies_ms.append((t1 - t0) * 1000.0)
                sent_count += 1

    return sent_count


async def run_benchmark(
    base_url: str = "http://127.0.0.1:8080",
    num_clients: int = 20,
    messages_per_client: int = 10,
    output_csv: str = "bench/load/results.csv",
    protocol: str = "ws",
) -> dict:
    """
    Run N concurrent simulated clients using either 'ws' or 'http'
    and append latency/throughput metrics to CSV.
    """
    protocol = protocol.lower()
    if protocol not in {"ws", "http"}:
        raise ValueError("protocol must be 'ws' or 'http'")

    ws_url = base_url.replace("http://", "ws://").replace("https://", "wss://") + "/ws"
    latencies_ms: list[float] = []

    start_time = time.perf_counter()
    async with aiohttp.ClientSession() as session:
        if protocol == "ws":
            tasks = [
                run_ws_client(session, ws_url, cid, messages_per_client, latencies_ms)
                for cid in range(num_clients)
            ]
        else:
            tasks = [
                run_http_client(session, base_url, cid, messages_per_client, latencies_ms)
                for cid in range(num_clients)
            ]
        counts = await asyncio.gather(*tasks)
    total_time_s = max(time.perf_counter() - start_time, 1e-6)

    total_messages = sum(counts)
    throughput = total_messages / total_time_s
    avg_ms = statistics.mean(latencies_ms) if latencies_ms else 0.0
    p95_ms = (
        sorted(latencies_ms)[int(0.95 * (len(latencies_ms) - 1))]
        if latencies_ms
        else 0.0
    )

    os.makedirs(os.path.dirname(output_csv), exist_ok=True)
    file_exists = os.path.exists(output_csv)
    with open(output_csv, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(
                [
                    "protocol",
                    "clients",
                    "msgs_per_client",
                    "total_msgs",
                    "throughput_msg_s",
                    "avg_ms",
                    "p95_ms",
                ]
            )
        writer.writerow(
            [
                protocol,
                num_clients,
                messages_per_client,
                total_messages,
                round(throughput, 2),
                round(avg_ms, 2),
                round(p95_ms, 2),
            ]
        )

    return {
        "protocol": protocol,
        "total_messages": total_messages,
        "throughput_msg_s": round(throughput, 2),
        "avg_ms": round(avg_ms, 2),
        "p95_ms": round(p95_ms, 2),
    }


async def compare_protocols(
    base_url: str = "http://127.0.0.1:8080",
    num_clients: int = 20,
    messages_per_client: int = 10,
    output_csv: str = "bench/load/results.csv",
) -> dict[str, dict]:
    """Run both WebSocket and HTTP benchmarks back-to-back for the PDF report."""
    ws_metrics = await run_benchmark(
        base_url, num_clients, messages_per_client, output_csv, protocol="ws"
    )
    http_metrics = await run_benchmark(
        base_url, num_clients, messages_per_client, output_csv, protocol="http"
    )
    return {"ws": ws_metrics, "http": http_metrics}