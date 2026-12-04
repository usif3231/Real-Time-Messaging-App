"""
SQLite-backed user account store for Extra Feature 1 (Person 4).

Supports user registration and login with per-user random 16-byte salts,
SHA-256 hashing, and constant-time digest comparison.
"""

import base64
import hashlib
import hmac
import secrets
import sqlite3
import threading
from typing import Any


class UserStore:
    """Thread-safe SQLite store for user registration and authentication."""

    def __init__(self, db_path: str = "chat.db") -> None:
        if not isinstance(db_path, str) or not db_path.strip():
            raise ValueError("db_path must be a non-empty string")
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA busy_timeout = 5000")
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

        with self._lock:
            if self._exists_locked(username):
                return False

            salt_bytes = secrets.token_bytes(16)
            digest_bytes = self._hash_bytes(password, salt_bytes)
            salt_b64 = base64.b64encode(salt_bytes).decode("ascii")
            hash_b64 = base64.b64encode(digest_bytes).decode("ascii")

            self._conn.execute(
                "INSERT INTO users(username, salt, hash) VALUES (?, ?, ?)",
                (username, salt_b64, hash_b64),
            )
            self._conn.commit()
            return True

    def authenticate(self, username: str, password: str) -> bool:
        """Verifies user credentials using constant-time digest comparison."""
        if (
            not isinstance(username, str)
            or not username.strip()
            or not isinstance(password, str)
            or not password
        ):
            return False

        with self._lock:
            row = self._conn.execute(
                "SELECT salt, hash FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None:
                return False

            salt_bytes = base64.b64decode(row["salt"])
            expected_bytes = base64.b64decode(row["hash"])
            actual_bytes = self._hash_bytes(password, salt_bytes)
            return hmac.compare_digest(expected_bytes, actual_bytes)

    def username_exists(self, username: str) -> bool:
        """Returns True if ``username`` is already registered."""
        if not isinstance(username, str) or not username.strip():
            return False
        with self._lock:
            return self._exists_locked(username)

    def close(self) -> None:
        """Closes the underlying SQLite connection."""
        with self._lock:
            self._conn.close()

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
