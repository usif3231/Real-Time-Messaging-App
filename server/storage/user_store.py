"""
SQLite-backed user account store for Extra Feature 1 (Person 4).

Supports user registration and login with per-user random 16-byte salts,
SHA-256 hashing, and constant-time digest comparison.
"""

import base64
import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
from typing import Any


class UserStore:
    """Thread-safe SQLite store for user registration and authentication."""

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
        self._conn = sqlite3.connect(clean_path, check_same_thread=False, uri=clean_path.startswith("file:"))
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout = 5000")
            if not is_memory:
                self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    username TEXT PRIMARY KEY,
                    salt     TEXT NOT NULL,
                    hash     TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def register(self, username: str, password: str) -> bool:
        """
        Registers a new account with a random 16-byte salt and SHA-256 hash.

        Returns False if inputs are empty/blank or the username already exists.
        """
        if (
            not isinstance(username, str)
            or not username.strip()
            or not isinstance(password, str)
            or not password
        ):
            return False

        clean_user = username.strip()
        with self._lock:
            if self._exists_locked(clean_user):
                return False

            salt_bytes = secrets.token_bytes(16)
            digest_bytes = self._hash_bytes(password, salt_bytes)
            salt_b64 = base64.b64encode(salt_bytes).decode("ascii")
            hash_b64 = base64.b64encode(digest_bytes).decode("ascii")

            try:
                self._conn.execute(
                    "INSERT INTO users(username, salt, hash) VALUES (?, ?, ?)",
                    (clean_user, salt_b64, hash_b64),
                )
                self._conn.commit()
                return True
            except sqlite3.IntegrityError:
                # Another connection registered the same username concurrently.
                self._conn.rollback()
                return False

    def authenticate(self, username: str, password: str) -> bool:
        """Verifies user credentials using constant-time digest comparison."""
        if (
            not isinstance(username, str)
            or not username.strip()
            or not isinstance(password, str)
            or not password
        ):
            return False

        clean_user = username.strip()
        with self._lock:
            row = self._conn.execute(
                "SELECT salt, hash FROM users WHERE username = ?",
                (clean_user,),
            ).fetchone()
            if row is None:
                return False

            try:
                salt_bytes = base64.b64decode(row["salt"], validate=True)
                expected_bytes = base64.b64decode(row["hash"], validate=True)
            except (ValueError, TypeError):
                return False

            actual_bytes = self._hash_bytes(password, salt_bytes)
            return hmac.compare_digest(expected_bytes, actual_bytes)

    def username_exists(self, username: str) -> bool:
        """Returns True if ``username`` is already registered."""
        if not isinstance(username, str) or not username.strip():
            return False
        with self._lock:
            return self._exists_locked(username.strip())

    def list_users(self) -> list[str]:
        """Returns all registered usernames sorted alphabetically."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT username FROM users ORDER BY username ASC"
            ).fetchall()
            return [str(r["username"]) for r in rows]

    def __len__(self) -> int:
        """Returns the total number of registered accounts."""
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            return int(row["cnt"]) if row is not None else 0

    def close(self) -> None:
        """Idempotently closes the underlying SQLite connection."""
        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True

    def __enter__(self) -> "UserStore":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def _exists_locked(self, username: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        return row is not None

    @staticmethod
    def _hash_bytes(password: str, salt: bytes) -> bytes:
        return hashlib.sha256(salt + password.encode("utf-8")).digest()
