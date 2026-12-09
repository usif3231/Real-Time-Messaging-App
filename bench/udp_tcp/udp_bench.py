"""
Standalone UDP benchmark script for CSEN 503 Extra Feature 2 (Person 1).

Sends the exact same N JSON chat messages as ``tcp_bench.py`` over a UDP
socket (SOCK_DGRAM), waits for echoed datagrams, and measures:
- Connection setup time (0.0 ms — UDP is connectionless, no 3-way handshake)
- Per-message round-trip delay: avg, min, p50, p95, max (ms)
- Lost messages and loss percentage (UDP has no built-in retransmission)
- Out-of-order messages (UDP does not guarantee delivery order)
- Overall throughput (messages/sec)

Supports two loss scenarios:
1. Real network / burst loss (e.g., running server and client on two laptops
   over Wi-Fi, or sending fast datagrams).
2. Optional ``--drop-rate`` (e.g., ``0.05`` for 5% simulated wireless packet
   loss at the server) to demonstrate how UDP loses messages under lossy
   network conditions where TCP would retransmit.

Usage:
    # Self-contained local run (0% simulated loss)
    python -m bench.udp_tcp.udp_bench --count 200

    # Local run simulating 5% wireless packet loss
    python -m bench.udp_tcp.udp_bench --count 200 --drop-rate 0.05

    # Two-device Wi-Fi run:
    #   Laptop A (server): python -m bench.udp_tcp.udp_bench --mode server --host 0.0.0.0 --port 9002
    #   Laptop B (client): python -m bench.udp_tcp.udp_bench --mode client --host <LAPTOP_A_IP> --port 9002
"""

import argparse
import json
import random
import socket
import threading
import time
import uuid
from typing import Any

from bench.udp_tcp.tcp_bench import _summarize, append_csv

MAX_UDP_PAYLOAD_BYTES = 60000  # stay safely below IPv4 65,507-byte datagram limit


def build_test_message(seq: int, payload_bytes: int) -> bytes:
    """Builds a JSON datagram matching the exact same schema as tcp_bench.py."""
    padding = "x" * max(0, payload_bytes)
    msg = {
        "v": 1,
        "type": "msg",
        "id": str(uuid.uuid4()),
        "from": "bench_sender",
        "to": "bench_receiver",
        "seq": seq,
        "ts": int(time.time()),
        "body": f"udp-msg-{seq}-{padding}",
    }
    # UDP preserves datagram boundaries automatically (one sendto == one recvfrom).
    return json.dumps(msg).encode("utf-8")


def run_udp_echo_server(
    host: str,
    port: int,
    stop_event: threading.Event,
    drop_rate: float = 0.0,
    ready_event: threading.Event | None = None,
    bound_port_holder: list[int] | None = None,
    error_holder: list[BaseException] | None = None,
) -> None:
    """Runs a simple UDP echo server with optional packet-drop simulation."""
    if not (0.0 <= drop_rate <= 1.0):
        raise ValueError("drop_rate must be between 0.0 and 1.0")

    rng = random.Random(42)  # fixed seed for reproducible report numbers
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((host, port))
            srv.settimeout(0.2)

            actual_port = srv.getsockname()[1]
            if bound_port_holder is not None:
                bound_port_holder.append(actual_port)
            if ready_event is not None:
                ready_event.set()

            while not stop_event.is_set():
                try:
                    data, client_addr = srv.recvfrom(65535)
                except socket.timeout:
                    continue
                except OSError:
                    break

                # Simulate lossy wireless link when drop_rate > 0
                if drop_rate > 0.0 and rng.random() < drop_rate:
                    continue

                try:
                    srv.sendto(data, client_addr)
                except OSError:
                    pass
    except BaseException as exc:
        if error_holder is not None:
            error_holder.append(exc)
        if ready_event is not None:
            ready_event.set()
        if error_holder is None:
            raise


