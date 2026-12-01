"""Framework-independent bounded model/tool loop."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import hashlib
import json
import time
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from pydantic import JsonValue

from agent_service.approvals import ApprovalApiError, ProposalRegistrar
from agent_service.contracts import (
    AgentRequest,
    AgentRunResult,
    ModelContext,
    ModelUsage,
    Proposal,
    RunStatus,
    StoredRun,
    TraceCategory,
    ToolDefinition,
    ToolObservation,
    TraceEntry,
)
from agent_service.model import ModelClient, ModelClientError, PROMPT_VERSION
from agent_service.store import RunStore
from agent_service.state_tools import read_owned_run, run_status_definition
from agent_service.tools import ToolRegistry, ToolRejectedError


class AgentLimits(BaseModel):
    """Deterministic limits enforced outside the model."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_steps: int = Field(default=8, ge=1, le=32)
    max_duration_seconds: float = Field(default=30, gt=0, le=300)
    max_tokens: int = Field(default=20_000, ge=1)
    max_cost_usd: float | None = Field(default=None, gt=0)


@dataclass
class _RunState:
    trace: list[TraceEntry]
    observations: list[ToolObservation]
    usage: ModelUsage


class AgentService:
    """Run one bounded agent while code retains policy and dispatch authority."""

    def __init__(
        self,
        *,
        model: ModelClient,
        tools: ToolRegistry,
        store: RunStore,
        limits: AgentLimits,
        monotonic: Callable[[], float] = time.monotonic,
        approvals: ProposalRegistrar | None = None,
    ) -> None:
        self._model = model
        self._approvals = approvals
        owner = getattr(store, "owner", None)
        self.owner = owner if isinstance(owner, str) else None
        self._tools = tools
        self._store = store
        self._limits = limits
        self._monotonic = monotonic

    def run(self, request: AgentRequest) -> AgentRunResult:
        """Run until completion, clarification, approval, policy, or a limit stops it."""
        started = self._monotonic()
        run_id = f"run-{uuid4().hex}"
        conversation_id = request.conversation_id or f"conversation-{uuid4().hex}"
        history = request.conversation
        if self.owner is not None:
            history = (
                self._store.history(request.conversation_id)
                if request.conversation_id
                else []
            )
        request = request.model_copy(
            update={"conversation_id": conversation_id, "conversation": history}
        )
        state = _RunState(trace=[], observations=[], usage=ModelUsage())
        self._store.save(run_id, StoredRun(request=request))

        for _ in range(self._limits.max_steps):
            stopped = self._pre_step_stop(
                run_id, conversation_id, request, state, started
            )
            if stopped is not None:
                return stopped
            context = ModelContext(
                goal=request.goal,
                conversation=request.conversation,
                tools=self.tool_definitions(),
                observations=state.observations,
                prompt_version=PROMPT_VERSION,
            )
            remaining = self._remaining_seconds(started)
            if remaining <= 0:
                return self._time_limit_stop(run_id, conversation_id, request, state)
            call_started = self._monotonic()
            try:
                decision = self._model.decide(context, timeout_seconds=remaining)
            except ModelClientError as error:
                self._append_trace(
                    state,
                    category="model",
                    name="model_call",
                    outcome="failed",
                    duration_ms=self._duration_ms(call_started),
                    details={"code": error.code, "retryable": error.retryable},
                )
                boundary_stop = self._pre_step_stop(
                    run_id, conversation_id, request, state, started
                )
                if boundary_stop is not None:
                    return boundary_stop
                return self._stop(
                    run_id,
                    conversation_id,
                    request,
                    state,
                    status="failed",
                    message=(
                        "The model is temporarily unavailable; retry this request later."
                        if error.retryable
                        else "The model returned an unusable response; revise the request."
                    ),
                )
            state.usage = _add_usage(state.usage, decision.usage)
            self._store.save(run_id, StoredRun(request=request, usage=state.usage))
            self._append_trace(
                state,
                category="model",
                name="model_call",
                outcome=decision.action,
                duration_ms=self._duration_ms(call_started),
                details={"model_version": self._model.model_version},
            )
            boundary_stop = self._pre_step_stop(
                run_id, conversation_id, request, state, started
            )
            if boundary_stop is not None:
                return boundary_stop
            budget_stop = self._usage_stop(run_id, conversation_id, request, state)
            if budget_stop is not None:
                return budget_stop

            if decision.action == "clarification":
                return self._stop(
                    run_id,
                    conversation_id,
                    request,
                    state,
                    status="needs_clarification",
                    message=decision.message,
                )
            if decision.action == "complete":
                return self._stop(
                    run_id,
                    conversation_id,
                    request,
                    state,
                    status="completed",
                    message=decision.message,
                )
            if decision.action == "blocked":
                return self._stop(
                    run_id,
                    conversation_id,
                    request,
                    state,
                    status="blocked",
                    message=decision.message,
                )

            call = decision.tool_call
            if call is None:  # ModelDecision validation makes this unreachable.
                raise AssertionError("tool_call decision has no call")
            remaining = self._remaining_seconds(started)
            if remaining <= 0:
                return self._time_limit_stop(run_id, conversation_id, request, state)
            tool_started = self._monotonic()
            try:
                if call.name == "read_run_status" and self.owner is not None:
                    execution = read_owned_run(
                        call, lambda run: self.get_run(run, timeout_seconds=remaining)
                    )
                else:
                    execution = self._tools.execute(call, timeout_seconds=remaining)
            except ToolRejectedError as error:
                observation = ToolObservation(
                    call_id=call.call_id,
                    tool_name=call.name,
                    outcome="rejected",
                    result={"code": str(error), "retryable": False},
                )
                state.observations.append(observation)
                self._append_trace(
                    state,
                    category="policy",
                    name="tool_validation",
                    outcome="rejected",
                    duration_ms=self._duration_ms(tool_started),
                    details={"tool_name": call.name, "code": str(error)},
                )
                boundary_stop = self._pre_step_stop(
                    run_id, conversation_id, request, state, started
                )
                if boundary_stop is not None:
                    return boundary_stop
                continue

            state.observations.append(execution.observation)
            self._append_trace(
                state,
                category="tool",
                name=call.name,
                outcome=execution.observation.outcome,
                duration_ms=self._duration_ms(tool_started),
                details={
                    "call_id": call.call_id,
                    "arguments_digest": _arguments_digest(call.arguments),
                },
            )
            boundary_stop = self._pre_step_stop(
                run_id, conversation_id, request, state, started
            )
            if boundary_stop is not None:
                return boundary_stop
            if execution.proposal is not None:
                proposal = execution.proposal
                if self.owner is not None and self._approvals is None:
                    return self._stop(
                        run_id,
                        conversation_id,
                        request,
                        state,
                        status="blocked",
                        message="Approval registration is not configured; nothing was executed.",
                    )
                if self._approvals is not None:
                    try:
                        proposal = self._approvals.register(
                            run_id,
                            proposal,
                            timeout_seconds=self._remaining_seconds(started),
                            owner=self.owner,
                        )
                    except ApprovalApiError:
                        boundary_stop = self._pre_step_stop(
                            run_id, conversation_id, request, state, started
                        )
                        if boundary_stop is not None:
                            return boundary_stop
                        return self._stop(
                            run_id,
                            conversation_id,
                            request,
                            state,
                            status="failed",
                            message="The approval API could not register this proposal; nothing was executed.",
                        )
                    boundary_stop = self._pre_step_stop(
                        run_id, conversation_id, request, state, started
                    )
                    if boundary_stop is not None:
                        self._approvals.cancel(run_id, owner=self.owner)
                        return boundary_stop
                self._append_trace(
                    state,
                    category="policy",
                    name="write_approval",
                    outcome="approval_required",
                    duration_ms=0,
                    details={
                        "proposal_id": proposal.proposal_id,
                        "proposal_digest": proposal.digest,
                    },
                )
                return self._stop(
                    run_id,
                    conversation_id,
                    request,
                    state,
                    status="approval_required",
                    message="Review and approve the exact proposed changes before execution.",
                    proposal=proposal,
                )

        return self._stop(
            run_id,
            conversation_id,
            request,
            state,
            status="limit_exhausted",
            message="The agent stopped after reaching its step limit.",
        )

    def cancel(self, run_id: str) -> bool:
        """Prevent further model/tool steps for a known run."""
        cancelled = self._store.cancel(run_id)
        if cancelled and self._approvals is not None:
            self._approvals.cancel(run_id, owner=self.owner)
        return cancelled

    def get_run(
        self, run_id: str, *, timeout_seconds: float | None = None
    ) -> StoredRun | None:
        """Return durable state for interface status reporting."""
        run = self._store.load(run_id)
        if (
            run is not None
            and run.result is not None
            and run.result.proposal is not None
            and run.result.proposal.authoritative
            and self._approvals is not None
        ):
            execution = self._approvals.inspect(
                run.result.proposal.proposal_id,
                timeout_seconds=timeout_seconds,
                owner=self.owner,
            )
            if (
                execution.get("run_id") != run_id
                or execution.get("digest") != run.result.proposal.digest
                or (self.owner is not None and execution.get("owner") != self.owner)
            ):
                raise ApprovalApiError(
                    "Execution status does not match the stored proposal"
                )
            return run.model_copy(update={"execution": execution})
        return run

    def tool_definitions(self) -> list[ToolDefinition]:
        """Return exact definitions for evaluation provenance."""
        definitions = list(self._tools.definitions())
        if self.owner is not None:
            definitions.append(run_status_definition())
        return definitions

    def _pre_step_stop(
        self,
        run_id: str,
        conversation_id: str,
        request: AgentRequest,
        state: _RunState,
        started: float,
    ) -> AgentRunResult | None:
        if self._store.is_cancelled(run_id):
            return self._stop(
                run_id,
                conversation_id,
                request,
                state,
                status="cancelled",
                message="The run was cancelled; completed external actions are not undone.",
            )
        if self._monotonic() - started >= self._limits.max_duration_seconds:
            return self._time_limit_stop(run_id, conversation_id, request, state)
        return None

    def _time_limit_stop(
        self,
        run_id: str,
        conversation_id: str,
        request: AgentRequest,
        state: _RunState,
    ) -> AgentRunResult:
        """Finalize one run that exhausted its wall-clock budget."""
        return self._stop(
            run_id,
            conversation_id,
            request,
            state,
            status="limit_exhausted",
            message="The agent stopped after reaching its time limit.",
        )

    def _usage_stop(
        self,
        run_id: str,
        conversation_id: str,
        request: AgentRequest,
        state: _RunState,
    ) -> AgentRunResult | None:
        if state.usage.total_tokens > self._limits.max_tokens:
            message = "The agent stopped after reaching its token limit."
        elif (
            self._limits.max_cost_usd is not None
            and state.usage.cost_usd is not None
            and state.usage.cost_usd > self._limits.max_cost_usd
        ):
            message = "The agent stopped after reaching its cost limit."
        else:
            return None
        return self._stop(
            run_id,
            conversation_id,
            request,
            state,
            status="limit_exhausted",
            message=message,
        )

    def _stop(
        self,
        run_id: str,
        conversation_id: str,
        request: AgentRequest,
        state: _RunState,
        *,
        status: RunStatus,
        message: str,
        proposal: Proposal | None = None,
    ) -> AgentRunResult:
        result = self._result(
            run_id,
            conversation_id,
            state,
            status=status,
            message=message,
            proposal=proposal,
        )
        stored = StoredRun(
            request=request,
            result=result,
            cancelled=status == "cancelled",
            usage=state.usage,
        )
        if self._store.finish(run_id, stored):
            return result
        if status != "cancelled":
            cancelled = self._result(
                run_id,
                conversation_id,
                state,
                status="cancelled",
                message=(
                    "The run was cancelled; completed external actions are not undone."
                ),
            )
            if self._store.finish(
                run_id,
                StoredRun(
                    request=request, result=cancelled, cancelled=True, usage=state.usage
                ),
            ):
                return cancelled
        persisted = self._store.load(run_id)
        if persisted is not None and persisted.result is not None:
            return persisted.result
        raise RuntimeError("Agent run could not be finalized")

    def _result(
        self,
        run_id: str,
        conversation_id: str,
        state: _RunState,
        *,
        status: RunStatus,
        message: str,
        proposal: Proposal | None = None,
    ) -> AgentRunResult:
        """Construct one immutable final result without mutating candidate state."""
        stop = TraceEntry(
            sequence=len(state.trace) + 1,
            category="stop",
            name="run_stopped",
            outcome=status,
            duration_ms=0,
        )
        return AgentRunResult(
            run_id=run_id,
            conversation_id=conversation_id,
            status=status,
            message=message,
            model_provider=self._model.provider,
            model_version=self._model.model_version,
            prompt_version=PROMPT_VERSION,
            proposal=proposal,
            trace=[*state.trace, stop],
            usage=state.usage,
        )

    def _remaining_seconds(self, started: float) -> float:
        """Return the timeout available to the next external call."""
        return self._limits.max_duration_seconds - (self._monotonic() - started)

    def _duration_ms(self, started: float) -> int:
        return max(0, round((self._monotonic() - started) * 1_000))

    @staticmethod
    def _append_trace(
        state: _RunState,
        *,
        category: TraceCategory,
        name: str,
        outcome: str,
        duration_ms: int,
        details: dict[str, JsonValue] | None = None,
    ) -> None:
        state.trace.append(
            TraceEntry(
                sequence=len(state.trace) + 1,
                category=category,
                name=name,
                outcome=outcome,
                duration_ms=duration_ms,
                details=details or {},
            )
        )


def _add_usage(total: ModelUsage, current: ModelUsage) -> ModelUsage:
    costs = [cost for cost in (total.cost_usd, current.cost_usd) if cost is not None]
    return ModelUsage(
        input_tokens=total.input_tokens + current.input_tokens,
        output_tokens=total.output_tokens + current.output_tokens,
        total_tokens=total.total_tokens + current.total_tokens,
        cost_usd=sum(costs) if costs else None,
    )


def _arguments_digest(arguments: Mapping[str, JsonValue]) -> str:
    """Hash tool arguments for bounded evaluation evidence without raw identifiers."""
    encoded = json.dumps(
        arguments, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
