package server.storage;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.sql.*;
import java.util.Base64;

public class UserStore {

    private final Connection conn;
    private final SecureRandom rng = new SecureRandom();

    public UserStore(String dbPath) throws SQLException {
        this.conn = DriverManager.getConnection("jdbc:sqlite:" + dbPath);
        try (Statement st = conn.createStatement()) {
            st.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    salt     TEXT NOT NULL,
                    hash     TEXT NOT NULL
                )
            """);
        }
    }

    public synchronized boolean register(String username, String password) {
        if (usernameExists(username)) return false;
        byte[] saltBytes = new byte[16];
        rng.nextBytes(saltBytes);
        String salt = Base64.getEncoder().encodeToString(saltBytes);
        String hash = hash(password, saltBytes);
        try (PreparedStatement ps = conn.prepareStatement(
                "INSERT INTO users(username, salt, hash) VALUES (?,?,?)")) {
            ps.setString(1, username);
            ps.setString(2, salt);
            ps.setString(3, hash);
            ps.executeUpdate();
            return true;
        } catch (SQLException e) {
            throw new RuntimeException("register failed", e);
        }
    }

    public synchronized boolean authenticate(String username, String password) {
        try (PreparedStatement ps = conn.prepareStatement(
                "SELECT salt, hash FROM users WHERE username = ?")) {
            ps.setString(1, username);
            try (ResultSet rs = ps.executeQuery()) {
                if (!rs.next()) return false;
                byte[] saltBytes = Base64.getDecoder().decode(rs.getString("salt"));
                String expected = rs.getString("hash");
                return expected.equals(hash(password, saltBytes));
            }
        } catch (SQLException e) {
            throw new RuntimeException("authenticate failed", e);
        }
    }

    public synchronized boolean usernameExists(String username) {
        try (PreparedStatement ps = conn.prepareStatement(
                "SELECT 1 FROM users WHERE username = ?")) {
            ps.setString(1, username);
            try (ResultSet rs = ps.executeQuery()) { return rs.next(); }
        } catch (SQLException e) {
            throw new RuntimeException("usernameExists failed", e);
        }
    }

    private String hash(String password, byte[] salt) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            md.update(salt);
            byte[] digest = md.digest(password.getBytes("UTF-8"));
            return Base64.getEncoder().encodeToString(digest);
        } catch (NoSuchAlgorithmException | java.io.UnsupportedEncodingException e) {
            throw new RuntimeException("hashing failed", e);
        }
    }
}