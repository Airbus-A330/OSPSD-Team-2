"""Validated approved kickoff dispatch through existing workflow/provider boundaries."""

from collections.abc import Callable
from contextlib import AbstractContextManager

from calendar_contract import ErrorCode
from pydantic import ValidationError

from app.approval_api import ExecutionContext, ExecutionOutcome
from app.approvals import ExactAction
from app.workflows import ProjectKickoffRequest, ProjectKickoffWorkflow, WorkflowFailure


class KickoffActions:
    """One supported mutation, with injected per-user permission and composition.

    #96 supplies a resolver for the verified owner's connection set. Never pass
    the legacy shared-account workflow factory as a fallback.
    """

    def __init__(
        self,
        permission: Callable[[str, str], None],
        workflow: Callable[[str, str], AbstractContextManager[ProjectKickoffWorkflow]],
    ) -> None:
        self._permission = permission
        self._workflow = workflow

    def authorize(self, owner: str, action: ExactAction) -> None:
        """Validate the only supported tool and exact request, then check access."""
        if (action.tool, action.method, action.target) != (
            "project_kickoff",
            "POST",
            "/workflows/project-kickoff",
        ):
            raise PermissionError("Unsupported action")
        try:
            ProjectKickoffRequest.model_validate(action.changes)
        except ValidationError:
            raise PermissionError("Invalid kickoff fields") from None
        self._permission(owner, action.connection_id)

    def execute(
        self,
        owner: str,
        action: ExactAction,
        checkpoint: ExecutionContext,
    ) -> ExecutionOutcome:
        """Check each mutation, durably record confirmed steps, never replay."""
        self.authorize(owner, action)
        request = ProjectKickoffRequest.model_validate(action.changes)
        try:
            with self._workflow(owner, action.connection_id) as workflow:
                result = workflow.run(
                    request,
                    before_step=checkpoint,
                    record_progress=lambda progress: checkpoint.record(
                        progress.model_dump(mode="json")
                    ),
                )
        except WorkflowFailure as error:
            return ExecutionOutcome(
                state=(
                    "uncertain"
                    if error.code
                    in {
                        ErrorCode.PROVIDER_ERROR,
                        ErrorCode.PROVIDER_UNAVAILABLE,
                    }
                    else "failed"
                ),
                references=error.result().model_dump(mode="json"),
            )
        return ExecutionOutcome(
            state="succeeded", references=result.model_dump(mode="json")
        )
