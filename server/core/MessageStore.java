package server.core;

import java.util.List;

/**
 * Agreed persistence contract between Person 1 (Server Core) and Person 4
 * (Storage).
 *
 * Person 1 first implements this interface using an in-memory store so the
 * core can run independently; Person 4 later drops in a SQLite-backed
 * implementation behind the exact same interface.
 *
 * Agreed interface (Work Split Section 4):
 * - store.append(msg) -> seq
 * - store.since(user, seq) -> list
 * - store.has(id) -> bool
 */
public interface MessageStore {

    /**
     * Assigns the next sequence number (if not already assigned), persists the
     * message, and returns its assigned sequence number.
     *
     * @param msg the message to store
     * @return the monotonically increasing sequence number assigned to the message
     */
    long append(Message msg);

    /**
     * Returns all stored messages addressed to (or involving) {@code user}
     * with a sequence number strictly greater than {@code seq}, ordered by
     * ascending {@code seq}.
     *
     * @param user the username requesting missed messages
     * @param seq  the last sequence number already seen by the client
     * @return ordered list of missed messages
     */
    List<Message> since(String user, long seq);

    /**
     * Checks whether a message with the given client-generated UUID has
     * already been stored (used for duplicate suppression).
     *
     * @param id client-generated UUID
     * @return {@code true} if the message ID already exists in the store
     */
    boolean has(String id);
}
