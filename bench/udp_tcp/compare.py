"""
Side-by-side UDP vs TCP comparison runner and SVG chart generator (Person 1).

Runs the exact same test messages over:
1. TCP (reliable, ordered, connection-oriented)
2. UDP (connectionless, lower overhead, no retransmission)
3. UDP with 5% simulated wireless packet loss (illustrating why real-time
   chat requires TCP + sequence/ack guarantees to prevent silent message loss)

Outputs:
- Clean terminal summary table
- ``bench/udp_tcp/results.csv`` (for your PDF report)
- ``bench/udp_tcp/comparison_chart.svg`` (browser-ready chart for the 3:30 demo)

Usage:
    python -m bench.udp_tcp.compare --count 300
"""

import argparse
import html
import os
from typing import Any

from bench.udp_tcp.tcp_bench import run_tcp_benchmark
from bench.udp_tcp.udp_bench import run_udp_benchmark


def print_table(results: list[dict[str, Any]]) -> None:
    """Prints a readable side-by-side comparison table."""
    header = (
        f"{'Protocol':<16} {'Sent':>6} {'Recv':>6} {'Lost':>6} {'Loss%':>7} "
        f"{'Setup(ms)':>10} {'Avg(ms)':>9} {'P95(ms)':>9} {'Msg/s':>10}"
    )
    print("\n" + "=" * len(header))
    print("CSEN 503 — UDP vs TCP Comparison Results")
    print("=" * len(header))
    print(header)
    print("-" * len(header))
    for r in results:
        print(
            f"{r['protocol']:<16} {r['sent']:>6} {r['received']:>6} {r['lost']:>6} "
            f"{r['loss_pct']:>6.2f}% {r['handshake_ms']:>10.3f} {r['avg_ms']:>9.3f} "
            f"{r['p95_ms']:>9.3f} {r['throughput_msg_s']:>10.2f}"
        )
    print("=" * len(header) + "\n")


