package server.core;

import java.util.List;
import java.util.Map;
import java.util.function.Consumer;

/**
 * Agreed Core API contract between Person 1 (Server Core), Person 2 (Protocol
 * Adapters), and Person 4 (Stats page).
 *
 * Protocol adapters only translate wire formats (WebSocket JSON or HTTP
 * long-poll) into calls on this interface; all deduplication, sequencing,
 * routing, replay, and metrics tracking live behind it.
 *
 * Agreed interface (Work Split Section 4):
 * - core.connect(user, send_fn) -> session
 * - core.disconnect(session)
 * - core.submit(session, msg)      # dedupe, assign seq, store, route, ack
 * - core.sync(session, last_seq)   # replay missed messages in order
 * - core.stats() -> dict           # connections, msgs/sec, totals, bytes, latency
 */
public interface ServerCore {

    /**
     * Registers a connected client session with the server core.
     *
     * @param user   username of the connecting client
     * @param sendFn callback used by the core to push messages to this client
     * @return a newly created {@link Session} handle
     */
    Session connect(String user, Consumer<Message> sendFn);

    /**
     * Gracefully removes a client session when its socket closes or times out,
     * leaving all other active sessions unaffected.
     *
     * @param session the session to remove
     */
    void disconnect(Session session);

    /**
     * Processes an outgoing chat message from a connected client:
     * deduplicates by message ID, assigns the next sequence number, persists
     * the message via {@link MessageStore}, pushes it to the recipient if
     * online, and returns an acknowledgment {@link Message}.
     *
     * @param session the sender's active session
     * @param msg     the incoming chat message
     * @return an {@code ack} message containing the message ID and assigned {@code seq}
     */
    Message submit(Session session, Message msg);

    /**
     * Replays all messages for the session's user whose sequence number is
     * strictly greater than {@code lastSeq}, in ascending {@code seq} order.
     *
     * @param session the reconnecting or polling client's session
     * @param lastSeq the last sequence number already seen by the client
     * @return ordered list of replayed messages
     */
    List<Message> sync(Session session, long lastSeq);

    /**
     * Returns a snapshot of live server metrics for the {@code /stats} page.
     *
     * Expected keys:
     * - {@code "active_connections"} (Integer)
     * - {@code "messages_per_sec"}   (Double)
     * - {@code "total_messages"}     (Long)
     * - {@code "total_bytes"}        (Long)
     * - {@code "avg_latency_ms"}     (Double)
     *
     * @return map of metric names to current values
     */
    Map<String, Object> stats();
}
