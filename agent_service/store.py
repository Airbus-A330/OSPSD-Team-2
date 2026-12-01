"""Durable owner-scoped agent state; legacy records are never auto-adopted."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Protocol

from agent_service.contracts import (
    CONVERSATION_MESSAGE_LIMIT,
    CONVERSATION_TEXT_LIMIT,
    ConversationMessage,
    StoredRun,
)


class RunOwnershipError(ValueError):
    """A run or conversation cannot be accessed through this owner's store."""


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

    def history(self, conversation_id: str) -> list[ConversationMessage]:
        """Load bounded authoritative conversation context within this owner."""


class SQLiteRunStore:
    """An owner-bound database handle; None is development-only legacy scope.

    Production composition must construct this using verified identity. Migration
    leaves old records in the legacy scope rather than guessing their owner.
    """

    def __init__(self, database_path: Path, *, owner: str | None = None) -> None:
        if owner is not None and not owner.strip():
            raise ValueError("Owner must not be blank")
        self.owner = owner
        self._scope = owner if owner is not None else ""
        self._database_path = database_path
        database_path.parent.mkdir(parents=True, exist_ok=True)
        database_path.touch(mode=0o600, exist_ok=True)
        database_path.chmod(0o600)
        with self._connection() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS agent_runs (
                    run_id TEXT PRIMARY KEY, payload TEXT NOT NULL,
                    cancelled INTEGER NOT NULL DEFAULT 0,
                    finished INTEGER NOT NULL DEFAULT 0,
                    owner TEXT NOT NULL DEFAULT ''
                )
            """)
            columns = {row[1] for row in db.execute("PRAGMA table_info(agent_runs)")}
            if "owner" not in columns:
                db.execute(
                    "ALTER TABLE agent_runs ADD COLUMN owner TEXT NOT NULL DEFAULT ''"
                )
            if "finished" not in columns:
                db.execute(
                    "ALTER TABLE agent_runs ADD COLUMN finished INTEGER NOT NULL DEFAULT 0"
                )
                for run_id, payload in db.execute(
                    "SELECT run_id, payload FROM agent_runs"
                ).fetchall():
                    if StoredRun.model_validate_json(payload).result is not None:
                        db.execute(
                            "UPDATE agent_runs SET finished = 1 WHERE run_id = ?",
                            (run_id,),
                        )
            self._migrate_conversations(db)

    @staticmethod
    def _migrate_conversations(db: sqlite3.Connection) -> None:
        db.execute("""
            CREATE INDEX IF NOT EXISTS agent_history ON agent_runs (
                owner, COALESCE(json_extract(payload, '$.request.conversation_id'),
                                json_extract(payload, '$.result.conversation_id'))
            )
        """)
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'agent_conversations'"
        ).fetchone():
            return
        db.execute(
            "CREATE TABLE agent_conversations (conversation_id TEXT PRIMARY KEY, owner TEXT NOT NULL)"
        )
        for payload, owner in db.execute(
            "SELECT payload, owner FROM agent_runs"
        ).fetchall():
            run = StoredRun.model_validate_json(payload)
            conversation = run.request.conversation_id
            if conversation is None and run.result is not None:
                conversation = run.result.conversation_id
            if conversation is not None:
                db.execute(
                    "INSERT OR IGNORE INTO agent_conversations VALUES (?, ?)",
                    (conversation, owner),
                )
                indexed = db.execute(
                    "SELECT owner FROM agent_conversations WHERE conversation_id = ?",
                    (conversation,),
                ).fetchone()
                if indexed is None or indexed[0] != owner:
                    raise RunOwnershipError(
                        "Conversation ownership migration requires review"
                    )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._database_path, timeout=5)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def save(self, run_id: str, run: StoredRun) -> None:
        """Persist a run without overwriting another owner's state/cancellation."""
        with self._connection() as db:
            conversation = run.request.conversation_id
            if conversation is not None:
                db.execute(
                    "INSERT OR IGNORE INTO agent_conversations VALUES (?, ?)",
                    (conversation, self._scope),
                )
                owner = db.execute(
                    "SELECT owner FROM agent_conversations WHERE conversation_id = ?",
                    (conversation,),
                ).fetchone()
                if owner is None or owner[0] != self._scope:
                    raise RunOwnershipError("Conversation unavailable")
            changed = db.execute(
                """
                INSERT INTO agent_runs (run_id, payload, cancelled, owner) VALUES (?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET payload = excluded.payload
                WHERE agent_runs.owner = excluded.owner AND agent_runs.finished = 0
            """,
                (run_id, run.model_dump_json(), int(run.cancelled), self._scope),
            )
            if changed.rowcount != 1:
                raise RunOwnershipError("Run unavailable")

    def finish(self, run_id: str, run: StoredRun) -> bool:
        """Atomically let cancellation or finalization win within this owner scope."""
        with self._connection() as db:
            changed = db.execute(
                """
                UPDATE agent_runs SET payload = ?, finished = 1
                WHERE run_id = ? AND owner = ? AND finished = 0 AND cancelled = ?
            """,
                (run.model_dump_json(), run_id, self._scope, int(run.cancelled)),
            )
        return changed.rowcount == 1

    def load(self, run_id: str) -> StoredRun | None:
        """Return only this owner's state, preserving accepted cancellation."""
        with self._connection() as db:
            row = db.execute(
                "SELECT payload, cancelled FROM agent_runs WHERE run_id = ? AND owner = ?",
                (run_id, self._scope),
            ).fetchone()
        if row is None:
            return None
        run = StoredRun.model_validate_json(row[0])
        return run.model_copy(update={"cancelled": bool(row[1])})

    def cancel(self, run_id: str) -> bool:
        """Cancel active/approval-pending work without touching another owner."""
        with self._connection() as db:
            row = db.execute(
                "SELECT payload, cancelled, finished FROM agent_runs WHERE run_id = ? AND owner = ?",
                (run_id, self._scope),
            ).fetchone()
            if row is None:
                return False
            run = StoredRun.model_validate_json(row[0])
            if row[1]:
                return True
            if row[2] and (
                run.result is None or run.result.status != "approval_required"
            ):
                return False
            db.execute(
                "UPDATE agent_runs SET cancelled = 1 WHERE run_id = ? AND owner = ?",
                (run_id, self._scope),
            )
        return True

    def history(self, conversation_id: str) -> list[ConversationMessage]:
        """Return the last ten owned turns; client-supplied history is not authority."""
        with self._connection() as db:
            owner = db.execute(
                "SELECT owner FROM agent_conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if owner is not None and owner[0] != self._scope:
                raise RunOwnershipError("Conversation unavailable")
            rows = db.execute(
                """
                SELECT run_id, payload, cancelled FROM agent_runs WHERE owner = ? AND
                COALESCE(json_extract(payload, '$.request.conversation_id'),
                         json_extract(payload, '$.result.conversation_id')) = ?
                ORDER BY rowid DESC LIMIT ?
            """,
                (self._scope, conversation_id, CONVERSATION_MESSAGE_LIMIT // 2),
            ).fetchall()
        messages: list[ConversationMessage] = []
        for run_id, payload, cancelled in reversed(rows):
            run = StoredRun.model_validate_json(payload)
            messages.append(ConversationMessage(role="user", content=run.request.goal))
            status = (
                "cancelled"
                if cancelled
                else run.result.status
                if run.result
                else "unfinished"
            )
            text = (
                run.result.message
                if run.result
                else "No final result recorded; do not replay automatically."
            )
            content = f"[Recorded run {run_id}; planning status {status}, not proof of execution] {text}"
            messages.append(
                ConversationMessage(
                    role="assistant", content=content[:CONVERSATION_TEXT_LIMIT]
                )
            )
        return messages

    def is_cancelled(self, run_id: str) -> bool:
        """Check only this owner's cancellation at each model/tool boundary."""
        with self._connection() as db:
            row = db.execute(
                "SELECT cancelled FROM agent_runs WHERE run_id = ? AND owner = ?",
                (run_id, self._scope),
            ).fetchone()
        return bool(row[0]) if row is not None else False
