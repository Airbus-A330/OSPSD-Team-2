"""Google identity verification and durable revocable application sessions."""

from dataclasses import dataclass, field
import hashlib
import secrets
import time
from app.database import Connection, Target, transaction, initialize_schema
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

    def __init__(self, database: Target) -> None:
        self._database = database
        initialize_schema(database, self._schema)

    @staticmethod
    def _schema(connection: Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY, google_subject TEXT UNIQUE NOT NULL
            )"""
        )
        connection.execute("""CREATE TABLE IF NOT EXISTS sessions (
                token_hash BYTEA PRIMARY KEY, user_id TEXT NOT NULL,
                expires_at BIGINT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(user_id)
            );
            """)

        connection.execute("""CREATE TABLE IF NOT EXISTS ci_smoke_sessions (
            jti TEXT PRIMARY KEY, token_hash BYTEA UNIQUE NOT NULL,
            user_id TEXT NOT NULL REFERENCES users(user_id), calendar_id TEXT NOT NULL,
            expires_at BIGINT NOT NULL, retain_until BIGINT NOT NULL,
            run_id TEXT NOT NULL, attempt TEXT NOT NULL, sha TEXT NOT NULL
        )""")

    def create_ci_session(
        self,
        owner: str,
        calendar: str,
        jti: str,
        jwt_exp: int,
        run_id: str,
        attempt: str,
        sha: str,
    ) -> Session | None:
        """Bind a one-use GitHub assertion to a pre-existing test identity."""
        now = int(time.time())
        if jwt_exp <= now:
            return None
        session = Session("ci." + secrets.token_urlsafe(32), now + 900)
        with transaction(self._database) as db:
            db.execute("DELETE FROM ci_smoke_sessions WHERE retain_until <= $1", (now,))
            row = db.execute(
                """
                INSERT INTO ci_smoke_sessions
                SELECT $1, $2, user_id, $3, $4, $5, $6, $7, $8 FROM users WHERE user_id = $9
                ON CONFLICT (jti) DO NOTHING RETURNING jti
            """,
                (
                    jti,
                    self._digest(session.token),
                    calendar,
                    session.expires_at,
                    max(jwt_exp, session.expires_at),
                    run_id,
                    attempt,
                    sha,
                    owner,
                ),
            ).fetchone()
        return session if row else None

    def valid_ci_session(self, token: str, owner: str, calendar: str) -> bool:
        if len(token) > 128:
            return False
        with transaction(self._database) as db:
            return (
                db.execute(
                    """SELECT 1 FROM ci_smoke_sessions
                WHERE token_hash = $1 AND user_id = $2 AND calendar_id = $3 AND expires_at > $4""",
                    (self._digest(token), owner, calendar, int(time.time())),
                ).fetchone()
                is not None
            )

    def revoke_ci_session(self, token: str) -> None:
        # Keep the assertion ID through expiry, even when the session is revoked.
        with transaction(self._database) as db:
            db.execute(
                "UPDATE ci_smoke_sessions SET expires_at = 0 WHERE token_hash = $1",
                (self._digest(token),),
            )

    def create_session(self, subject: str, *, expires_at: int) -> Session:
        """Create a session after the caller has verified the Google subject."""
        if not subject or expires_at <= int(time.time()):
            raise ValueError("Invalid subject or session expiration")
        token = secrets.token_urlsafe(32)
        with transaction(self._database) as connection:
            connection.execute(
                "INSERT INTO users VALUES ($1, $2) ON CONFLICT (google_subject) DO NOTHING",
                (uuid4().hex, subject),
            )
            row = connection.execute(
                "SELECT user_id FROM users WHERE google_subject = $1", (subject,)
            ).fetchone()
            if row is None:
                raise RuntimeError("Failed to create user")
            connection.execute(
                "INSERT INTO sessions VALUES ($1, $2, $3)",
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
        with transaction(self._database) as connection:
            row = connection.execute(
                "SELECT user_id FROM sessions WHERE token_hash = $1 AND expires_at > $2",
                (self._digest(token), int(time.time()) if now is None else now),
            ).fetchone()
        return str(row[0]) if row else None

    def revoke(self, token: str) -> None:
        """Revoke a session immediately, including across process restarts."""
        if not token or len(token) > 256:
            return
        with transaction(self._database) as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_hash = $1", (self._digest(token),)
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
