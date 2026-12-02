"""Durable exact-action approval gate for the API execution boundary.

Callers must obtain owner identity from verified credentials, never model input.
This module does not authenticate users or execute provider operations.
"""

from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictInt, StrictStr


class ExecutionLimits(BaseModel):
    """Server-owned durable execution budget, never supplied by the model."""

    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)
    steps: StrictInt = Field(default=32, ge=1, le=1000)
    seconds: float = Field(default=30, gt=0, le=3600)
    tokens: StrictInt = Field(default=20_000, ge=1)
    cost_micros: StrictInt = Field(default=1_000_000, ge=0)
    retries: StrictInt = Field(default=0, ge=0, le=3)


class ExecutionHalted(RuntimeError):
    """A durable execution checkpoint denied further work."""


class ApprovalRejected(ValueError):
    """The requested approval/state transition is not authorized."""


class ExactAction(BaseModel):
    """Immutable snapshot of the complete mutation, including its destination."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tool: StrictStr = Field(min_length=1)
    method: Literal["POST", "PUT", "PATCH", "DELETE"]
    target: StrictStr = Field(min_length=1)
    connection_id: StrictStr = Field(min_length=1)
    changes: dict[str, JsonValue]

    def snapshot(self) -> str:
        """Return canonical JSON; invalid numeric values cannot be approved."""
        return json.dumps(
            self.model_dump(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )

    def digest(self) -> str:
        """Bind every execution-relevant field to one digest."""
        return hashlib.sha256(self.snapshot().encode()).hexdigest()


class ApprovalStore:
    """SQLite approval records; use the same durable volume as the agent store.

    Claiming is committed before a provider call. An interrupted claim is never
    reclaimed automatically: its external effect is uncertain until reconciled.
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o600, exist_ok=True)
        path.chmod(0o600)
        with self._transaction() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS exact_approvals (
                    id TEXT PRIMARY KEY, owner TEXT NOT NULL, run_id TEXT NOT NULL,
                    snapshot TEXT NOT NULL, digest TEXT NOT NULL,
                    expires REAL NOT NULL, state TEXT NOT NULL,
                    outcome TEXT
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS cancelled_approval_runs (
                    owner TEXT NOT NULL, run_id TEXT NOT NULL,
                    PRIMARY KEY (owner, run_id)
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS approval_budgets (
                    proposal_id TEXT PRIMARY KEY, deadline REAL NOT NULL,
                    limits TEXT NOT NULL, steps INTEGER NOT NULL DEFAULT 0,
                    tokens INTEGER NOT NULL DEFAULT 0, cost INTEGER NOT NULL DEFAULT 0,
                    retries INTEGER NOT NULL DEFAULT 0, halted TEXT
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS approval_progress (
                    proposal_id TEXT PRIMARY KEY, payload TEXT NOT NULL
                )
            """)

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def propose(
        self,
        owner: str,
        run_id: str,
        action: ExactAction,
        *,
        now: float,
        expires: float,
    ) -> str:
        """Store an unapproved snapshot, superseding unclaimed proposals for a run."""
        self._validate_time(now)
        self._validate_time(expires)
        if not owner.strip() or not run_id.strip() or expires <= now:
            raise ApprovalRejected("Invalid proposal")
        proposal_id = uuid4().hex
        snapshot, digest = action.snapshot(), action.digest()
        with self._transaction() as db:
            if db.execute(
                "SELECT 1 FROM cancelled_approval_runs WHERE owner = ? AND run_id = ?",
                (owner, run_id),
            ).fetchone():
                raise ApprovalRejected("Run cancelled")
            previous = db.execute(
                "SELECT state FROM exact_approvals WHERE owner = ? AND run_id = ?",
                (owner, run_id),
            ).fetchall()
            if any(
                row["state"] not in {"pending", "approved", "superseded"}
                for row in previous
            ):
                raise ApprovalRejected(
                    "Run already claimed or stopped; create a new run"
                )
            db.execute(
                "UPDATE exact_approvals SET state = 'superseded' "
                "WHERE owner = ? AND run_id = ? AND state IN ('pending', 'approved')",
                (owner, run_id),
            )
            db.execute(
                "INSERT INTO exact_approvals VALUES (?, ?, ?, ?, ?, ?, 'pending', NULL)",
                (proposal_id, owner, run_id, snapshot, digest, expires),
            )
        return proposal_id

    @staticmethod
    def _validate_time(now: float) -> None:
        if not math.isfinite(now):
            raise ApprovalRejected("Invalid time")

    def _transition(
        self,
        owner: str,
        proposal_id: str,
        digest: str,
        *,
        now: float,
        before: str,
        after: str,
    ) -> None:
        self._validate_time(now)
        with self._transaction() as db:
            changed = db.execute(
                "UPDATE exact_approvals SET state = ? WHERE id = ? AND owner = ? "
                "AND digest = ? AND state = ? AND expires > ?",
                (after, proposal_id, owner, digest, before, now),
            )
            if changed.rowcount != 1:
                raise ApprovalRejected("Proposal unavailable or not authorized")

    def approve(self, owner: str, proposal_id: str, digest: str, *, now: float) -> None:
        """Record explicit authenticated consent for the presented digest once."""
        self._transition(
            owner, proposal_id, digest, now=now, before="pending", after="approved"
        )

    def claim(
        self,
        owner: str,
        proposal_id: str,
        action: ExactAction,
        *,
        now: float,
        limits: ExecutionLimits = ExecutionLimits(),
    ) -> None:
        """Consume exact approval once, immediately before authorized dispatch.

        The API must validate tool/arguments and recheck the user's provider
        connection before calling this method; no provider call belongs here.
        """
        self._validate_time(now)
        with self._transaction() as db:
            changed = db.execute(
                "UPDATE exact_approvals SET state = 'uncertain' WHERE id = ? "
                "AND owner = ? AND digest = ? AND state = 'approved' AND expires > ?",
                (proposal_id, owner, action.digest(), now),
            )
            if changed.rowcount != 1:
                raise ApprovalRejected("Proposal unavailable or not authorized")
            db.execute(
                "INSERT INTO approval_budgets (proposal_id, deadline, limits) VALUES (?, ?, ?)",
                (proposal_id, now + limits.seconds, limits.model_dump_json()),
            )

    def checkpoint(
        self,
        owner: str,
        proposal_id: str,
        *,
        now: float,
        steps: int = 1,
        tokens: int = 0,
        cost_micros: int = 0,
        retries: int = 0,
    ) -> None:
        """Reserve work before dispatch; retain excess charges and block further work."""
        self._validate_time(now)
        charges = (steps, tokens, cost_micros, retries)
        if any(type(value) is not int or value < 0 for value in charges):
            raise ValueError("Usage must be nonnegative integers")
        reason = None
        with self._transaction() as db:
            row = db.execute(
                "SELECT b.*, p.run_id, p.state, p.outcome FROM approval_budgets b "
                "JOIN exact_approvals p ON p.id = b.proposal_id "
                "WHERE p.id = ? AND p.owner = ?",
                (proposal_id, owner),
            ).fetchone()
            if row is None or row["state"] != "uncertain" or row["outcome"] is not None:
                raise ExecutionHalted("execution_unavailable")
            reason, totals = self._budget_charge(db, row, owner, now, charges)
            db.execute(
                "UPDATE approval_budgets SET steps = ?, tokens = ?, cost = ?, retries = ?, halted = ? "
                "WHERE proposal_id = ?",
                (*totals, reason, proposal_id),
            )
        if reason:
            raise ExecutionHalted(reason)

    @staticmethod
    def _budget_charge(
        db: sqlite3.Connection,
        row: sqlite3.Row,
        owner: str,
        now: float,
        charges: tuple[int, ...],
    ) -> tuple[str | None, tuple[int, ...]]:
        limits = ExecutionLimits.model_validate_json(row["limits"])
        totals = tuple(
            row[key] + value
            for key, value in zip(
                ("steps", "tokens", "cost", "retries"), charges, strict=True
            )
        )
        cancelled = db.execute(
            "SELECT 1 FROM cancelled_approval_runs WHERE owner = ? AND run_id = ?",
            (owner, row["run_id"]),
        ).fetchone()
        if row["halted"]:
            return str(row["halted"]), totals
        if cancelled:
            return "cancelled", totals
        caps = (limits.steps, limits.tokens, limits.cost_micros, limits.retries)
        if now >= row["deadline"] or any(
            value > cap for value, cap in zip(totals, caps, strict=True)
        ):
            return "limit_exhausted", totals
        return None, totals

    def record_progress(
        self,
        owner: str,
        proposal_id: str,
        progress: dict[str, JsonValue],
    ) -> None:
        """Persist confirmed step references before beginning the next provider call."""
        payload = json.dumps(progress, allow_nan=False)
        with self._transaction() as db:
            row = db.execute(
                "SELECT 1 FROM exact_approvals WHERE id = ? AND owner = ? "
                "AND state = 'uncertain' AND outcome IS NULL",
                (proposal_id, owner),
            ).fetchone()
            if row is None:
                raise ApprovalRejected("Execution unavailable")
            db.execute(
                "INSERT INTO approval_progress VALUES (?, ?) "
                "ON CONFLICT(proposal_id) DO UPDATE SET payload = excluded.payload",
                (proposal_id, payload),
            )

    def cancel(self, owner: str, run_id: str) -> None:
        """Cancel unclaimed work; an in-flight provider action cannot be undone."""
        with self._transaction() as db:
            db.execute(
                "INSERT OR IGNORE INTO cancelled_approval_runs VALUES (?, ?)",
                (owner, run_id),
            )
            db.execute(
                "UPDATE exact_approvals SET state = 'cancelled' "
                "WHERE owner = ? AND run_id = ? AND state IN ('pending', 'approved')",
                (owner, run_id),
            )

    def finish(
        self,
        owner: str,
        proposal_id: str,
        *,
        state: Literal["succeeded", "failed", "uncertain"],
        outcome: dict[str, JsonValue],
    ) -> None:
        """Persist sanitized confirmed references or uncertain/partial progress.

        Only the execution worker may call this; outcomes are never model claims.
        A failed outcome means confirmed failure, not a lost provider response.
        """
        payload = json.dumps(outcome, allow_nan=False)
        with self._transaction() as db:
            changed = db.execute(
                "UPDATE exact_approvals SET state = ?, outcome = ? "
                "WHERE id = ? AND owner = ? AND state = 'uncertain' AND outcome IS NULL",
                (state, payload, proposal_id, owner),
            )
            if changed.rowcount != 1:
                raise ApprovalRejected("Outcome unavailable or already recorded")

    def latest_for_run(self, owner: str, run_id: str) -> dict[str, JsonValue]:
        """Return the latest owned execution record for a known run."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT id FROM exact_approvals WHERE owner=? AND run_id=? ORDER BY rowid DESC LIMIT 1",
                (owner, run_id),
            ).fetchone()
        if row is None:
            raise ApprovalRejected("Run unavailable")
        return self.inspect(owner, str(row[0]))

    def inspect(self, owner: str, proposal_id: str) -> dict[str, JsonValue]:
        """Return only the authenticated owner's stored proposal and result."""
        with self._transaction() as db:
            row = db.execute(
                "SELECT p.*, s.payload AS progress FROM exact_approvals p "
                "LEFT JOIN approval_progress s ON s.proposal_id = p.id "
                "WHERE p.id = ? AND p.owner = ?",
                (proposal_id, owner),
            ).fetchone()
            budget = (
                db.execute(
                    "SELECT * FROM approval_budgets WHERE proposal_id = ?",
                    (proposal_id,),
                ).fetchone()
                if row is not None
                else None
            )
        if row is None:
            raise ApprovalRejected("Proposal unavailable or not authorized")
        return {
            "id": row["id"],
            "owner": row["owner"],
            "run_id": row["run_id"],
            "digest": row["digest"],
            "action": json.loads(row["snapshot"]),
            "state": row["state"],
            "expires": row["expires"],
            "outcome": json.loads(row["outcome"]) if row["outcome"] else None,
            "progress": json.loads(row["progress"]) if row["progress"] else {},
            "budget": {
                "limits": json.loads(budget["limits"]),
                "deadline": budget["deadline"],
                "steps": budget["steps"],
                "tokens": budget["tokens"],
                "cost_micros": budget["cost"],
                "retries": budget["retries"],
                "halted": budget["halted"],
            }
            if budget is not None
            else None,
        }