def run_udp_client(
    host: str,
    port: int,
    count: int = 200,
    payload_bytes: int = 64,
    timeout_sec: float = 0.05,
    label: str = "UDP",
) -> dict[str, Any]:
    """Sends ``count`` UDP datagrams, waits for echoes, and measures delay & loss."""
    if count < 1:
        raise ValueError("count must be >= 1")
    if payload_bytes < 0 or payload_bytes > MAX_UDP_PAYLOAD_BYTES:
        raise ValueError(f"payload_bytes must be between 0 and {MAX_UDP_PAYLOAD_BYTES}")
    if timeout_sec <= 0:
        raise ValueError("timeout_sec must be > 0")

    latencies_ms: list[float] = []
    received = 0
    lost = 0
    out_of_order = 0
    last_seq = 0
    seen_seqs: set[int] = set()

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        server_addr = (host, port)

        # UDP is connectionless -> 0.0 ms handshake overhead
        handshake_ms = 0.0
        total_start = time.perf_counter()

        for seq in range(1, count + 1):
            datagram = build_test_message(seq, payload_bytes)
            t0 = time.perf_counter()
            deadline = t0 + timeout_sec
            matched = False

            try:
                sock.sendto(datagram, server_addr)
            except OSError:
                lost += 1
                continue

            # Drain any late/stale replies from earlier timed-out packets without
            # desynchronizing the sequence window on jittery Wi-Fi links.
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    break
                sock.settimeout(remaining)
                try:
                    reply_bytes, _ = sock.recvfrom(65535)
                except (socket.timeout, OSError):
                    break

                t1 = time.perf_counter()
                try:
                    reply = json.loads(reply_bytes.decode("utf-8"))
                    reply_seq = int(reply.get("seq", 0))
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                    continue

                if reply_seq in seen_seqs:
                    continue
                seen_seqs.add(reply_seq)

                if reply_seq < last_seq or (1 <= reply_seq < seq):
                    out_of_order += 1
                last_seq = max(last_seq, reply_seq)

                if reply_seq == seq:
                    latencies_ms.append((t1 - t0) * 1000.0)
                    received += 1
                    matched = True
                    break

            if not matched:
                # No matching reply before timeout -> packet lost (UDP does not retransmit)
                lost += 1

        total_time_s = max(time.perf_counter() - total_start, 1e-6)

    return _summarize(
        protocol=label,
        sent=count,
        received=received,
        lost=lost,
        out_of_order=out_of_order,
        handshake_ms=handshake_ms,
        latencies_ms=latencies_ms,
        total_time_s=total_time_s,
        payload_bytes=payload_bytes,
    )


def run_udp_benchmark(
    host: str = "127.0.0.1",
    port: int = 0,
    count: int = 200,
    payload_bytes: int = 64,
    timeout_sec: float = 0.05,
    drop_rate: float = 0.0,
    mode: str = "both",
    csv_path: str | None = "bench/udp_tcp/results.csv",
) -> dict[str, Any]:
    """Runs UDP benchmark in 'both' (local self-test) or 'client' mode."""
    if not (0.0 <= drop_rate <= 1.0):
        raise ValueError("drop_rate must be between 0.0 and 1.0")

    label = "UDP" if drop_rate <= 0.0 else f"UDP ({drop_rate * 100:g}% loss)"
    if mode == "both":
        stop_event = threading.Event()
        ready_event = threading.Event()
        bound_port: list[int] = []
        errors: list[BaseException] = []
        server_thread = threading.Thread(
            target=run_udp_echo_server,
            args=(host, port, stop_event, drop_rate, ready_event, bound_port, errors),
            daemon=True,
        )
        server_thread.start()
        if not ready_event.wait(timeout=2.0):
            stop_event.set()
            raise RuntimeError("UDP echo server failed to start within 2 seconds")
        if errors:
            raise RuntimeError(f"UDP echo server failed to bind: {errors[0]}") from errors[0]
        if not bound_port:
            stop_event.set()
            raise RuntimeError("UDP echo server started without a bound port")

        try:
            result = run_udp_client(
                host, bound_port[0], count, payload_bytes, timeout_sec, label=label
            )
        finally:
            stop_event.set()
            server_thread.join(timeout=2.0)
    else:
        result = run_udp_client(host, port, count, payload_bytes, timeout_sec, label=label)

    if csv_path:
        append_csv(csv_path, result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="CSEN 503 UDP transport benchmark")
    parser.add_argument("--mode", choices=["both", "server", "client"], default="both")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9002)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--payload-bytes", type=int, default=64)
    parser.add_argument("--timeout", type=float, default=0.05)
    parser.add_argument("--drop-rate", type=float, default=0.0,
                        help="Optional simulated server drop probability (0.0 to 1.0)")
    parser.add_argument("--csv", default="bench/udp_tcp/results.csv")
    args = parser.parse_args()

    if args.mode == "server":
        stop = threading.Event()
        print(
            f"[UDP Server] Listening on {args.host}:{args.port} "
            f"(drop_rate={args.drop_rate}, Ctrl+C to stop)"
        )
        try:
            run_udp_echo_server(args.host, args.port, stop, drop_rate=args.drop_rate)
        except KeyboardInterrupt:
            stop.set()
        return

    port = 0 if (args.mode == "both" and args.port == 9002) else args.port
    res = run_udp_benchmark(
        host=args.host,
        port=port,
        count=args.count,
        payload_bytes=args.payload_bytes,
        timeout_sec=args.timeout,
        drop_rate=args.drop_rate,
        mode=args.mode,
        csv_path=args.csv,
    )
    print(
        f"[{res['protocol']}] sent={res['sent']} received={res['received']} lost={res['lost']} ({res['loss_pct']}%) "
        f"handshake={res['handshake_ms']}ms avg={res['avg_ms']}ms p95={res['p95_ms']}ms "
        f"throughput={res['throughput_msg_s']} msg/s"
    )


if __name__ == "__main__":
    main()
