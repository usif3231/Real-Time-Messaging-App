package server.core;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

/**
 * Day-1 stub implementation of {@link ServerCore}.
 *
 * Allows Person 2 (WebSocket & HTTP protocol adapters) and Person 4 (Stats
 * page) to compile and test against the agreed Core API immediately while
 * Person 1 builds the real delivery engine (deduplication, sequencing,
 * routing, replay, and metrics).
 */
public class CoreStub implements ServerCore {

    @SuppressWarnings("unused")
    private final MessageStore store;

    /**
     * Creates a stub without a backing store (convenient for early adapter tests).
     */
    public CoreStub() {
        this(null);
    }

    /**
     * Creates a stub wired to a {@link MessageStore} implementation.
     *
     * @param store optional store implementation (in-memory or SQLite)
     */
    public CoreStub(MessageStore store) {
        this.store = store;
    }

    @Override
    public Session connect(String user, Consumer<Message> sendFn) {
        // TODO (Person 1): register session in thread-safe active-session map
        return new Session(user, sendFn);
    }

    @Override
    public void disconnect(Session session) {
        // TODO (Person 1): remove only this session cleanly without disrupting others
    }

    @Override
    public Message submit(Session session, Message msg) {
        // TODO (Person 1):
        // 1. Check store.has(msg.getId()) to skip duplicate IDs
        // 2. Assign next seq and persist via store.append(msg)
        // 3. Push msg to recipient's active session(s) if online (non-blocking / isolated failures)
        // 4. Update live metrics (totals, msgs/sec, bytes, latency)
        // 5. Return ack with the assigned seq
        String msgId = (msg != null) ? msg.getId() : null;
        return Message.ack(msgId, 0L);
    }

    @Override
    public List<Message> sync(Session session, long lastSeq) {
        // TODO (Person 1):
        // 1. Query store.since(session.getUser(), lastSeq)
        // 2. Push missed messages in ascending seq order via session.send(...)
        // 3. Return the replayed list
        return Collections.emptyList();
    }

    @Override
    public Map<String, Object> stats() {
        // TODO (Person 1): compute real-time metrics from active sessions and counters
        Map<String, Object> snapshot = new LinkedHashMap<String, Object>();
        snapshot.put("active_connections", 0);
        snapshot.put("messages_per_sec", 0.0);
        snapshot.put("total_messages", 0L);
        snapshot.put("total_bytes", 0L);
        snapshot.put("avg_latency_ms", 0.0);
        return snapshot;
    }
}
