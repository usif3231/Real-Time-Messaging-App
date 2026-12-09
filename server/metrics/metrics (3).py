"""
Thread-safe live server metrics tracker (Person 4).

Tracks active connections, rolling messages per second (over a 5-second
sliding window), total messages delivered, total bytes transferred, and
average delivery latency in milliseconds.
"""

from collections import deque
import math
import threading
import time
from typing import Any


class Metrics:
    """Thread-safe metrics collector producing the 5 agreed /stats fields."""

    WINDOW_SEC: float = 5.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at: float = time.monotonic()
        self._active_connections: int = 0
        self._total_messages: int = 0
        self._total_bytes: int = 0
        self._total_latency_ms: float = 0.0
        self._recent_delivery_times: deque[float] = deque()

    def session_opened(self) -> None:
        """Records a new active client connection."""
        with self._lock:
            self._active_connections += 1

    def session_closed(self) -> None:
        """Records a disconnected client (clamped at >= 0)."""
        with self._lock:
            self._active_connections = max(0, self._active_connections - 1)

    def message_delivered(self, num_bytes: int, latency_ms: float) -> None:
        """Records a delivered message's byte size and latency (ignores non-finite values)."""
        safe_bytes = (
            0
            if isinstance(num_bytes, bool) or not isinstance(num_bytes, (int, float)) or not math.isfinite(num_bytes)
            else max(0, int(num_bytes))
        )
        if isinstance(latency_ms, bool) or not isinstance(latency_ms, (int, float)):
            safe_latency = 0.0
        else:
            lat = float(latency_ms)
            safe_latency = lat if (math.isfinite(lat) and lat >= 0.0) else 0.0

        now = time.monotonic()
        with self._lock:
            self._total_messages += 1
            self._total_bytes += safe_bytes
            self._total_latency_ms += safe_latency
            self._recent_delivery_times.append(now)
            self._prune_old_locked(now)

    def snapshot(self) -> dict[str, Any]:
        """Returns all 5 agreed server statistics."""
        now = time.monotonic()
        with self._lock:
            self._prune_old_locked(now)
            window_count = len(self._recent_delivery_times)
            active = self._active_connections
            total = self._total_messages
            total_bytes = self._total_bytes
            total_latency = self._total_latency_ms
            started_at = self._started_at

        elapsed = max(0.001, min(self.WINDOW_SEC, now - started_at))
        msgs_per_sec = round(window_count / elapsed, 2)
        avg_latency = 0.0 if total == 0 else round(total_latency / total, 2)

        return {
            "active_connections": active,
            "messages_per_sec": msgs_per_sec,
            "total_messages": total,
            "total_bytes": total_bytes,
            "avg_latency_ms": avg_latency,
        }

    def reset(self) -> None:
        """Resets all counters and the rolling throughput window."""
        with self._lock:
            self._started_at = time.monotonic()
            self._active_connections = 0
            self._total_messages = 0
            self._total_bytes = 0
            self._total_latency_ms = 0.0
            self._recent_delivery_times.clear()

    def _prune_old_locked(self, now: float) -> None:
        cutoff = now - self.WINDOW_SEC
        while self._recent_delivery_times and self._recent_delivery_times[0] < cutoff:
            self._recent_delivery_times.popleft()
