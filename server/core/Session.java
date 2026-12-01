package server.core;

import java.util.Objects;
import java.util.UUID;
import java.util.function.Consumer;

/**
 * Represents an active client connection registered with the server core.
 *
 * Protocol adapters (WebSocket or HTTP long-poll) pass a send callback when
 * calling {@link ServerCore#connect(String, Consumer)}. The core uses that
 * callback to push messages to the client without knowing which wire protocol
 * is being used.
 */
public class Session {

    private final String sessionId;
    private final String user;
    private final Consumer<Message> sendFn;
    private final long connectedAtMs;

    /**
     * Creates a new session with a generated unique session ID.
     *
     * @param user   authenticated/connected username
     * @param sendFn callback provided by the protocol adapter to deliver a
     *               {@link Message} to this client
     */
    public Session(String user, Consumer<Message> sendFn) {
        this.sessionId = UUID.randomUUID().toString();
        this.user = Objects.requireNonNull(user, "user must not be null");
        this.sendFn = Objects.requireNonNull(sendFn, "sendFn must not be null");
        this.connectedAtMs = System.currentTimeMillis();
    }

    public String getSessionId() {
        return sessionId;
    }

    public String getUser() {
        return user;
    }

    public Consumer<Message> getSendFn() {
        return sendFn;
    }

    public long getConnectedAtMs() {
        return connectedAtMs;
    }

    /**
     * Pushes a message to this client using the protocol adapter's callback.
     *
     * @param msg the message to send
     */
    public void send(Message msg) {
        sendFn.accept(msg);
    }

    @Override
    public boolean equals(Object o) {
        if (this == o) {
            return true;
        }
        if (!(o instanceof Session)) {
            return false;
        }
        Session other = (Session) o;
        return sessionId.equals(other.sessionId);
    }

    @Override
    public int hashCode() {
        return sessionId.hashCode();
    }

    @Override
    public String toString() {
        return "Session{sessionId='" + sessionId + "', user='" + user + "'}";
    }
}
