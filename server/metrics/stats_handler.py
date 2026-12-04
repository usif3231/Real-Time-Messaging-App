"""
aiohttp handler serving live server statistics at ``/stats`` (Person 4).

Supports two output formats from the same endpoint:
- ``GET /stats`` (browser): auto-refreshing HTML dashboard for the live demo.
- ``GET /stats?format=json`` (or ``Accept: application/json``): raw JSON
  snapshot fed by ``core.stats()`` or ``metrics.snapshot()``.
"""

import html
import math
from typing import Any, Callable

from aiohttp import web


def _sanitize_value(value: Any) -> Any:
    """Replaces non-finite floats (NaN/Inf) with 0.0 so JSON is always valid."""
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return 0.0
    return value


class StatsHandler:
    """Live server statistics endpoint backed by ``core.stats()`` or ``Metrics``."""

    def __init__(self, source: Any) -> None:
        """
        Args:
            source: Either a ``ServerCore`` instance exposing ``stats()``
                    or a ``Metrics`` instance exposing ``snapshot()``.
        """
        if callable(getattr(source, "stats", None)):
            self._get_stats: Callable[[], dict[str, Any]] = source.stats
        elif callable(getattr(source, "snapshot", None)):
            self._get_stats = source.snapshot
        else:
            raise TypeError("source must expose a stats() or snapshot() method")

    async def handle(self, request: web.Request) -> web.Response:
        """Handles GET /stats in either HTML dashboard or raw JSON format."""
        raw = self._get_stats()
        snap = {str(k): _sanitize_value(v) for k, v in raw.items()}

        if self._wants_json(request):
            return web.json_response(
                snap,
                headers={"Cache-Control": "no-store"},
            )

        return web.Response(
            text=self._render_html(snap),
            content_type="text/html",
            charset="utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @staticmethod
    def _wants_json(request: web.Request) -> bool:
        if request.query.get("format", "").lower() == "json":
            return True
        accept = request.headers.get("Accept", "")
        return "application/json" in accept and "text/html" not in accept

    @staticmethod
    def _render_html(snap: dict[str, Any]) -> str:
        def val(key: str, default: Any) -> str:
            return html.escape(str(snap.get(key, default)))

        return (
            "<!DOCTYPE html>"
            '<html lang="en"><head><meta charset="UTF-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>Server Stats</title>"
            "<style>"
            "body{font-family:system-ui,sans-serif;max-width:640px;margin:24px auto;"
            "padding:0 16px;background:#0f172a;color:#e2e8f0}"
            "h1{font-size:1.4rem;margin-bottom:4px}"
            ".sub{color:#94a3b8;font-size:.85rem;margin-bottom:20px}"
            ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}"
            ".card{background:#1e293b;border-radius:10px;padding:16px}"
            ".label{font-size:.8rem;color:#94a3b8;text-transform:uppercase;letter-spacing:.04em}"
            ".val{font-size:1.8rem;font-weight:700;margin-top:6px;color:#38bdf8}"
            "</style></head><body>"
            "<h1>Real-Time Server Stats</h1>"
            '<div class="sub">Auto-refreshing every 1s &middot; '
            '<a href="/stats?format=json" style="color:#38bdf8">JSON</a></div>'
            '<div class="grid">'
            f'<div class="card"><div class="label">Active Connections</div><div class="val" id="active_connections">{val("active_connections", 0)}</div></div>'
            f'<div class="card"><div class="label">Messages / Sec</div><div class="val" id="messages_per_sec">{val("messages_per_sec", 0.0)}</div></div>'
            f'<div class="card"><div class="label">Total Messages</div><div class="val" id="total_messages">{val("total_messages", 0)}</div></div>'
            f'<div class="card"><div class="label">Total Bytes</div><div class="val" id="total_bytes">{val("total_bytes", 0)}</div></div>'
            f'<div class="card"><div class="label">Avg Latency (ms)</div><div class="val" id="avg_latency_ms">{val("avg_latency_ms", 0.0)}</div></div>'
            "</div>"
            "<script>"
            "async function refresh(){"
            "try{const r=await fetch('/stats?format=json');if(!r.ok)return;"
            "const d=await r.json();"
            "for(const k of Object.keys(d)){const el=document.getElementById(k);if(el)el.textContent=d[k];}}"
            "catch(e){}}"
            "setInterval(refresh,1000);"
            "</script></body></html>"
        )


def register_stats_routes(app: web.Application, source: Any) -> StatsHandler:
    """Mounts ``GET /stats`` on an aiohttp Application."""
    handler = StatsHandler(source)
    app.router.add_get("/stats", handler.handle)
    return handler
