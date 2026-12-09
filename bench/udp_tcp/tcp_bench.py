"""
Standalone TCP benchmark script for CSEN 503 Extra Feature 2 (Person 1).

Sends N JSON chat messages (in the agreed project format) over a TCP socket
(SOCK_STREAM), receives echoed replies, and measures:
- TCP 3-way handshake setup time (ms)
- Per-message round-trip delay: avg, min, p50, p95, max (ms)
- Lost messages and loss percentage (TCP retransmits, so loss is 0% unless
  the connection breaks)
- Out-of-order messages (TCP guarantees ordered byte streams -> 0)
- Overall throughput (messages/sec)

Usage:
    # Self-contained local run (starts TCP echo server + client automatically)
    python -m bench.udp_tcp.tcp_bench --count 200

    # Two-device Wi-Fi run:
    #   Laptop A (server): python -m bench.udp_tcp.tcp_bench --mode server --host 0.0.0.0 --port 9001
    #   Laptop B (client): python -m bench.udp_tcp.tcp_bench --mode client --host <LAPTOP_A_IP> --port 9001
"""

import argparse
import csv
import json
import os
import socket
import statistics
import threading
import time
import uuid
from typing import Any


def build_test_message(seq: int, payload_bytes: int) -> bytes:
    """Builds a newline-delimited JSON test message matching the project schema."""
    padding = "x" * max(0, payload_bytes)
    msg = {
        "v": 1,
        "type": "msg",
        "id": str(uuid.uuid4()),
        "from": "bench_sender",
        "to": "bench_receiver",
        "seq": seq,
        "ts": int(time.time()),
        "body": f"tcp-msg-{seq}-{padding}",
    }
    # TCP is a byte stream (not message-framed), so '\n' marks message boundaries.
    return (json.dumps(msg) + "\n").encode("utf-8")


