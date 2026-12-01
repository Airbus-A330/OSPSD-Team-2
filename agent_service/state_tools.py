"""Read-only owned-run metadata for the agent; no execution/approval capability."""

from collections.abc import Callable
import json

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictStr, ValidationError

from agent_service.approvals import ApprovalApiError
from agent_service.contracts import (
    ModelUsage,
    StoredRun,
    ToolCall,
    ToolDefinition,
    ToolObservation,
)
from agent_service.tools import ToolExecution, ToolRejectedError


class RunStatusArguments(BaseModel):
    """A run reference, never an acting owner or permission instruction."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: StrictStr = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


class RunStatusResult(BaseModel):
    """Bounded metadata; original conversation/action content is not re-injected."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    run_id: StrictStr
    planning_status: StrictStr
    approved_document_path: StrictStr | None
    model_usage: ModelUsage
    cancelled: bool
    execution: dict[str, JsonValue] | None


def run_status_definition() -> ToolDefinition:
    """Describe an owned metadata read, never an authorization capability."""
    return ToolDefinition(
        name="read_run_status",
        purpose="Read an authenticated owner's prior run. Execution state and retained references describe effects; planning status is not proof of execution.",
        arguments_schema=RunStatusArguments.model_json_schema(),
        result_schema=RunStatusResult.model_json_schema(),
        preconditions=("The authenticated owner already knows the run ID.",),
        effects=(
            "Reads persisted owned state and authoritative API execution metadata; never executes work.",
        ),
        failure_behavior=(
            "Other users' IDs return not_found without disclosing data.",
            "Unavailable or oversized status is not guessed.",
        ),
        requires_approval=False,
    )


def _summary(run_id: str, run: StoredRun) -> dict[str, JsonValue]:
    """Exclude original goal/conversation/action content from model status reads."""
    execution = (
        None
        if run.execution is None
        else {
            key: run.execution.get(key)
            for key in ("state", "outcome", "progress", "budget")
        }
    )
    action = run.execution.get("action") if run.execution is not None else None
    changes = action.get("changes") if isinstance(action, dict) else None
    path = changes.get("document_path") if isinstance(changes, dict) else None
    return RunStatusResult(
        run_id=run_id,
        approved_document_path=path if isinstance(path, str) else None,
        planning_status=run.result.status
        if run.result
        else "unfinished_or_interrupted",
        model_usage=run.usage,
        cancelled=run.cancelled,
        execution=execution,
    ).model_dump(mode="json")


def read_owned_run(
    call: ToolCall, read: Callable[[str], StoredRun | None]
) -> ToolExecution:
    """Validate a reference and return bounded state from an owner-bound reader."""
    try:
        arguments = RunStatusArguments.model_validate(call.arguments)
    except ValidationError:
        raise ToolRejectedError("invalid_tool_arguments") from None
    try:
        run = read(arguments.run_id)
    except ApprovalApiError:
        return ToolExecution(
            ToolObservation(
                call_id=call.call_id,
                tool_name=call.name,
                outcome="failed",
                result={"code": "run_status_unavailable", "retryable": False},
            )
        )
    if run is None:
        return ToolExecution(
            ToolObservation(
                call_id=call.call_id,
                tool_name=call.name,
                outcome="failed",
                result={"code": "not_found", "retryable": False},
            )
        )
    result = _summary(arguments.run_id, run)
    if len(json.dumps(result, allow_nan=False).encode()) > 64_000:
        raise ToolRejectedError("run_status_too_large")
    return ToolExecution(
        ToolObservation(
            call_id=call.call_id,
            tool_name=call.name,
            outcome="succeeded",
            result=result,
        )
    )
