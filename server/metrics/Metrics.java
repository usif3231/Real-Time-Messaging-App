package server.metrics;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;

public class Metrics {

    private final AtomicLong activeConnections = new AtomicLong();
    private final AtomicLong totalMessages     = new AtomicLong();
    private final AtomicLong totalBytes        = new AtomicLong();
    private final AtomicLong totalLatencyMs    = new AtomicLong();
    private final AtomicLong windowStartMs     = new AtomicLong(System.currentTimeMillis());
    private final AtomicLong windowMessages    = new AtomicLong();

    public void sessionOpened() { activeConnections.incrementAndGet(); }
    public void sessionClosed() { activeConnections.decrementAndGet(); }

    public void messageDelivered(int bytes, long latencyMs) {
        totalMessages.incrementAndGet();
        totalBytes.addAndGet(bytes);
        totalLatencyMs.addAndGet(latencyMs);
        windowMessages.incrementAndGet();
    }

    public Map<String, Object> snapshot() {
        long now = System.currentTimeMillis();
        long start = windowStartMs.get();
        long elapsedMs = Math.max(1, now - start);
        double msgsPerSec = windowMessages.get() * 1000.0 / elapsedMs;

        if (elapsedMs > 5000) {
            windowStartMs.set(now);
            windowMessages.set(0);
        }

        long total = totalMessages.get();
        double avgLatency = total == 0 ? 0.0 : (double) totalLatencyMs.get() / total;

        Map<String, Object> m = new LinkedHashMap<>();
        m.put("active_connections", activeConnections.get());
        m.put("messages_per_sec", msgsPerSec);
        m.put("total_messages", total);
        m.put("total_bytes", totalBytes.get());
        m.put("avg_latency_ms", avgLatency);
        return m;
    }
}