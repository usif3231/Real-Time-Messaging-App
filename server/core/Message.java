package server.core;

/**
 * Represents a single protocol message shared across both application-layer
 * protocols (WebSocket and HTTP) and the server core.
 *
 * Agreed JSON wire format (Work Split Section 2):
 * {
 *   "v": 1,
 *   "type": "msg",
 *   "id": "9f1c2e7a-4b1d-4c8e-9a3f-2d7e5b6c1a40",
 *   "from": "alice",
 *   "to": "bob",
 *   "seq": 42,
 *   "ts": 1764000000,
 *   "body": "hi"
 * }
 */
public class Message {

    /** Current protocol version. */
    public static final int PROTOCOL_VERSION = 1;

    /** Supported message types defined in the agreed message format. */
    public static final String TYPE_HELLO = "hello";
    public static final String TYPE_MSG = "msg";
    public static final String TYPE_ACK = "ack";
    public static final String TYPE_SYNC = "sync";
    public static final String TYPE_ERROR = "error";

    private int v;
    private String type;
    private String id;
    private String from;
    private String to;
    private long seq;
    private long ts;
    private String body;

    /**
     * Default constructor initialized to the current protocol version.
     */
    public Message() {
        this.v = PROTOCOL_VERSION;
    }

    /**
     * Full constructor for building a complete message object.
     *
     * @param v    protocol version (currently 1)
     * @param type message type ("hello", "msg", "ack", "sync", or "error")
     * @param id   client-generated UUID for deduplication
     * @param from sender username
     * @param to   recipient username
     * @param seq  server-assigned monotonically increasing sequence number
     * @param ts   Unix timestamp in seconds
     * @param body message payload (chat text or error reason)
     */
    public Message(int v, String type, String id, String from, String to, long seq, long ts, String body) {
        this.v = v;
        this.type = type;
        this.id = id;
        this.from = from;
        this.to = to;
        this.seq = seq;
        this.ts = ts;
        this.body = body;
    }

    /**
     * Helper factory for creating a server-to-client acknowledgment message.
     *
     * @param messageId the client-generated UUID being acknowledged
     * @param seq       the sequence number assigned by the server
     * @return a populated "ack" Message
     */
    public static Message ack(String messageId, long seq) {
        long nowSeconds = System.currentTimeMillis() / 1000L;
        return new Message(PROTOCOL_VERSION, TYPE_ACK, messageId, "server", null, seq, nowSeconds, "");
    }

    public int getV() {
        return v;
    }

    public void setV(int v) {
        this.v = v;
    }

    public String getType() {
        return type;
    }

    public void setType(String type) {
        this.type = type;
    }

    public String getId() {
        return id;
    }

    public void setId(String id) {
        this.id = id;
    }

    public String getFrom() {
        return from;
    }

    public void setFrom(String from) {
        this.from = from;
    }

    public String getTo() {
        return to;
    }

    public void setTo(String to) {
        this.to = to;
    }

    public long getSeq() {
        return seq;
    }

    public void setSeq(long seq) {
        this.seq = seq;
    }

    public long getTs() {
        return ts;
    }

    public void setTs(long ts) {
        this.ts = ts;
    }

    public String getBody() {
        return body;
    }

    public void setBody(String body) {
        this.body = body;
    }

    @Override
    public String toString() {
        return "Message{"
                + "v=" + v
                + ", type='" + type + '\''
                + ", id='" + id + '\''
                + ", from='" + from + '\''
                + ", to='" + to + '\''
                + ", seq=" + seq
                + ", ts=" + ts
                + ", body='" + body + '\''
                + '}';
    }
}