def run_tcp_echo_server(
    host: str,
    port: int,
    stop_event: threading.Event,
    ready_event: threading.Event | None = None,
    bound_port_holder: list[int] | None = None,
    error_holder: list[BaseException] | None = None,
) -> None:
    """Runs a simple TCP echo server that echoes each newline-framed message back."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((host, port))
            srv.listen(8)
            srv.settimeout(0.2)

            actual_port = srv.getsockname()[1]
            if bound_port_holder is not None:
                bound_port_holder.append(actual_port)
            if ready_event is not None:
                ready_event.set()

            while not stop_event.is_set():
                try:
                    conn, _ = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break

                with conn:
                    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    conn.settimeout(0.5)
                    with conn.makefile("rb") as reader:
                        while not stop_event.is_set():
                            try:
                                line = reader.readline()
                            except socket.timeout:
                                continue
                            except OSError:
                                break
                            if not line:
                                break
                            try:
                                conn.sendall(line)
                            except OSError:
                                break
    except BaseException as exc:
        if error_holder is not None:
            error_holder.append(exc)
        if ready_event is not None:
            ready_event.set()
        if error_holder is None:
            raise


def run_tcp_client(
    host: str,
    port: int,
    count: int = 200,
    payload_bytes: int = 64,
    timeout_sec: float = 2.0,
) -> dict[str, Any]:
    """Connects over TCP, sends ``count`` test messages, and measures delay & loss."""
    if count < 1:
        raise ValueError("count must be >= 1")
    if payload_bytes < 0:
        raise ValueError("payload_bytes must be >= 0")
    if timeout_sec <= 0:
        raise ValueError("timeout_sec must be > 0")

    latencies_ms: list[float] = []
    received = 0
    lost = 0
    out_of_order = 0
    last_seq = 0

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(timeout_sec)

        # Measure TCP 3-way handshake (SYN -> SYN-ACK -> ACK)
        t_conn0 = time.perf_counter()
        sock.connect((host, port))
        handshake_ms = (time.perf_counter() - t_conn0) * 1000.0

        with sock.makefile("rb") as reader:
            total_start = time.perf_counter()

            for seq in range(1, count + 1):
                wire_msg = build_test_message(seq, payload_bytes)
                t0 = time.perf_counter()
                try:
                    sock.sendall(wire_msg)
                    reply_line = reader.readline()
                    t1 = time.perf_counter()
                    if not reply_line:
                        lost += 1
                        continue
                    reply = json.loads(reply_line.decode("utf-8"))
                    reply_seq = int(reply.get("seq", 0))
                    if reply_seq < last_seq:
                        out_of_order += 1
                    last_seq = max(last_seq, reply_seq)
                    latencies_ms.append((t1 - t0) * 1000.0)
                    received += 1
                except (socket.timeout, OSError, json.JSONDecodeError, ValueError):
                    lost += 1

            total_time_s = max(time.perf_counter() - total_start, 1e-6)

    return _summarize(
        protocol="TCP",
        sent=count,
        received=received,
        lost=lost,
        out_of_order=out_of_order,
        handshake_ms=handshake_ms,
        latencies_ms=latencies_ms,
        total_time_s=total_time_s,
        payload_bytes=payload_bytes,
    )


def run_tcp_benchmark(
    host: str = "127.0.0.1",
    port: int = 0,
    count: int = 200,
    payload_bytes: int = 64,
    timeout_sec: float = 2.0,
    mode: str = "both",
    csv_path: str | None = "bench/udp_tcp/results.csv",
) -> dict[str, Any]:
    """Runs TCP benchmark in 'both' (local self-test) or 'client' mode."""
    if mode == "both":
        stop_event = threading.Event()
        ready_event = threading.Event()
        bound_port: list[int] = []
        errors: list[BaseException] = []
        server_thread = threading.Thread(
            target=run_tcp_echo_server,
            args=(host, port, stop_event, ready_event, bound_port, errors),
            daemon=True,
        )
        server_thread.start()
        if not ready_event.wait(timeout=2.0):
            stop_event.set()
            raise RuntimeError("TCP echo server failed to start within 2 seconds")
        if errors:
            raise RuntimeError(f"TCP echo server failed to bind: {errors[0]}") from errors[0]
        if not bound_port:
            stop_event.set()
            raise RuntimeError("TCP echo server started without a bound port")

        try:
            result = run_tcp_client(host, bound_port[0], count, payload_bytes, timeout_sec)
        finally:
            stop_event.set()
            server_thread.join(timeout=2.0)
    else:
        result = run_tcp_client(host, port, count, payload_bytes, timeout_sec)

    if csv_path:
        append_csv(csv_path, result)
    return result


def _summarize(
    protocol: str,
    sent: int,
    received: int,
    lost: int,
    out_of_order: int,
    handshake_ms: float,
    latencies_ms: list[float],
    total_time_s: float,
    payload_bytes: int,
) -> dict[str, Any]:
    sorted_lat = sorted(latencies_ms)
    avg_ms = statistics.mean(sorted_lat) if sorted_lat else 0.0
    p50_ms = statistics.median(sorted_lat) if sorted_lat else 0.0
    p95_ms = sorted_lat[int(0.95 * (len(sorted_lat) - 1))] if sorted_lat else 0.0
    min_ms = sorted_lat[0] if sorted_lat else 0.0
    max_ms = sorted_lat[-1] if sorted_lat else 0.0
    loss_pct = (lost / sent * 100.0) if sent > 0 else 0.0
    throughput = received / total_time_s

    return {
        "protocol": protocol,
        "sent": sent,
        "received": received,
        "lost": lost,
        "loss_pct": round(loss_pct, 2),
        "out_of_order": out_of_order,
        "handshake_ms": round(handshake_ms, 3),
        "avg_ms": round(avg_ms, 3),
        "min_ms": round(min_ms, 3),
        "p50_ms": round(p50_ms, 3),
        "p95_ms": round(p95_ms, 3),
        "max_ms": round(max_ms, 3),
        "throughput_msg_s": round(throughput, 2),
        "payload_bytes": payload_bytes,
    }


def append_csv(csv_path: str, row: dict[str, Any]) -> None:
    """Appends one benchmark result row to ``csv_path``."""
    parent = os.path.dirname(csv_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fieldnames = [
        "protocol", "sent", "received", "lost", "loss_pct", "out_of_order",
        "handshake_ms", "avg_ms", "min_ms", "p50_ms", "p95_ms", "max_ms",
        "throughput_msg_s", "payload_bytes",
    ]
    file_exists = os.path.exists(csv_path)
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)


def main() -> None:
    parser = argparse.ArgumentParser(description="CSEN 503 TCP transport benchmark")
    parser.add_argument("--mode", choices=["both", "server", "client"], default="both")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9001)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--payload-bytes", type=int, default=64)
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument("--csv", default="bench/udp_tcp/results.csv")
    args = parser.parse_args()

    if args.mode == "server":
        stop = threading.Event()
        print(f"[TCP Server] Listening on {args.host}:{args.port} (Ctrl+C to stop)")
        try:
            run_tcp_echo_server(args.host, args.port, stop)
        except KeyboardInterrupt:
            stop.set()
        return

    port = 0 if (args.mode == "both" and args.port == 9001) else args.port
    res = run_tcp_benchmark(
        host=args.host,
        port=port,
        count=args.count,
        payload_bytes=args.payload_bytes,
        timeout_sec=args.timeout,
        mode=args.mode,
        csv_path=args.csv,
    )
    print(
        f"[TCP] sent={res['sent']} received={res['received']} lost={res['lost']} ({res['loss_pct']}%) "
        f"handshake={res['handshake_ms']}ms avg={res['avg_ms']}ms p95={res['p95_ms']}ms "
        f"throughput={res['throughput_msg_s']} msg/s"
    )


if __name__ == "__main__":
    main()
