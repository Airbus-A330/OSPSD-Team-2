"""Durable run storage used by the agent service."""

from app.database import (
    Connection,
    Target,
    Lock,
    add_column,
    initialize_schema,
    transaction,
)
from collections.abc import Callable
import sqlite3
import time
from typing import Protocol

from agent_service.contracts import (
    AgentRequest,
    ConversationMessage,
    StoredRun,
    MAX_CONVERSATION_MESSAGES,
)


class RunStore(Protocol):
    """Persistence operations required by the agent loop."""

    def save(self, run_id: str, run: StoredRun) -> None:
        """Create or replace one durable run record."""

    def load(self, run_id: str) -> StoredRun | None:
        """Return a run record when it exists."""

    def finish(self, run_id: str, run: StoredRun) -> bool:
        """Persist a final result only if it wins against cancellation."""

    def cancel(self, run_id: str) -> bool:
        """Mark a known run cancelled and report whether it existed."""

    def is_cancelled(self, run_id: str) -> bool:
        """Return whether further work must stop for this run."""

    def save_owned(
        self,
        run_id: str,
        run: StoredRun,
        owner: str,
        conversation_id: str,
        *,
        existing: bool,
    ) -> AgentRequest | None:
        """Store an owned run and return the request with its clarification context."""

    def recent_kickoffs(self, owner: str) -> list[StoredRun]:
        """Return a bounded set of owned authoritative kickoff proposals."""

    def owns_run(self, run_id: str, owner: str) -> bool:
        """Return whether the owner can access this run."""