def generate_svg_chart(results: list[dict[str, Any]], output_svg: str) -> None:
    """
    Generates a clean, zero-dependency SVG chart comparing Latency (ms) and
    Message Loss (%) side by side — ready to open in a browser during the demo.
    """
    if not results:
        raise ValueError("results must not be empty")

    parent = os.path.dirname(output_svg)
    if parent:
        os.makedirs(parent, exist_ok=True)
    width, height = 820, 380
    colors = ["#38bdf8", "#34d399", "#f97316"]

    max_lat = max((max(r["avg_ms"], r["p95_ms"]) for r in results), default=1.0)
    max_lat = max(max_lat, 0.05)
    max_loss = max((r["loss_pct"] for r in results), default=10.0)
    max_loss = max(max_loss, 10.0)

    bars: list[str] = []

    # ---- Left panel: Average & P95 RTT Latency (ms) ----
    lx, ly, lw, lh = 55, 80, 320, 210
    group_w = lw / len(results)
    for idx, r in enumerate(results):
        gx = lx + idx * group_w + 18
        bw = (group_w - 42) / 2
        avg_h = (r["avg_ms"] / max_lat) * lh
        p95_h = (r["p95_ms"] / max_lat) * lh
        col = colors[idx % len(colors)]
        proto_label = html.escape(str(r["protocol"]))

        bars.append(
            f'<rect x="{gx:.1f}" y="{ly + lh - avg_h:.1f}" width="{bw:.1f}" height="{avg_h:.1f}" '
            f'rx="4" fill="{col}" />'
            f'<text x="{gx + bw / 2:.1f}" y="{ly + lh - avg_h - 6:.1f}" text-anchor="middle" '
            f'fill="#e2e8f0" font-size="11">{r["avg_ms"]:.2f}</text>'
            f'<text x="{gx + bw / 2:.1f}" y="{ly + lh + 15:.1f}" text-anchor="middle" '
            f'fill="#94a3b8" font-size="10">avg</text>'
        )
        px = gx + bw + 6
        bars.append(
            f'<rect x="{px:.1f}" y="{ly + lh - p95_h:.1f}" width="{bw:.1f}" height="{p95_h:.1f}" '
            f'rx="4" fill="{col}" fill-opacity="0.55" />'
            f'<text x="{px + bw / 2:.1f}" y="{ly + lh - p95_h - 6:.1f}" text-anchor="middle" '
            f'fill="#cbd5e1" font-size="11">{r["p95_ms"]:.2f}</text>'
            f'<text x="{px + bw / 2:.1f}" y="{ly + lh + 15:.1f}" text-anchor="middle" '
            f'fill="#94a3b8" font-size="10">p95</text>'
        )
        bars.append(
            f'<text x="{gx + bw + 3:.1f}" y="{ly + lh + 34:.1f}" text-anchor="middle" '
            f'fill="#f8fafc" font-size="12" font-weight="600">{proto_label}</text>'
        )

    # ---- Right panel: Lost Messages (%) ----
    rx, ry, rw, rh = 455, 80, 320, 210
    rgroup_w = rw / len(results)
    for idx, r in enumerate(results):
        bx = rx + idx * rgroup_w + 26
        bw = rgroup_w - 52
        loss_h = (r["loss_pct"] / max_loss) * rh
        col = colors[idx % len(colors)]
        proto_label = html.escape(str(r["protocol"]))

        bars.append(
            f'<rect x="{bx:.1f}" y="{ry + rh - max(loss_h, 2):.1f}" width="{bw:.1f}" '
            f'height="{max(loss_h, 2):.1f}" rx="4" fill="{col}" />'
            f'<text x="{bx + bw / 2:.1f}" y="{ry + rh - max(loss_h, 2) - 8:.1f}" text-anchor="middle" '
            f'fill="#e2e8f0" font-size="12" font-weight="600">{r["loss_pct"]:.1f}% ({r["lost"]})</text>'
            f'<text x="{bx + bw / 2:.1f}" y="{ry + rh + 24:.1f}" text-anchor="middle" '
            f'fill="#f8fafc" font-size="12" font-weight="600">{proto_label}</text>'
        )

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" style="font-family:system-ui,sans-serif">'
        f'<rect width="{width}" height="{height}" rx="12" fill="#0f172a" />'
        f'<text x="{width / 2}" y="32" text-anchor="middle" fill="#f8fafc" '
        f'font-size="18" font-weight="700">UDP vs TCP Performance Comparison (CSEN 503)</text>'
        f'<text x="{lx + lw / 2}" y="60" text-anchor="middle" fill="#94a3b8" '
        f'font-size="13" font-weight="600">Round-Trip Delay (ms, lower is faster)</text>'
        f'<text x="{rx + rw / 2}" y="60" text-anchor="middle" fill="#94a3b8" '
        f'font-size="13" font-weight="600">Message Loss % &amp; Count (0% required for chat)</text>'
        f'<line x1="{lx}" y1="{ly + lh}" x2="{lx + lw}" y2="{ly + lh}" stroke="#334155" stroke-width="1.5" />'
        f'<line x1="{rx}" y1="{ry + rh}" x2="{rx + rw}" y2="{ry + rh}" stroke="#334155" stroke-width="1.5" />'
        + "".join(bars)
        + f'<text x="{width / 2}" y="{height - 14}" text-anchor="middle" fill="#64748b" font-size="11">'
        f'Each bar represents {results[0]["sent"]} identical JSON messages ({results[0]["payload_bytes"]}B payload)'
        f"</text></svg>"
    )

    with open(output_svg, "w", encoding="utf-8") as f:
        f.write(svg)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run full UDP vs TCP comparison")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--payload-bytes", type=int, default=64)
    parser.add_argument("--loss-rate", type=float, default=0.05)
    parser.add_argument("--csv", default="bench/udp_tcp/results.csv")
    parser.add_argument("--chart", default="bench/udp_tcp/comparison_chart.svg")
    args = parser.parse_args()

    # Fresh CSV for this comparison run
    if os.path.exists(args.csv):
        os.remove(args.csv)

    tcp_res = run_tcp_benchmark(
        count=args.count, payload_bytes=args.payload_bytes, csv_path=args.csv
    )
    udp_clean = run_udp_benchmark(
        count=args.count, payload_bytes=args.payload_bytes, drop_rate=0.0, csv_path=args.csv
    )
    udp_lossy = run_udp_benchmark(
        count=args.count,
        payload_bytes=args.payload_bytes,
        drop_rate=args.loss_rate,
        csv_path=args.csv,
    )

    results = [tcp_res, udp_clean, udp_lossy]
    print_table(results)
    generate_svg_chart(results, args.chart)
    print(f"Saved CSV  -> {args.csv}")
    print(f"Saved SVG  -> {args.chart} (open in browser for 3:30 demo)")


if __name__ == "__main__":
    main()
