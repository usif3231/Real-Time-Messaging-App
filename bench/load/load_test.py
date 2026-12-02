import asyncio
import csv
import json
import os
import statistics
import time
import aiohttp


async def run_ws_client(
    session: aiohttp.ClientSession,
    ws_url: str,
    client_id: int,
    messages_per_client: int,
    latencies_ms: list[float],
) -> int:
    """Connects one simulated WebSocket client and measures send-to-ack latency."""
    user = f"load_user_{client_id}"
    sent_count = 0

    async with session.ws_connect(ws_url) as ws:
        await ws.send_str(json.dumps({"type": "hello", "user": user}))
        hello_res = json.loads(await ws.receive_str())
        if hello_res.get("type") != "hello_ok":
            return 0

        for i in range(messages_per_client):
            t0 = time.perf_counter()
            await ws.send_str(
                json.dumps(
                    {
                        "type": "msg",
                        "to": user,
                        "text": f"bench-{client_id}-{i}",
                    }
                )
            )
            # Wait for delivery frame pushed back by server
            await ws.receive_str()
            t1 = time.perf_counter()
            latencies_ms.append((t1 - t0) * 1000.0)
            sent_count += 1

    return sent_count


async def run_benchmark(
    base_url: str = "http://127.0.0.1:8080",
    num_clients: int = 20,
    messages_per_client: int = 10,
    output_csv: str = "bench/load/results.csv",
) -> dict:
    """Runs N concurrent clients and saves latency/throughput metrics to CSV."""
    ws_url = base_url.replace("http://", "ws://") + "/ws"
    latencies_ms: list[float] = []

    start_time = time.perf_counter()
    async with aiohttp.ClientSession() as session:
        tasks = [
            run_ws_client(session, ws_url, cid, messages_per_client, latencies_ms)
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
                ["clients", "msgs_per_client", "total_msgs", "throughput_msg_s", "avg_ms", "p95_ms"]
            )
        writer.writerow(
            [num_clients, messages_per_client, total_messages, round(throughput, 2), round(avg_ms, 2), round(p95_ms, 2)]
        )

    return {
        "total_messages": total_messages,
        "throughput_msg_s": round(throughput, 2),
        "avg_ms": round(avg_ms, 2),
        "p95_ms": round(p95_ms, 2),
    }