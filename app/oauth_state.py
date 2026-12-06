"""Single-use, encrypted server-side provider authorization attempts."""

from dataclasses import dataclass, field
import hashlib
import os
from app.database import Connection, Target, transaction, initialize_schema
import secrets
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True)
class OAuthAttempt:
    """A validated authorization attempt, bound to its initiating owner."""

    owner: str
    provider: str
    verifier: str = field(repr=False)
    bucket: str = ""
    revision: str = ""


class OAuthStateStore:
    """Store short-lived OAuth attempts with atomic single-use consumption."""

    def __init__(self, database: Target, key: bytes) -> None:
        self._database = database
        self._cipher = AESGCM(key)
        initialize_schema(database, self._schema)

    @staticmethod
    def _schema(db: Connection) -> None:
        db.execute("""CREATE TABLE IF NOT EXISTS oauth_attempts (
            state_hash BYTEA PRIMARY KEY, owner TEXT NOT NULL, provider TEXT NOT NULL,
            created_at BIGINT NOT NULL, expires_at BIGINT NOT NULL,
            nonce BYTEA NOT NULL, verifier BYTEA NOT NULL
        )""")

    def create(
        self,
        owner: str,
        provider: str,
        *,
        bucket: str = "",
        revision: str = "",
        now: int | None = None,
    ) -> tuple[str, str]:
        """Create a five-minute attempt and return its state and PKCE verifier."""
        if not owner or not provider:
            raise ValueError("Owner and provider are required")
        current = int(time.time()) if now is None else now
        state = secrets.token_urlsafe(32)
        if provider == "storage_team6":
            state = "gcs." + state
        verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(state.encode()).digest()
        nonce = os.urandom(12)
        payload = "\0".join((verifier, bucket, revision)) if bucket else verifier
        encrypted = self._cipher.encrypt(nonce, payload.encode(), digest)
        with transaction(self._database) as db:
            db.execute("DELETE FROM oauth_attempts WHERE expires_at <= $1", (current,))
            db.execute(
                "INSERT INTO oauth_attempts VALUES ($1, $2, $3, $4, $5, $6, $7)",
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
        with transaction(self._database) as db:
            row = db.execute(
                "DELETE FROM oauth_attempts WHERE state_hash=$1 AND provider=$2 AND expires_at>$3 RETURNING owner, nonce, verifier",
                (digest, provider, current),
            ).fetchone()
            if row is None:
                raise ValueError("Invalid authorization attempt")
        payload = self._cipher.decrypt(row[1], row[2], digest).decode()
        verifier, _, target = payload.partition("\0")
        bucket, _, revision = target.partition("\0")
        return OAuthAttempt(row[0], provider, verifier, bucket, revision)
