"""Approval-only API composition; identity/provider implementations belong to #96.

Unlike the legacy API, this application exposes no direct mutation route. Both
identity verification and authorized provider dispatch are required injections;
it cannot silently fall back to the shared developer account.
"""

from collections.abc import Callable
from dataclasses import dataclass
import time
from typing import Literal, Protocol
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictStr, ValidationError

from app.approvals import (
    ApprovalRejected,
    ApprovalStore,
    ExactAction,
    ExecutionHalted,
    ExecutionLimits,
)
from app.workflows import ProjectKickoffRequest


class ExecutionOutcome(BaseModel):
    """Trusted API worker's confirmed or uncertain per-step outcome."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    state: Literal["succeeded", "failed", "uncertain"]
    references: dict[str, JsonValue]


@dataclass(frozen=True)
class ExecutionContext:
    """API-owned checks and durable progress sink for nested provider actions."""

    check: Callable[[], None]
    record: Callable[[dict[str, JsonValue]], None]

    def __call__(self) -> None:
        """Stop before dispatch if identity, access, cancellation or budget changed."""
        self.check()


class AuthorizedActions(Protocol):
    """API-owned registry/validation and per-user provider boundary."""

    def authorize(self, owner: str, action: ExactAction) -> None:
        """Validate known tool/schema, exact targets and current connection access.

        Raise PermissionError for rejected operations. Do not mutate providers.
        """

    def execute(
        self,
        owner: str,
        action: ExactAction,
        checkpoint: ExecutionContext,
    ) -> ExecutionOutcome:
        """Check before each nested call; preserve confirmed/uncertain progress."""


class ProposalRequest(BaseModel):
    """An untrusted proposed mutation; never an authorization grant."""

    model_config = ConfigDict(extra="forbid")
    run_id: StrictStr = Field(min_length=1, max_length=128)
    action: ExactAction


class ApprovalRequest(BaseModel):
    """Explicit consent for the digest presented by the review interface."""

    model_config = ConfigDict(extra="forbid")
    digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")


class KickoffRevision(ApprovalRequest):
    """Fields to replace on an exact, pending kickoff. Omitted fields retain their values."""

    title: StrictStr | None = None
    start: StrictStr | None = None
    end: StrictStr | None = None
    document_path: StrictStr | None = None
    document_content: StrictStr | None = None
    issue_title: StrictStr | None = None


class ManualProposalRequest(BaseModel):
    """A deterministic kickoff tied to the owner's current connection revision."""

    model_config = ConfigDict(extra="forbid")
    connection_id: StrictStr = Field(min_length=1, max_length=128)
    kickoff: ProjectKickoffRequest


