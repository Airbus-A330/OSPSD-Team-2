"""Owner-scoped encrypted persistence for provider credentials."""

from dataclasses import dataclass, field
from app.database import Connection, Target, Lock, transaction, initialize_schema
import os
import json
import re
import sqlite3
import time
from uuid import uuid4

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


# Legacy images authorize by comparing the supplied ID directly to connection_sets.set_id.
# A Team 6 approval must therefore never carry the raw ID that older Dropbox code accepts.
_CURRENT_SETS = """
    SELECT c.owner, CASE WHEN t.owner IS NULL THEN c.set_id ELSE 'team6.' || c.set_id END AS revision,
           CASE WHEN t.owner IS NULL THEN 'storage' ELSE 'storage_team6' END AS storage_key
    FROM connection_sets c LEFT JOIN team6_storage_selections t ON c.owner=t.owner
"""


@dataclass(frozen=True)
class ProviderConnection:
    """A provider connection and its opaque, recoverable credential payload."""

    account_id: str
    scopes: str
    expires_at: int | None
    credential: bytes = field(repr=False)
    status: str = "connected"


def connection_needs_attention(provider: str, connection: ProviderConnection) -> bool:
    """Return whether the workflow is missing credentials or a destination."""
    return not connection.account_id.strip() or connection_requires_reconnect(
        provider, connection
    )


def connection_requires_reconnect(
    provider: str, connection: ProviderConnection
) -> bool:
    """A new Trello grant can be valid before the owner selects a list."""
    if connection.status != "connected" or (
        provider != "issue_tracker" and not connection.account_id.strip()
    ):
        return True
    if (
        provider == "issue_tracker"
        and connection.expires_at is not None
        and connection.expires_at <= int(time.time())
    ):
        try:
            value = json.loads(connection.credential)
            refresh = value.get("refresh_token") if isinstance(value, dict) else None
            return not isinstance(refresh, str) or not refresh
        except (ValueError, UnicodeDecodeError):
            return True
    return False


