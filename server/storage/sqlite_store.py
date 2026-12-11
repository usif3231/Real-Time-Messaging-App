"""
SQLite-backed implementation of ``MessageStore`` (Person 4).

Persists all chat messages to a local SQLite database so message history
survives server restarts and can be retrieved when a user logs in from
any device.
"""

import math
import os
import sqlite3
import threading
import uuid
from typing import Any

from server.core.store import MessageStore


class SqliteMessageStore(MessageStore):
    """Thread-safe SQLite implementation of Person 1's ``MessageStore`` interface."""

    def __init__(self, db_path: str = "chat.db") -> None:
        if not isinstance(db_path, str) or not db_path.strip():
            raise ValueError("db_path must be a non-empty string")
        clean_path = db_path.strip()
        is_memory = clean_path == ":memory:" or clean_path.startswith("file:")
        if not is_memory:
            parent = os.path.dirname(clean_path)
            if parent:
                os.makedirs(parent, exist_ok=True)

        self._lock = threading.Lock()
        self._closed = False
        self._is_memory = is_memory
        self._conn = sqlite3.connect(clean_path, check_same_thread=False, uri=clean_path.startswith("file:"))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        """Configures SQLite pragmas and creates the messages table and indexes."""
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA busy_timeout = 5000")
            if not self._is_memory:
                # WAL allows concurrent reads and writes across shared connections.
                cur.execute("PRAGMA journal_mode = WAL")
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
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            row = cur.execute("SELECT value FROM meta WHERE key = 'db_id'").fetchone()
            if row is not None and row["value"]:
                self._db_id = str(row["value"])
            else:
                self._db_id = str(uuid.uuid4())
                cur.execute(
                    "INSERT INTO meta(key, value) VALUES ('db_id', ?)",
                    (self._db_id,),
                )
            self._conn.commit()

    @property
    def db_id(self) -> str:
        """Returns this database file's unique instance UUID (changes when DB is reset)."""
        return self._db_id

    def append(self, msg: dict[str, Any]) -> int:
        """
        Persists ``msg`` and returns its server-assigned sequence number.

        Idempotent by UUID: if ``msg["id"]`` already exists, no duplicate row is
        inserted and the original ``seq`` is returned. Updates ``msg["seq"]``.
        """
        if not isinstance(msg, dict):
            raise TypeError("msg must be a dict")
        raw_id = msg.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise ValueError("msg['id'] must be a non-empty string")
        raw_type = msg.get("type")
        if not isinstance(raw_type, str) or not raw_type.strip():
            raise ValueError("msg['type'] must be a non-empty string")
        raw_sender = msg.get("from")
        if not isinstance(raw_sender, str) or not raw_sender.strip():
            raise ValueError("msg['from'] must be a non-empty string")

        msg_id = raw_id.strip()
        msg_type = raw_type.strip()
        sender = raw_sender.strip()

        raw_to = msg.get("to")
        recipient = raw_to.strip() or None if isinstance(raw_to, str) else None

        raw_v = msg.get("v", 1)
        version = (
            1
            if isinstance(raw_v, bool) or not isinstance(raw_v, (int, float)) or not math.isfinite(raw_v)
            else int(raw_v)
        )

        raw_ts = msg.get("ts", 0)
        ts = (
            0
            if isinstance(raw_ts, bool) or not isinstance(raw_ts, (int, float)) or not math.isfinite(raw_ts)
            else int(raw_ts)
        )

        raw_body = msg.get("body", "")
        body = "" if raw_body is None else str(raw_body)

        with self._lock:
            existing = self._find_seq_by_id_locked(msg_id)
            if existing is not None:
                msg["seq"] = existing
                return existing

            try:
                cur = self._conn.execute(
                    """
                    INSERT INTO messages(v, id, type, sender, recipient, ts, body)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (version, msg_id, msg_type, sender, recipient, ts, body),
                )
                self._conn.commit()
            except sqlite3.IntegrityError:
                # Another connection inserted the same UUID concurrently.
                self._conn.rollback()
                existing = self._find_seq_by_id_locked(msg_id)
                if existing is None:
                    raise
                msg["seq"] = existing
                return existing

            if cur.lastrowid is None:
                raise sqlite3.DatabaseError("SQLite INSERT did not produce a rowid")
            assigned_seq = int(cur.lastrowid)
            msg["seq"] = assigned_seq
            return assigned_seq

    def since(self, user: str, seq: int) -> list[dict[str, Any]]:
        """
        Returns all messages sent to OR sent by ``user`` with ``seq > given seq``,
        ordered by ascending ``seq`` (enables full history on any device).
        """
        if isinstance(seq, bool) or not isinstance(seq, int):
            raise TypeError("seq must be an int")
        if not isinstance(user, str) or not user.strip():
            return []

        clean_user = user.strip()
        cursor = max(0, seq)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT seq, id, v, type, sender, recipient, ts, body
                FROM messages
                WHERE (recipient = ? OR sender = ?) AND seq > ?
                ORDER BY seq ASC
                """,
                (clean_user, clean_user, cursor),
            ).fetchall()

        return [self._row_to_message(r) for r in rows]

    def has(self, msg_id: str) -> bool:
        """Returns True if a message with UUID ``msg_id`` already exists."""
        if not isinstance(msg_id, str) or not msg_id.strip():
            return False
        with self._lock:
            return self._find_seq_by_id_locked(msg_id.strip()) is not None

    def __len__(self) -> int:
        """Returns the total number of unique messages stored."""
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM messages").fetchone()
            return int(row["cnt"]) if row is not None else 0

    def close(self) -> None:
        """Idempotently closes the underlying SQLite connection."""
        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True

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
            "body": row["body"] if row["body"] is not None else "",
        }
