package server.storage;

import server.core.Message;
import server.core.MessageStore;

import java.sql.*;
import java.util.ArrayList;
import java.util.List;

public class SqliteMessageStore implements MessageStore {

    private final Connection conn;

    public SqliteMessageStore(String dbPath) throws SQLException {
        this.conn = DriverManager.getConnection("jdbc:sqlite:" + dbPath);
        initSchema();
    }

    private void initSchema() throws SQLException {
        try (Statement st = conn.createStatement()) {
            st.execute("""
                CREATE TABLE IF NOT EXISTS messages (
                    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
                    id        TEXT UNIQUE NOT NULL,
                    v         INTEGER NOT NULL,
                    type      TEXT NOT NULL,
                    sender    TEXT NOT NULL,
                    recipient TEXT,
                    ts        INTEGER NOT NULL,
                    body      TEXT
                )
            """);
            st.execute("CREATE INDEX IF NOT EXISTS idx_recipient_seq ON messages(recipient, seq)");
        }
    }

    @Override
    public synchronized long append(Message msg) {
        // If the id already exists, return its existing seq (idempotent).
        Long existing = findSeqById(msg.getId());
        if (existing != null) return existing;

        String sql = "INSERT INTO messages(v, id, type, sender, recipient, ts, body) VALUES (?,?,?,?,?,?,?)";
        try (PreparedStatement ps = conn.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS)) {
            ps.setInt(1, msg.getV());
            ps.setString(2, msg.getId());
            ps.setString(3, msg.getType());
            ps.setString(4, msg.getFrom());
            ps.setString(5, msg.getTo());
            ps.setLong(6, msg.getTs());
            ps.setString(7, msg.getBody());
            ps.executeUpdate();
            try (ResultSet rs = ps.getGeneratedKeys()) {
                if (rs.next()) return rs.getLong(1);
            }
            throw new SQLException("Insert succeeded but no seq returned");
        } catch (SQLException e) {
            throw new RuntimeException("append failed", e);
        }
    }

    @Override
    public synchronized List<Message> since(String user, long seq) {
        String sql = "SELECT * FROM messages WHERE recipient = ? AND seq > ? ORDER BY seq ASC";
        List<Message> out = new ArrayList<>();
        try (PreparedStatement ps = conn.prepareStatement(sql)) {
            ps.setString(1, user);
            ps.setLong(2, seq);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) out.add(mapRow(rs));
            }
        } catch (SQLException e) {
            throw new RuntimeException("since failed", e);
        }
        return out;
    }

    @Override
    public synchronized boolean has(String id) {
        return findSeqById(id) != null;
    }

    private Long findSeqById(String id) {
        if (id == null) return null;
        try (PreparedStatement ps = conn.prepareStatement("SELECT seq FROM messages WHERE id = ?")) {
            ps.setString(1, id);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next() ? rs.getLong(1) : null;
            }
        } catch (SQLException e) {
            throw new RuntimeException("findSeqById failed", e);
        }
    }

    private Message mapRow(ResultSet rs) throws SQLException {
        Message m = new Message(
                rs.getInt("v"),
                rs.getString("type"),
                rs.getString("id"),
                rs.getString("sender"),
                rs.getString("recipient"),
                rs.getLong("seq"),
                rs.getLong("ts"),
                rs.getString("body")
        );
        return m;
    }

    public void close() throws SQLException {
        conn.close();
    }
}