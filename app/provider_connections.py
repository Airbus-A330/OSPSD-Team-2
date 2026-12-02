"""Owner-scoped encrypted persistence for provider credentials."""

from dataclasses import dataclass, field
from pathlib import Path
import os
import sqlite3
import time
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True)
class ProviderConnection:
    """A provider connection and its opaque, recoverable credential payload."""

    account_id: str
    scopes: str
    expires_at: int | None
    credential: bytes = field(repr=False)


def connection_needs_attention(provider: str, connection: ProviderConnection) -> bool:
    """Identify connections that cannot be used without a new authorization."""
    return not connection.account_id.strip() or (
        provider == "issue_tracker"
        and connection.expires_at is not None
        and connection.expires_at <= int(time.time())
    )


class ProviderConnectionStore:
    """Persist encrypted connections with a key supplied outside the database."""

    def __init__(self, database: Path, key: bytes) -> None:
        self._database = database
        self._cipher = AESGCM(key)
        with sqlite3.connect(self._database) as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS provider_connections (
                    owner TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    account_id TEXT NOT NULL,
                    scopes TEXT NOT NULL,
                    expires_at INTEGER,
                    nonce BLOB NOT NULL,
                    credential BLOB NOT NULL,
                    PRIMARY KEY (owner, provider)
                )"""
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS connection_sets (set_id TEXT PRIMARY KEY, owner TEXT NOT NULL UNIQUE)"
            )

    def connection_set(self, owner: str) -> str:
        """Return the current set ID, which changes whenever connections change."""
        if not owner:
            raise ValueError("Owner is required")
        with sqlite3.connect(self._database) as connection:
            connection.execute(
                "INSERT OR IGNORE INTO connection_sets VALUES (?, ?)",
                (uuid4().hex, owner),
            )
            row = connection.execute(
                "SELECT set_id FROM connection_sets WHERE owner = ?", (owner,)
            ).fetchone()
        if row is None:
            raise RuntimeError("Connection set could not be created")
        return str(row[0])

    def permission(self, owner: str, connection_set_id: str) -> bool:
        """Check ownership of a connection set without revealing its contents."""
        with sqlite3.connect(self._database) as connection:
            row = connection.execute(
                "SELECT 1 FROM connection_sets WHERE owner = ? AND set_id = ?",
                (owner, connection_set_id),
            ).fetchone()
        return row is not None

    @staticmethod
    def _associated_data(owner: str, provider: str) -> bytes:
        if not owner or not provider or "\0" in owner or "\0" in provider:
            raise ValueError("Owner and provider must be nonempty identifiers")
        return f"{owner}\0{provider}".encode("utf-8")

    def connect(self, owner: str, provider: str, value: ProviderConnection) -> None:
        """Create or replace an owner's provider connection."""
        associated_data = self._associated_data(owner, provider)
        nonce = os.urandom(12)
        ciphertext = self._cipher.encrypt(nonce, value.credential, associated_data)
        with sqlite3.connect(self._database) as connection:
            connection.execute(
                """INSERT INTO provider_connections
                   (owner, provider, account_id, scopes, expires_at, nonce, credential)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(owner, provider) DO UPDATE SET
                     account_id=excluded.account_id, scopes=excluded.scopes,
                     expires_at=excluded.expires_at, nonce=excluded.nonce,
                     credential=excluded.credential""",
                (
                    owner,
                    provider,
                    value.account_id,
                    value.scopes,
                    value.expires_at,
                    nonce,
                    ciphertext,
                ),
            )
            connection.execute(
                "UPDATE connection_sets SET set_id = ? WHERE owner = ?",
                (uuid4().hex, owner),
            )

    def get(self, owner: str, provider: str) -> ProviderConnection | None:
        """Return only the requested owner's connection, if connected."""
        associated_data = self._associated_data(owner, provider)
        with sqlite3.connect(self._database) as connection:
            row = connection.execute(
                """SELECT account_id, scopes, expires_at, nonce, credential
                   FROM provider_connections WHERE owner = ? AND provider = ?""",
                (owner, provider),
            ).fetchone()
        if row is None:
            return None
        return ProviderConnection(
            account_id=row[0],
            scopes=row[1],
            expires_at=row[2],
            credential=self._cipher.decrypt(row[3], row[4], associated_data),
        )

    def disconnect(self, owner: str, provider: str) -> bool:
        """Delete the owner's stored credential and report whether it existed."""
        self._associated_data(owner, provider)
        with sqlite3.connect(self._database) as connection:
            result = connection.execute(
                "DELETE FROM provider_connections WHERE owner = ? AND provider = ?",
                (owner, provider),
            )
            if result.rowcount:
                connection.execute(
                    "UPDATE connection_sets SET set_id = ? WHERE owner = ?",
                    (uuid4().hex, owner),
                )
            return result.rowcount == 1
