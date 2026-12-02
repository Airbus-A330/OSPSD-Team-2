"""Google identity verification and durable revocable application sessions."""

from dataclasses import dataclass, field
import hashlib
import secrets
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

from google.auth.transport import requests as google_requests
from google.oauth2 import id_token


@dataclass(frozen=True)
class Session:
    """One bearer credential and its server-enforced expiration."""

    token: str = field(repr=False)
    expires_at: int


class IdentityStore:
    """Persist stable Google identities and hashed revocable sessions."""

    def __init__(self, database: Path) -> None:
        self._database = database
        database.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(database) as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY, google_subject TEXT UNIQUE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash BLOB PRIMARY KEY, user_id TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id)
                );
                """
            )

    def create_session(self, subject: str, *, expires_at: int) -> Session:
        """Create a session after the caller has verified the Google subject."""
        if not subject or expires_at <= int(time.time()):
            raise ValueError("Invalid subject or session expiration")
        token = secrets.token_urlsafe(32)
        with sqlite3.connect(self._database) as connection:
            connection.execute(
                "INSERT OR IGNORE INTO users VALUES (?, ?)", (uuid4().hex, subject)
            )
            row = connection.execute(
                "SELECT user_id FROM users WHERE google_subject = ?", (subject,)
            ).fetchone()
            if row is None:
                raise RuntimeError("Failed to create user")
            connection.execute(
                "INSERT INTO sessions VALUES (?, ?, ?)",
                (self._digest(token), row[0], expires_at),
            )
        return Session(token=token, expires_at=expires_at)

    @staticmethod
    def _digest(token: str) -> bytes:
        return hashlib.sha256(token.encode("utf-8")).digest()

    def authenticate(self, token: str, *, now: int | None = None) -> str | None:
        """Resolve an unexpired session to its stable internal user ID."""
        if not token or len(token) > 256:
            return None
        with sqlite3.connect(self._database) as connection:
            row = connection.execute(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (self._digest(token), int(time.time()) if now is None else now),
            ).fetchone()
        return str(row[0]) if row else None

    def revoke(self, token: str) -> None:
        """Revoke a session immediately, including across process restarts."""
        if not token or len(token) > 256:
            return
        with sqlite3.connect(self._database) as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = ?", (self._digest(token),)
            )


def verify_google_identity(credential: str, client_id: str) -> str:
    """Validate a Google ID token and return its stable subject."""
    if not client_id:
        raise ValueError("Google client ID is required")
    claims = id_token.verify_oauth2_token(
        credential, google_requests.Request(), audience=client_id
    )
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        raise ValueError("Google identity has no subject")
    return subject
