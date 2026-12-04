"""
Thread-safe live server metrics tracker (Person 4).

Tracks active connections, rolling messages per second (over a 5-second
sliding window), total messages delivered, total bytes transferred, and
average delivery latency in milliseconds.
"""

from collections import deque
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
        """Records a delivered message's byte size and latency."""
        now = time.monotonic()
        with self._lock:
            self._total_messages += 1
            self._total_bytes += max(0, int(num_bytes))
            self._total_latency_ms += max(0.0, float(latency_ms))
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

        elapsed = max(0.001, min(self.WINDOW_SEC, now - self._started_at))
        msgs_per_sec = round(window_count / elapsed, 2)
        avg_latency = 0.0 if total == 0 else round(total_latency / total, 2)

        return {
            "active_connections": active,
            "messages_per_sec": msgs_per_sec,
            "total_messages": total,
            "total_bytes": total_bytes,
            "avg_latency_ms": avg_latency,
        }

    def _prune_old_locked(self, now: float) -> None:
        cutoff = now - self.WINDOW_SEC
        while self._recent_delivery_times and self._recent_delivery_times[0] < cutoff:
            self._recent_delivery_times.popleft()