class ProviderConnectionStore:
    """Persist encrypted connections with a key supplied outside the database."""

    def __init__(self, database: Target, key: bytes) -> None:
        self._database = database
        self._cipher = AESGCM(key)
        initialize_schema(database, self._schema)

    @staticmethod
    def _schema(connection: Connection) -> None:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS provider_connections (
                owner TEXT NOT NULL,
                provider TEXT NOT NULL,
                account_id TEXT NOT NULL,
                scopes TEXT NOT NULL,
                expires_at BIGINT,
                nonce BYTEA NOT NULL,
                credential BYTEA NOT NULL,
                status TEXT NOT NULL DEFAULT 'connected',
                PRIMARY KEY (owner, provider)
            )"""
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS connection_sets (set_id TEXT PRIMARY KEY, owner TEXT NOT NULL UNIQUE)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS team6_storage_selections (owner TEXT PRIMARY KEY)"
        )
        if not isinstance(connection, sqlite3.Connection):
            return
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(provider_connections)")
        }
        if "status" not in columns:
            connection.execute(
                "ALTER TABLE provider_connections ADD COLUMN status TEXT NOT NULL DEFAULT 'connected'"
            )

    def connection_set(self, owner: str) -> str:
        """Return the current set ID, which changes whenever connections change."""
        if not owner:
            raise ValueError("Owner is required")
        with transaction(self._database, lock=Lock.PROVIDER) as connection:
            connection.execute(
                "INSERT INTO connection_sets VALUES ($1, $2) ON CONFLICT (owner) DO NOTHING",
                (uuid4().hex, owner),
            )
            row = connection.execute(
                f"SELECT revision FROM ({_CURRENT_SETS}) AS sets WHERE owner=$1",
                (owner,),
            ).fetchone()
        if row is None:
            raise RuntimeError("Connection set could not be created")
        return str(row[0])

    def permission(self, owner: str, connection_set_id: str) -> bool:
        """Check ownership of a connection set without revealing its contents."""
        with transaction(self._database) as connection:
            row = connection.execute(
                f"SELECT 1 FROM ({_CURRENT_SETS}) AS sets WHERE owner=$1 AND revision=$2",
                (owner, connection_set_id),
            ).fetchone()
        return row is not None

    def owner_for_revision(self, revision: str) -> str | None:
        """Resolve the operator's current public revision for bucket provisioning."""
        with transaction(self._database) as db:
            row = db.execute(
                f"SELECT owner FROM ({_CURRENT_SETS}) AS sets WHERE revision=$1",
                (revision,),
            ).fetchone()
        return str(row[0]) if row else None

    def storage_destination(self, owner: str, revision: str) -> str:
        """Read the label and verify the exact owner/revision in one database snapshot."""
        with transaction(self._database) as db:
            row = db.execute(
                f"""
                SELECT sets.storage_key, grant_row.account_id FROM ({_CURRENT_SETS}) AS sets
                LEFT JOIN provider_connections grant_row
                  ON sets.owner=grant_row.owner AND sets.storage_key=grant_row.provider
                WHERE sets.owner=$1 AND sets.revision=$2
            """,
                (owner, revision),
            ).fetchone()
        if row is None:
            raise PermissionError("Connection set changed")
        if row[0] == "storage_team6":
            if not row[1]:
                raise PermissionError("Bucket is no longer linked")
            return f"Team 6 · {row[1]}"
        if not row[1]:
            return "Dropbox · no linked account"
        if re.fullmatch(r"dbid:[\w-]{8,120}", row[1], re.ASCII):
            return f"Dropbox · account ending in {row[1][-8:]}"
        # Older Dropbox grants stored only the generic target, not a provider account ID.
        return f"Dropbox · linked account (connection {revision[-8:]})"

    def uses_team6(self, owner: str) -> bool:
        """Existing accounts use Dropbox until they select their Team 6 connection."""
        with transaction(self._database) as db:
            return (
                db.execute(
                    "SELECT 1 FROM team6_storage_selections WHERE owner=$1", (owner,)
                ).fetchone()
                is not None
            )

    def select_storage(self, owner: str, *, team6: bool) -> None:
        """Change the owner's storage choice and invalidate pending approvals atomically."""
        with transaction(self._database, lock=Lock.PROVIDER) as db:
            if team6:
                result = db.execute(
                    "INSERT INTO team6_storage_selections (owner) VALUES ($1) ON CONFLICT (owner) DO NOTHING",
                    (owner,),
                )
            else:
                result = db.execute(
                    "DELETE FROM team6_storage_selections WHERE owner=$1", (owner,)
                )
            if result.rowcount:
                db.execute(
                    "UPDATE connection_sets SET set_id=$1 WHERE owner=$2",
                    (uuid4().hex, owner),
                )

    @staticmethod
    def _associated_data(owner: str, provider: str) -> bytes:
        if not owner or not provider or "\0" in owner or "\0" in provider:
            raise ValueError("Owner and provider must be nonempty identifiers")
        return f"{owner}\0{provider}".encode("utf-8")

    def connect(
        self,
        owner: str,
        provider: str,
        value: ProviderConnection,
        *,
        replace: bool = True,
        expected_revision: str | None = None,
    ) -> None:
        """Create or replace an owner's provider connection."""
        associated_data = self._associated_data(owner, provider)
        nonce = os.urandom(12)
        ciphertext = self._cipher.encrypt(nonce, value.credential, associated_data)
        with transaction(self._database, lock=Lock.PROVIDER) as connection:
            if (
                expected_revision is not None
                and not connection.execute(
                    f"SELECT 1 FROM ({_CURRENT_SETS}) AS sets WHERE owner=$1 AND revision=$2",
                    (owner, expected_revision),
                ).fetchone()
            ):
                raise ValueError("Connections changed during authorization")
            result = connection.execute(
                """INSERT INTO provider_connections
                   (owner, provider, account_id, scopes, expires_at, nonce, credential)
                   VALUES ($1, $2, $3, $4, $5, $6, $7)
                   ON CONFLICT(owner, provider) DO UPDATE SET
                     account_id=excluded.account_id, scopes=excluded.scopes,
                     expires_at=excluded.expires_at, nonce=excluded.nonce,
                     credential=excluded.credential, status='connected' WHERE $8""",
                (
                    owner,
                    provider,
                    value.account_id,
                    value.scopes,
                    value.expires_at,
                    nonce,
                    ciphertext,
                    replace,
                ),
            )
            if result.rowcount == 0:
                return
            connection.execute(
                "UPDATE connection_sets SET set_id = $1 WHERE owner = $2",
                (uuid4().hex, owner),
            )

    def get(self, owner: str, provider: str) -> ProviderConnection | None:
        """Return only the requested owner's connection, if connected."""
        associated_data = self._associated_data(owner, provider)
        with transaction(self._database) as connection:
            row = connection.execute(
                """SELECT account_id, scopes, expires_at, nonce, credential, status
                   FROM provider_connections WHERE owner = $1 AND provider = $2""",
                (owner, provider),
            ).fetchone()
        if row is None:
            return None
        return ProviderConnection(
            account_id=row[0],
            scopes=row[1],
            expires_at=row[2],
            credential=self._cipher.decrypt(row[3], row[4], associated_data),
            status=row[5],
        )

    def refresh_credentials(
        self,
        owner: str,
        provider: str,
        *,
        credential: bytes,
        expires_at: int | None,
        expected: ProviderConnection,
    ) -> None:
        """Replace a token without changing the target, authorization or set revision.

        Reject stale refresh results if a reconnect or another refresh won the race.
        """
        associated_data = self._associated_data(owner, provider)
        nonce = os.urandom(12)
        ciphertext = self._cipher.encrypt(nonce, credential, associated_data)
        with transaction(self._database, lock=Lock.PROVIDER) as db:
            row = db.execute(
                "SELECT account_id, scopes, expires_at, nonce, credential, status FROM provider_connections WHERE owner=$1 AND provider=$2",
                (owner, provider),
            ).fetchone()
            if (
                row is None
                or ProviderConnection(
                    row[0],
                    row[1],
                    row[2],
                    self._cipher.decrypt(row[3], row[4], associated_data),
                    row[5],
                )
                != expected
            ):
                raise LookupError("Connection changed during refresh")
            db.execute(
                "UPDATE provider_connections SET nonce=$1, credential=$2, expires_at=$3, status='connected' WHERE owner=$4 AND provider=$5",
                (nonce, ciphertext, expires_at, owner, provider),
            )

    def mark_attention(
        self, owner: str, provider: str, *, expected: ProviderConnection
    ) -> None:
        """Persist failure only if the failed connection has not been replaced."""
        associated_data = self._associated_data(owner, provider)
        with transaction(self._database, lock=Lock.PROVIDER) as db:
            row = db.execute(
                "SELECT account_id, scopes, expires_at, nonce, credential, status FROM provider_connections WHERE owner=$1 AND provider=$2",
                (owner, provider),
            ).fetchone()
            if (
                row is None
                or ProviderConnection(
                    row[0],
                    row[1],
                    row[2],
                    self._cipher.decrypt(row[3], row[4], associated_data),
                    row[5],
                )
                != expected
            ):
                raise LookupError("Connection changed")
            db.execute(
                "UPDATE provider_connections SET status='needs_attention' WHERE owner=$1 AND provider=$2",
                (owner, provider),
            )

    def change_target(self, owner: str, provider: str, target: str) -> bool:
        """Update an owned target and invalidate old connection-set approvals."""
        if not target.strip():
            raise ValueError("Target is required")
        with transaction(self._database, lock=Lock.PROVIDER) as db:
            result = db.execute(
                "UPDATE provider_connections SET account_id=$1 WHERE owner=$2 AND provider=$3 AND account_id<>$4",
                (target, owner, provider, target),
            )
            if result.rowcount:
                db.execute(
                    "UPDATE connection_sets SET set_id=$1 WHERE owner=$2",
                    (uuid4().hex, owner),
                )
            return result.rowcount == 1

    def disconnect(self, owner: str, provider: str) -> bool:
        """Delete the owner's stored credential and report whether it existed."""
        self._associated_data(owner, provider)
        with transaction(self._database, lock=Lock.PROVIDER) as connection:
            result = connection.execute(
                "DELETE FROM provider_connections WHERE owner = $1 AND provider = $2",
                (owner, provider),
            )
            if result.rowcount:
                connection.execute(
                    "UPDATE connection_sets SET set_id = $1 WHERE owner = $2",
                    (uuid4().hex, owner),
                )
            return result.rowcount == 1
