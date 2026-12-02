"""Single-use, encrypted server-side provider authorization attempts."""

from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True)
class OAuthAttempt:
    """A validated authorization attempt, bound to its initiating owner."""

    owner: str
    provider: str
    verifier: str = field(repr=False)


class OAuthStateStore:
    """Store short-lived OAuth attempts with atomic single-use consumption."""

    def __init__(self, database: Path, key: bytes) -> None:
        self._database = database
        self._cipher = AESGCM(key)
        with sqlite3.connect(database) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS oauth_attempts (
                state_hash BLOB PRIMARY KEY, owner TEXT NOT NULL, provider TEXT NOT NULL,
                created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL,
                nonce BLOB NOT NULL, verifier BLOB NOT NULL
            )""")

    def create(
        self, owner: str, provider: str, *, now: int | None = None
    ) -> tuple[str, str]:
        """Create a five-minute attempt and return its state and PKCE verifier."""
        if not owner or not provider:
            raise ValueError("Owner and provider are required")
        current = int(time.time()) if now is None else now
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(state.encode()).digest()
        nonce = os.urandom(12)
        encrypted = self._cipher.encrypt(nonce, verifier.encode(), digest)
        with sqlite3.connect(self._database) as db:
            db.execute("DELETE FROM oauth_attempts WHERE expires_at <= ?", (current,))
            db.execute(
                "INSERT INTO oauth_attempts VALUES (?, ?, ?, ?, ?, ?, ?)",
                (digest, owner, provider, current, current + 300, nonce, encrypted),
            )
        return state, verifier

    def consume(
        self, state: str, provider: str, *, now: int | None = None
    ) -> OAuthAttempt:
        """Consume an unexpired state once, rejecting wrong-provider callbacks."""
        if not state or len(state) > 256:
            raise ValueError("Invalid authorization attempt")
        current = int(time.time()) if now is None else now
        digest = hashlib.sha256(state.encode()).digest()
        with sqlite3.connect(self._database) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT owner, provider, expires_at, nonce, verifier FROM oauth_attempts WHERE state_hash=?",
                (digest,),
            ).fetchone()
            if row is None or row[1] != provider or row[2] <= current:
                raise ValueError("Invalid authorization attempt")
            db.execute("DELETE FROM oauth_attempts WHERE state_hash=?", (digest,))
        verifier = self._cipher.decrypt(row[3], row[4], digest).decode()
        return OAuthAttempt(row[0], row[1], verifier)