def create_approval_app(
    store: ApprovalStore,
    identity: Callable[[Request], str],
    actions: AuthorizedActions,
    *,
    owns_run: Callable[[str, str], bool] | None = None,
    storage_destination: Callable[[str, str], str] | None = None,
    clock: Callable[[], float] = time.time,
    limits: ExecutionLimits = ExecutionLimits(),
) -> FastAPI:
    """Build a protected execution surface with no unapproved write bypass.

    ``identity`` must verify credentials, including expiry/revocation, on every
    request. It must not read an acting-user field from model/client input.
    There is deliberately no default identity or provider composition.
    """
    app = FastAPI(title="Team 2 approved execution API")

    def owner(request: Request) -> str:
        try:
            user = identity(request)
        except PermissionError:
            raise HTTPException(401, "Authentication required") from None
        if not isinstance(user, str) or not user.strip():
            raise HTTPException(401, "Authentication required")
        return user

    def checked_action(user: str, proposal_id: str) -> ExactAction:
        try:
            record = store.inspect(user, proposal_id)
        except ApprovalRejected:
            raise HTTPException(404, "Proposal unavailable") from None
        return ExactAction.model_validate(record["action"])

    def authorize(user: str, action: ExactAction) -> None:
        try:
            actions.authorize(user, action)
        except PermissionError:
            raise HTTPException(403, "Action not authorized") from None

    def transition(operation: Callable[[], None]) -> None:
        try:
            operation()
        except ApprovalRejected:
            raise HTTPException(
                409, "Approval unavailable or no longer valid"
            ) from None

    def register(
        user: str,
        run_id: str,
        action: ExactAction,
        *,
        replaces: tuple[str, str] | None = None,
    ) -> dict[str, JsonValue]:
        authorize(user, action)
        now = clock()
        try:
            destination = (
                storage_destination(user, action.connection_id)
                if storage_destination
                else None
            )
            proposal_id = store.propose(
                user,
                run_id,
                action,
                now=now,
                expires=now + 900,
                storage_destination=destination,
                replaces=replaces,
            )
        except PermissionError:
            raise HTTPException(403, "Storage destination changed") from None
        except ApprovalRejected:
            raise HTTPException(409, "Run cannot accept a new proposal") from None
        return store.inspect(user, proposal_id)

    @app.post("/proposals", status_code=201)
    def propose(
        body: ProposalRequest, user: str = Depends(owner)
    ) -> dict[str, JsonValue]:
        if owns_run is None:
            raise HTTPException(503, "Run ownership unavailable")
        if not owns_run(user, body.run_id):
            raise HTTPException(404, "Run unavailable")
        return register(user, body.run_id, body.action)

    @app.post("/manual-proposals", status_code=201)
    def propose_manual(
        body: ManualProposalRequest, user: str = Depends(owner)
    ) -> dict[str, JsonValue]:
        return register(
            user,
            f"manual-{uuid4().hex}",
            ExactAction(
                tool="project_kickoff",
                method="POST",
                target="/workflows/project-kickoff",
                connection_id=body.connection_id,
                changes=body.kickoff.model_dump(mode="json"),
            ),
        )

    @app.post("/manual-proposals/{proposal_id}/reject", status_code=204)
    def reject_manual(proposal_id: str, user: str = Depends(owner)) -> None:
        checked_action(user, proposal_id)
        run_id = store.inspect(user, proposal_id)["run_id"]
        if not isinstance(run_id, str) or not run_id.startswith("manual-"):
            raise HTTPException(404, "Manual proposal unavailable")
        store.cancel(user, run_id)

    @app.post("/proposals/{proposal_id}/revisions", status_code=201)
    def revise_kickoff(
        proposal_id: str, body: KickoffRevision, user: str = Depends(owner)
    ) -> dict[str, JsonValue]:
        action = checked_action(user, proposal_id)
        if (action.tool, action.method, action.target) != (
            "project_kickoff",
            "POST",
            "/workflows/project-kickoff",
        ):
            raise HTTPException(409, "Only kickoff proposals can be edited")
        record = store.inspect(user, proposal_id)
        run_id = record["run_id"]
        event = action.changes.get("event")
        if (
            not isinstance(run_id, str)
            or run_id.startswith("manual-")
            or not isinstance(event, dict)
        ):
            raise HTTPException(409, "An assistant kickoff is required")
        fields = body.model_dump(exclude_unset=True, exclude={"digest"})
        event_changes = {
            key: fields.pop(key) for key in ("title", "start", "end") if key in fields
        }
        try:
            kickoff = ProjectKickoffRequest.model_validate(
                {**action.changes, **fields, "event": {**event, **event_changes}}
            )
        except ValidationError:
            raise HTTPException(
                422, "The revision contains invalid kickoff details"
            ) from None
        revision = action.model_copy(
            update={"changes": kickoff.model_dump(mode="json")}
        )
        return register(user, run_id, revision, replaces=(proposal_id, body.digest))

    @app.get("/proposals/{proposal_id}")
    def inspect(
        proposal_id: str, user: str = Depends(owner), current: bool = False
    ) -> dict[str, JsonValue]:
        checked_action(user, proposal_id)
        record = store.inspect(user, proposal_id)
        if current and record["state"] == "superseded":
            run_id = record["run_id"]
            assert isinstance(run_id, str)
            record = store.latest_for_run(user, run_id)
        expires = record.get("expires")
        if (
            record["state"] in ("pending", "approved")
            and isinstance(expires, (int, float))
            and expires <= clock()
        ):
            record["state"] = "expired"
        return record

    @app.post("/proposals/{proposal_id}/approve")
    def approve(
        proposal_id: str, body: ApprovalRequest, user: str = Depends(owner)
    ) -> dict[str, bool]:
        action = checked_action(user, proposal_id)
        authorize(user, action)
        transition(lambda: store.approve(user, proposal_id, body.digest, now=clock()))
        return {"approved": True}

    @app.post("/proposals/{proposal_id}/execute")
    def execute(
        proposal_id: str, request: Request, user: str = Depends(owner)
    ) -> dict[str, JsonValue]:
        action = checked_action(user, proposal_id)
        requested_connection = request.headers.get("X-Connection-Set")
        if (
            requested_connection is not None
            and requested_connection != action.connection_id
        ):
            raise HTTPException(403, "Connection set does not match approval")
        authorize(user, action)
        transition(
            lambda: store.claim(user, proposal_id, action, now=clock(), limits=limits)
        )

        def checkpoint() -> None:
            if owner(request) != user:
                raise PermissionError("Identity changed")
            authorize(user, action)
            store.checkpoint(user, proposal_id, now=clock())

        context = ExecutionContext(
            checkpoint,
            lambda progress: store.record_progress(user, proposal_id, progress),
        )
        try:
            checkpoint()
            result = ExecutionOutcome.model_validate(
                actions.execute(user, action, context)
            )
        except ExecutionHalted as error:
            store.finish(
                user, proposal_id, state="uncertain", outcome={"code": str(error)}
            )
            raise HTTPException(
                409, "Execution stopped; inspect recorded outcomes"
            ) from None
        except Exception:
            # A dispatch exception cannot prove whether the external write committed.
            store.finish(
                user,
                proposal_id,
                state="uncertain",
                outcome={"code": "verification_required"},
            )
            raise HTTPException(502, "Write outcome uncertain; do not replay") from None
        store.finish(user, proposal_id, state=result.state, outcome=result.references)
        return store.inspect(user, proposal_id)

    @app.post("/runs/{run_id}/cancel")
    def cancel(run_id: str, user: str = Depends(owner)) -> dict[str, JsonValue]:
        if owns_run is None:
            raise HTTPException(503, "Run ownership unavailable")
        if not owns_run(user, run_id):
            raise HTTPException(404, "Run unavailable")
        store.cancel(user, run_id)
        return {"owner": user, "cancelled": True, "previous_effects_undone": False}

    return app
