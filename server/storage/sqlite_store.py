"""
SQLite-backed implementation of ``MessageStore`` (Person 4).

Persists all chat messages to a local SQLite database so message history
survives server restarts and can be retrieved when a user logs in from
any device.
"""

import sqlite3
import threading
from typing import Any

from server.core.store import MessageStore


class SqliteMessageStore(MessageStore):
    """Thread-safe SQLite implementation of Person 1's ``MessageStore`` interface."""

    def __init__(self, db_path: str = "chat.db") -> None:
        if not isinstance(db_path, str) or not db_path.strip():
            raise ValueError("db_path must be a non-empty string")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        """Configures busy_timeout and creates the messages table and indexes."""
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA busy_timeout = 5000")
            cur.execute(
                """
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
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_recipient_seq ON messages(recipient, seq)"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_sender_seq ON messages(sender, seq)"
            )
            self._conn.commit()

    def append(self, msg: dict[str, Any]) -> int:
        """
        Persists ``msg`` and returns its server-assigned sequence number.

        Idempotent by UUID: if ``msg["id"]`` already exists, no duplicate row is
        inserted and the original ``seq`` is returned. Updates ``msg["seq"]``.
        """
        if not isinstance(msg, dict):
            raise TypeError("msg must be a dict")
        msg_id = msg.get("id")
        if not isinstance(msg_id, str) or not msg_id.strip():
            raise ValueError("msg['id'] must be a non-empty string")
        msg_type = msg.get("type")
        if not isinstance(msg_type, str) or not msg_type.strip():
            raise ValueError("msg['type'] must be a non-empty string")
        sender = msg.get("from")
        if not isinstance(sender, str) or not sender.strip():
            raise ValueError("msg['from'] must be a non-empty string")

        with self._lock:
            existing = self._find_seq_by_id_locked(msg_id)
            if existing is not None:
                msg["seq"] = existing
                return existing

            cur = self._conn.execute(
                """
                INSERT INTO messages(v, id, type, sender, recipient, ts, body)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(msg.get("v", 1)),
                    msg_id,
                    msg_type,
                    sender,
                    msg.get("to"),
                    int(msg.get("ts", 0)),
                    msg.get("body", ""),
                ),
            )
            self._conn.commit()
            assigned_seq = int(cur.lastrowid)
            msg["seq"] = assigned_seq
            return assigned_seq

    def since(self, user: str, seq: int) -> list[dict[str, Any]]:
        """
        Returns all messages sent to OR sent by ``user`` with ``seq > given seq``,
        ordered by ascending ``seq`` (enables full history on any device).
        """
        if not isinstance(user, str) or not user.strip():
            return []

        with self._lock:
            rows = self._conn.execute(
                """
                SELECT seq, id, v, type, sender, recipient, ts, body
                FROM messages
                WHERE (recipient = ? OR sender = ?) AND seq > ?
                ORDER BY seq ASC
                """,
                (user, user, int(seq)),
            ).fetchall()

        return [self._row_to_message(r) for r in rows]

    def has(self, msg_id: str) -> bool:
        """Returns True if a message with UUID ``msg_id`` already exists."""
        if not isinstance(msg_id, str):
            return False
        with self._lock:
            return self._find_seq_by_id_locked(msg_id) is not None

    def close(self) -> None:
        """Closes the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "SqliteMessageStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _find_seq_by_id_locked(self, msg_id: str) -> int | None:
        row = self._conn.execute(
            "SELECT seq FROM messages WHERE id = ?",
            (msg_id,),
        ).fetchone()
        return int(row["seq"]) if row is not None else None

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "v": int(row["v"]),
            "type": row["type"],
            "id": row["id"],
            "from": row["sender"],
            "to": row["recipient"],
            "seq": int(row["seq"]),
            "ts": int(row["ts"]),
            "body": row["body"],
        }
