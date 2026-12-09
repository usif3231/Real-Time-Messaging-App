"""Load-testing & protocol comparison benchmark (WebSocket vs HTTP Long-Polling)."""

import argparse
import asyncio
import csv
import json
import os
import statistics
import time
import uuid
import aiohttp


def _make_frame(frame_type: str, sender: str, to: str | None, body: str = "", msg_id: str | None = None) -> dict:
    return {
        "v": 1, "type": frame_type, "id": msg_id or str(uuid.uuid4()),
        "from": sender, "to": to, "seq": 0, "ts": int(time.time()), "body": body,
    }


async def run_ws_client(
    session: aiohttp.ClientSession, ws_url: str, client_id: int,
    messages_per_client: int, latencies_ms: list[float],
) -> int:
    """Connect one WebSocket client and measure send-to-ack/delivery latency."""
    user = f"load_ws_user_{client_id}"
    sent = 0

    async with session.ws_connect(ws_url) as ws:
        await ws.send_str(json.dumps(_make_frame("hello", user, None)))
        if json.loads(await ws.receive_str()).get("type") != "hello_ok":
            return 0

        for i in range(messages_per_client):
            msg_id = str(uuid.uuid4())
            t0 = time.perf_counter()
            await ws.send_str(json.dumps(_make_frame("msg", user, user, f"ws-bench-{client_id}-{i}", msg_id)))

            # Wait for both the server ack and the delivered message
            got_ack = got_msg = False
            while not (got_ack and got_msg):
                reply = json.loads(await ws.receive_str())
                if reply.get("id") == msg_id:
                    got_ack |= reply.get("type") == "ack"
                    got_msg |= reply.get("type") == "msg"

            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            sent += 1

    return sent


async def run_http_client(
    session: aiohttp.ClientSession, base_url: str, client_id: int,
    messages_per_client: int, latencies_ms: list[float],
) -> int:
    """Simulate one HTTP client sending via POST /send and receiving via GET /poll."""
    user = f"load_http_user_{client_id}"
    sent = 0
    last_seq = 0

    for i in range(messages_per_client):
        msg_id = str(uuid.uuid4())
        t0 = time.perf_counter()
        async with session.post(f"{base_url}/send", json=_make_frame("msg", user, user, f"http-bench-{client_id}-{i}", msg_id)) as resp:
            if resp.status != 200 or (await resp.json()).get("type") != "ack":
                continue

        async with session.get(f"{base_url}/poll", params={"user": user, "since": last_seq, "timeout": 5}) as poll_resp:
            if poll_resp.status == 200:
                msgs = (await poll_resp.json()).get("messages", [])
                if msgs and isinstance(msgs[-1], dict) and "seq" in msgs[-1]:
                    last_seq = msgs[-1]["seq"]
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                sent += 1

    return sent


async def run_benchmark(
    base_url: str = "http://127.0.0.1:8080",
    num_clients: int = 20,
    messages_per_client: int = 10,
    output_csv: str = "bench/load/results.csv",
    protocol: str = "ws",
) -> dict:
    """Run N concurrent clients on 'ws' or 'http' and append metrics to CSV."""
    protocol = protocol.lower()
    if protocol not in {"ws", "http"}:
        raise ValueError("protocol must be 'ws' or 'http'")

    ws_url = base_url.replace("http://", "ws://").replace("https://", "wss://") + "/ws"
    latencies_ms: list[float] = []

    t_start = time.perf_counter()
    async with aiohttp.ClientSession() as session:
        runner = run_ws_client if protocol == "ws" else run_http_client
        target = ws_url if protocol == "ws" else base_url
        counts = await asyncio.gather(
            *(runner(session, target, cid, messages_per_client, latencies_ms) for cid in range(num_clients))
        )
    elapsed_s = max(time.perf_counter() - t_start, 1e-6)

    total_messages = sum(counts)
    throughput = total_messages / elapsed_s
    avg_ms = statistics.mean(latencies_ms) if latencies_ms else 0.0
    p95_ms = sorted(latencies_ms)[int(0.95 * (len(latencies_ms) - 1))] if latencies_ms else 0.0

    # Guard bare CSV filenames like "results.csv" where dirname is ""
    parent = os.path.dirname(output_csv)
    if parent:
        os.makedirs(parent, exist_ok=True)
    new_file = not os.path.exists(output_csv)
    with open(output_csv, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["protocol", "clients", "msgs_per_client", "total_msgs", "throughput_msg_s", "avg_ms", "p95_ms"])
        writer.writerow([protocol, num_clients, messages_per_client, total_messages, round(throughput, 2), round(avg_ms, 2), round(p95_ms, 2)])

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
    """Run WebSocket and HTTP benchmarks back-to-back."""
    return {
        "ws": await run_benchmark(base_url, num_clients, messages_per_client, output_csv, protocol="ws"),
        "http": await run_benchmark(base_url, num_clients, messages_per_client, output_csv, protocol="http"),
    }


def _main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark WebSocket and HTTP Long-Polling adapters.")
    parser.add_argument("--url", default="http://127.0.0.1:8080", help="Server base URL")
    parser.add_argument("--clients", type=int, default=20, help="Concurrent simulated clients")
    parser.add_argument("--messages", type=int, default=10, help="Messages per client")
    parser.add_argument("--protocol", choices=["ws", "http", "both"], default="both", help="Protocol to test")
    parser.add_argument("--csv", default="bench/load/results.csv", help="CSV output path")
    args = parser.parse_args()

    if args.protocol == "both":
        results = asyncio.run(compare_protocols(args.url, args.clients, args.messages, args.csv))
    else:
        results = asyncio.run(run_benchmark(args.url, args.clients, args.messages, args.csv, args.protocol))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    _main()