class SQLiteRunStore:
    """Durable run store for SQLite paths or the shared PostgreSQL target.

    Owned conversations and runs record when they were accepted so the API can
    report aggregate usage. Rows created before that column existed keep a NULL
    time and are excluded from time-windowed usage rather than guessed.
    """

    def __init__(
        self, database_path: Target, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._database_path = database_path
        self._clock = clock
        initialize_schema(database_path, self._schema)

    @staticmethod
    def _schema(connection: Connection) -> None:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_runs (
                run_id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                cancelled INTEGER NOT NULL DEFAULT 0,
                finished INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS agent_conversations (conversation_id TEXT PRIMARY KEY, owner TEXT NOT NULL)"
        )
        connection.execute(
            "CREATE TABLE IF NOT EXISTS agent_run_owners (run_id TEXT PRIMARY KEY, owner TEXT NOT NULL)"
        )
        for table in ("agent_conversations", "agent_run_owners"):
            add_column(connection, table, "created_at", "DOUBLE PRECISION")
        if not isinstance(connection, sqlite3.Connection):
            return
        columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(agent_runs)").fetchall()
        }
        if "finished" not in columns:
            connection.execute(
                "ALTER TABLE agent_runs ADD COLUMN finished INTEGER NOT NULL DEFAULT 0"
            )
            for run_id, payload in connection.execute(
                "SELECT run_id, payload FROM agent_runs"
            ).fetchall():
                run = StoredRun.model_validate_json(payload)
                if run.result is not None:
                    connection.execute(
                        "UPDATE agent_runs SET finished = 1 WHERE run_id = $1",
                        (run_id,),
                    )

    def save(self, run_id: str, run: StoredRun) -> None:
        """Persist a validated run using one parameterized upsert."""
        with transaction(self._database_path) as connection:
            connection.execute(
                """
                INSERT INTO agent_runs (run_id, payload, cancelled)
                VALUES ($1, $2, $3)
                ON CONFLICT(run_id) DO UPDATE SET
                    payload = excluded.payload
                """,
                (run_id, run.model_dump_json(), int(run.cancelled)),
            )

    def save_owned(
        self,
        run_id: str,
        run: StoredRun,
        owner: str,
        conversation_id: str,
        *,
        existing: bool,
    ) -> AgentRequest | None:
        """Store an owned run and carry forward the latest clarification, if any."""
        with transaction(self._database_path, lock=Lock.RUN) as connection:
            row = connection.execute(
                "SELECT owner FROM agent_conversations WHERE conversation_id = $1",
                (conversation_id,),
            ).fetchone()
            now = self._clock()
            if existing:
                if row is None or row[0] != owner:
                    return None
                if not run.request.conversation:
                    history = self._conversation_history(
                        connection, owner, conversation_id
                    )
                    request = run.request.model_copy(update={"conversation": history})
                    run = run.model_copy(update={"request": request})
            elif row is not None:
                return None
            else:
                connection.execute(
                    "INSERT INTO agent_conversations (conversation_id, owner, created_at) "
                    "VALUES ($1, $2, $3)",
                    (conversation_id, owner, now),
                )
            connection.execute(
                "INSERT INTO agent_runs (run_id, payload, cancelled) VALUES ($1, $2, $3)",
                (run_id, run.model_dump_json(), int(run.cancelled)),
            )
            connection.execute(
                "INSERT INTO agent_run_owners (run_id, owner, created_at) "
                "VALUES ($1, $2, $3)",
                (run_id, owner, now),
            )
        return run.request

    def recent_kickoffs(self, owner: str) -> list[StoredRun]:
        """Discover at most 20 persisted kickoff proposals, filtered by owner in SQL."""
        with transaction(self._database_path) as connection:
            proposal_key = (
                "json_extract(r.payload, '$.result.proposal.authoritative') = 1"
                if isinstance(connection, sqlite3.Connection)
                else "(r.payload::json -> 'result' -> 'proposal' ->> 'authoritative') = 'true'"
            )
            rows = connection.execute(
                "SELECT r.payload FROM agent_run_owners o "
                "JOIN agent_runs r ON r.run_id = o.run_id "
                f"WHERE o.owner = $1 AND r.finished = 1 AND {proposal_key} "
                "ORDER BY o.created_at DESC NULLS LAST, o.run_id DESC LIMIT 20",
                (owner,),
            ).fetchall()
        return [StoredRun.model_validate_json(row[0]) for row in rows]

    @staticmethod
    def _conversation_history(
        connection: Connection, owner: str, conversation_id: str
    ) -> list[ConversationMessage]:
        """Recover recent dialogue from the owner's last conversational turn."""
        conversation_key = (
            "json_extract(r.payload, '$.result.conversation_id')"
            if isinstance(connection, sqlite3.Connection)
            else "(r.payload::json -> 'result' ->> 'conversation_id')"
        )
        row = connection.execute(
            "SELECT r.payload, r.cancelled FROM agent_run_owners o "
            "JOIN agent_runs r ON r.run_id = o.run_id "
            f"WHERE o.owner = $1 AND r.finished = 1 AND {conversation_key} = $2 "
            "ORDER BY o.created_at DESC NULLS LAST, o.run_id DESC LIMIT 1",
            (owner, conversation_id),
        ).fetchone()
        if not row or row[1]:
            return []
        prior = StoredRun.model_validate_json(row[0])
        if prior.result is None or prior.result.status not in {
            "approval_required",
            "needs_clarification",
            "completed",
            "failed",
        }:
            return []
        history = [
            *prior.request.conversation,
            ConversationMessage(role="user", content=prior.request.goal),
            ConversationMessage(role="assistant", content=prior.result.message),
        ]
        if len(history) > MAX_CONVERSATION_MESSAGES:
            return [history[0], *history[-(MAX_CONVERSATION_MESSAGES - 1) :]]
        return history

    def conversation_starts(self, since: float) -> list[float]:
        """Return creation times of owned conversations started at or after ``since``."""
        with transaction(self._database_path) as connection:
            rows = connection.execute(
                "SELECT created_at FROM agent_conversations WHERE created_at >= $1",
                (since,),
            ).fetchall()
        return [float(row[0]) for row in rows]

    def run_activity(self, since: float) -> list[tuple[str, str, float]]:
        """Return ``(run_id, owner, created_at)`` for owned runs accepted since then."""
        with transaction(self._database_path) as connection:
            rows = connection.execute(
                "SELECT run_id, owner, created_at FROM agent_run_owners "
                "WHERE created_at >= $1",
                (since,),
            ).fetchall()
        return [(str(row[0]), str(row[1]), float(row[2])) for row in rows]

    def owns_run(self, run_id: str, owner: str) -> bool:
        """Deny access to legacy unowned runs and other users' runs."""
        with transaction(self._database_path) as connection:
            return (
                connection.execute(
                    "SELECT 1 FROM agent_run_owners WHERE run_id = $1 AND owner = $2",
                    (run_id, owner),
                ).fetchone()
                is not None
            )

    def finish(self, run_id: str, run: StoredRun) -> bool:
        """Atomically let either accepted cancellation or finalization win."""
        expected_cancelled = int(run.cancelled)
        with transaction(self._database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE agent_runs
                SET payload = $1, finished = 1
                WHERE run_id = $2 AND finished = 0 AND cancelled = $3
                """,
                (run.model_dump_json(), run_id, expected_cancelled),
            )
        return cursor.rowcount == 1

    def load(self, run_id: str) -> StoredRun | None:
        """Load and revalidate a persisted run."""
        with transaction(self._database_path) as connection:
            row = connection.execute(
                "SELECT payload, cancelled FROM agent_runs WHERE run_id = $1", (run_id,)
            ).fetchone()
        if row is None:
            return None
        run = StoredRun.model_validate_json(row[0])
        if bool(row[1]) == run.cancelled:
            return run
        return run.model_copy(update={"cancelled": bool(row[1])})

    def cancel(self, run_id: str) -> bool:
        """Atomically accept cancellation only while the run remains active."""
        with transaction(self._database_path) as connection:
            cursor = connection.execute(
                """
                UPDATE agent_runs
                SET cancelled = 1
                WHERE run_id = $1 AND finished = 0
                """,
                (run_id,),
            )
            if cursor.rowcount == 1:
                return True
            row = connection.execute(
                "SELECT payload, cancelled FROM agent_runs WHERE run_id = $1", (run_id,)
            ).fetchone()
            if row is None:
                return False
            if bool(row[1]):
                return True
            run = StoredRun.model_validate_json(row[0])
            if run.result is None or run.result.status != "approval_required":
                return False
            cursor = connection.execute(
                """
                UPDATE agent_runs
                SET cancelled = 1
                WHERE run_id = $1 AND finished = 1 AND cancelled = 0
                """,
                (run_id,),
            )
        return cursor.rowcount == 1

    def is_cancelled(self, run_id: str) -> bool:
        """Check cancellation at each model/tool boundary."""
        with transaction(self._database_path) as connection:
            row = connection.execute(
                "SELECT cancelled FROM agent_runs WHERE run_id = $1", (run_id,)
            ).fetchone()
        return bool(row[0]) if row is not None else False
