"""HTTP adapter for the separate agent service's implemented contract."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
import json
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictStr, ValidationError

from app.approvals import ExactAction
from app.workflows import WorkflowProgress
from interface.account_client import HTTPAccountClient
from interface.clients import (
    AgentView,
    Decision,
    Proposal,
    ProposedChange,
    State,
    validate_service_url,
    workflow_response,
)


class _AgentProposal(BaseModel):
    """Exact proposal payload published by the separate agent service."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: StrictStr
    authoritative: bool = False
    connection_set_id: StrictStr | None = None
    storage_destination: StrictStr | None = None
    digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    tool_name: StrictStr
    method: Literal["POST", "PUT", "PATCH", "DELETE"]
    target: StrictStr
    exact_changes: dict[str, JsonValue]
    effects: tuple[str, ...]


class _AgentRun(BaseModel):
    """Fields the interface consumes from an agent run response."""

    model_config = ConfigDict(extra="allow", frozen=True)

    run_id: StrictStr
    conversation_id: StrictStr | None = Field(
        default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$"
    )
    status: Literal[
        "completed",
        "needs_clarification",
        "approval_required",
        "blocked",
        "limit_exhausted",
        "cancelled",
        "failed",
    ]
    message: StrictStr
    proposal: _AgentProposal | None = None


class _StoredAgentRun(BaseModel):
    """Durable status envelope returned by the agent run endpoint."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    request: dict[str, JsonValue]
    result: _AgentRun | None
    cancelled: bool
    usage: dict[str, JsonValue] = Field(default_factory=dict)
    execution: dict[str, JsonValue] | None = None


class _Cancellation(BaseModel):
    """Agent cancellation acknowledgement."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: StrictStr
    cancelled: Literal[True]


class HTTPAgentClient:
    """Call the agent request/status/cancel endpoints without provider access."""

    def __init__(
        self,
        base_url: str,
        token: str | Callable[[], str] = "",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        approval_url: str | None = None,
        connection_set: Callable[[], Awaitable[str]] | None = None,
    ) -> None:
        validate_service_url(base_url, "INTERFACE_AGENT_URL")
        self.base_url = base_url.rstrip("/")
        if approval_url is not None:
            validate_service_url(approval_url, "approval_url")
        self.approval_url = (
            approval_url.rstrip("/") if approval_url is not None else None
        )
        self._authoritative: set[str] = set()
        self._conversation_id: str | None = None
        self.token = token
        self.connection_set = connection_set
        self.transport = transport
        self._proposals: dict[str, tuple[str, str]] = {}

    def reset(self) -> None:
        """Discard presentation state when the browser changes identity."""
        self._conversation_id = None
        self._proposals.clear()
        self._authoritative.clear()

    async def submit(self, message: str) -> AgentView:
        """Submit a natural-language goal without supplying identity."""
        body: dict[str, JsonValue] = {"goal": message}
        if self._conversation_id is not None:
            body["conversation_id"] = self._conversation_id
        connection = await self.connection_set() if self.connection_set else None
        response = await self._request(
            "POST", "/agent/requests", json_body=body, connection=connection
        )
        return self._view(_validate_response(response, _AgentRun))

    async def refresh(self, run_id: str) -> AgentView:
        """Read durable agent status without rerunning model or tools."""
        response = await self._request("GET", f"/agent/runs/{quote(run_id, safe='')}")
        stored = _validate_response(response, _StoredAgentRun)
        if stored.result is not None and stored.result.run_id != run_id:
            raise httpx.DecodingError(
                "Agent status returned the wrong run", request=response.request
            )
        if stored.result is not None and stored.result.conversation_id is not None:
            self._conversation_id = stored.result.conversation_id
        proposal = stored.result.proposal if stored.result else None
        record = stored.execution
        if record is None and self.approval_url and proposal and proposal.authoritative:
            record = await self._approval_record(
                run_id, proposal.proposal_id, proposal.digest, latest=True
            )
        if record is not None:
            view = approval_execution_view(run_id, record)
            if view is not None:
                self._proposals.pop(run_id, None)
                self._authoritative.discard(run_id)
                return view
            if (
                stored.result
                and proposal
                and record.get("id") != proposal.proposal_id
                and not stored.cancelled
            ):
                action = ExactAction.model_validate(record["action"])
                if (
                    action.tool != "project_kickoff"
                    or action.method != proposal.method
                    or action.target != proposal.target
                    or action.connection_id != proposal.connection_set_id
                    or action.digest() != record.get("digest")
                    or not isinstance(record.get("id"), str)
                ):
                    raise ValueError("The revised proposal did not match this kickoff")
                revised = proposal.model_copy(
                    update={
                        "proposal_id": record["id"],
                        "digest": record["digest"],
                        "exact_changes": action.changes,
                    }
                )
                return self._view(
                    stored.result.model_copy(update={"proposal": revised})
                )
        if stored.cancelled:
            self._proposals.pop(run_id, None)
            self._authoritative.discard(run_id)
            if stored.execution is not None:
                return AgentView(
                    run_id,
                    "uncertain",
                    "Agent stopped locally, but API cancellation is unconfirmed. Do not approve; reconcile or retry cancellation.",
                )
            return AgentView(run_id, "cancelled", "This agent run was cancelled.")
        if stored.result is None:
            return AgentView(
                run_id,
                "preparing",
                "No final result is recorded. Work may be running or interrupted; it is not replayed automatically.",
            )
        return self._view(stored.result)

    async def decide(
        self,
        run_id: str,
        proposal_id: str,
        digest: str,
        decision: Decision,
        clarification: str,
    ) -> AgentView:
        """Send an explicit exact decision; never authorize an agent draft."""
        del clarification
        if self._proposals.get(run_id) != (proposal_id, digest):
            raise ValueError("The proposal changed; refresh before deciding")
        if (
            decision == "approve"
            and self.approval_url is not None
            and run_id in self._authoritative
        ):
            return await self._approve(run_id, proposal_id, digest)
        if decision != "reject":
            raise ValueError("Authenticated approval execution is not available")
        response = await self._request(
            "POST", f"/agent/runs/{quote(run_id, safe='')}/cancel"
        )
        cancellation = _validate_response(response, _Cancellation)
        if cancellation.run_id != run_id:
            raise httpx.DecodingError(
                "Agent cancellation returned the wrong run",
                request=response.request,
            )
        self._proposals.pop(run_id, None)
        return AgentView(
            run_id,
            "cancelled",
            "Cancellation requested; completed effects are not undone. Refresh for outcomes.",
        )

    async def revise_kickoff(
        self, run_id: str, proposal_id: str, digest: str, changes: dict[str, str]
    ) -> AgentView:
        """Revise a pending kickoff; refresh the exact review before any decision."""
        if run_id not in self._authoritative or self._proposals.get(run_id) != (
            proposal_id,
            digest,
        ):
            raise ValueError("Refresh the current proposal before editing")
        await self._request(
            "POST",
            f"/proposals/{quote(proposal_id, safe='')}/revisions",
            approval=True,
            json_body={"digest": digest, **changes},
        )
        return await self.refresh(run_id)

    async def _approval_record(
        self, run_id: str, proposal_id: str, digest: str, *, latest: bool = False
    ) -> dict[str, JsonValue]:
        proposal = quote(proposal_id, safe="")
        path = f"/proposals/{proposal}" + ("?current=true" if latest else "")
        current = await self._request("GET", path, approval=True)
        record: JsonValue = current.json()
        if not isinstance(record, dict):
            raise httpx.DecodingError(
                "Malformed proposal status", request=current.request
            )
        if (
            record.get("run_id") != run_id
            or (record.get("id") == proposal_id and record.get("digest") != digest)
            or (not latest and record.get("id") != proposal_id)
        ):
            raise ValueError("Proposal changed; refresh before approving")
        return record

    async def _approve(self, run_id: str, proposal_id: str, digest: str) -> AgentView:
        proposal = quote(proposal_id, safe="")
        record = await self._approval_record(run_id, proposal_id, digest)
        if record.get("state") == "pending":
            await self._request(
                "POST",
                f"/proposals/{proposal}/approve",
                json_body={"digest": digest},
                approval=True,
            )
        elif record.get("state") != "approved":
            raise ValueError("Proposal is no longer executable")
        response = await self._request(
            "POST", f"/proposals/{proposal}/execute", approval=True
        )
        result = response.json()
        if not isinstance(result, dict) or (result.get("id"), result.get("digest")) != (
            proposal_id,
            digest,
        ):
            raise httpx.DecodingError(
                "Execution returned a different proposal", request=response.request
            )
        view = approval_execution_view(run_id, result)
        if view is None:
            raise httpx.DecodingError(
                "Execution returned no outcome", request=response.request
            )
        self._proposals.pop(run_id, None)
        self._authoritative.discard(run_id)
        return view

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, JsonValue] | None = None,
        approval: bool = False,
        connection: str | None = None,
    ) -> httpx.Response:
        token = self.token() if callable(self.token) else self.token
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        if connection:
            headers["X-Connection-Set"] = connection
        async with httpx.AsyncClient(
            timeout=30,
            follow_redirects=False,
            transport=self.transport,
            trust_env=False,
        ) as client:
            response = await client.request(
                method,
                f"{self.approval_url if approval else self.base_url}{path}",
                json=json_body,
                headers=headers,
            )
        response.raise_for_status()
        return response

    def _view(self, run: _AgentRun) -> AgentView:
        if run.conversation_id is not None:
            self._conversation_id = run.conversation_id
        self._authoritative.discard(run.run_id)
        self._proposals.pop(run.run_id, None)
        proposal = _proposal_view(run.proposal) if run.proposal is not None else None
        if proposal is not None:
            self._proposals[run.run_id] = (proposal.proposal_id, proposal.digest)
        decisions: tuple[Decision, ...] = ("reject",) if proposal is not None else ()
        if (
            proposal is not None
            and run.proposal is not None
            and run.proposal.authoritative
            and self.approval_url is not None
        ):
            self._authoritative.add(run.run_id)
            decisions = ("approve", "reject")
        message = run.message
        if run.status == "completed":
            message += " This is an agent reply, not a new provider execution."
        return AgentView(
            run.run_id,
            _agent_state(run.status),
            message,
            proposal=proposal,
            available_decisions=decisions,
            can_revise_kickoff=bool(
                "approve" in decisions
                and run.proposal
                and run.proposal.tool_name == "propose_project_kickoff"
            ),
        )


def session_agent_client(
    agent_url: str,
    api_url: str,
    account: HTTPAccountClient,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> HTTPAgentClient:
    """Bind an agent client to one signed-in account's session and connections.

    Every interface uses this so approval always goes through the API's
    authoritative ``/approved`` routes with the account's current connection set.
    """
    return HTTPAgentClient(
        agent_url,
        account.session_token,
        approval_url=api_url.rstrip("/") + "/approved",
        connection_set=account.connection_set,
        transport=transport,
    )


def approval_execution_view(
    run_id: str, record: dict[str, JsonValue]
) -> AgentView | None:
    """Render authoritative execution separately from the agent's original draft."""
    if not isinstance(record, dict) or record.get("run_id") != run_id:
        raise httpx.DecodingError("Execution returned the wrong run")
    state, outcome = record.get("state"), record.get("outcome")
    if not isinstance(state, str):
        raise httpx.DecodingError("Malformed execution state")
    if state in {"pending", "approved"}:
        return None
    if state in {"expired", "superseded"}:
        return AgentView(
            run_id,
            "failed",
            "Proposal expired or changed; create a new proposal and review it again.",
        )
    if state == "cancelled":
        return AgentView(
            run_id, "cancelled", "Run cancelled; completed effects are not undone."
        )
    if state not in {"succeeded", "failed", "uncertain"}:
        raise httpx.DecodingError("Unknown execution state")
    if state == "succeeded" and isinstance(outcome, dict):
        result = workflow_response(httpx.Response(201, json=outcome))
    elif isinstance(outcome, dict) and "failed_step" in outcome:
        result = workflow_response(httpx.Response(502, json=outcome))
    else:
        try:
            progress = WorkflowProgress.model_validate(record.get("progress", {}))
        except ValidationError:
            raise httpx.DecodingError("Malformed execution progress") from None
        result = workflow_response(
            httpx.Response(
                502,
                json={
                    "error": {
                        "code": "provider_error",
                        "message": "Inspect recorded outcomes before any new run",
                        "retryable": False,
                    },
                    "failed_step": "configuration",
                    "failure_stage": "operation",
                    "steps": progress.model_dump(mode="json"),
                },
            )
        )
    if state == "uncertain":
        result = replace(
            result,
            state="uncertain",
            message="Outcome uncertain; do not replay. Inspect retained references.",
        )
    action = record.get("action")
    changes = action.get("changes") if isinstance(action, dict) else None
    path = changes.get("document_path") if isinstance(changes, dict) else None
    if state == "uncertain" and isinstance(path, str):
        result = replace(
            result, guidance=f"{result.guidance} Approved document path: {path}"
        )
    return AgentView(run_id, result.state, result.message, result=result)


def _validate_response[ModelType: BaseModel](
    response: httpx.Response, model: type[ModelType]
) -> ModelType:
    try:
        return model.model_validate(response.json())
    except (ValueError, ValidationError):
        raise httpx.DecodingError(
            "Agent service returned an invalid response", request=response.request
        ) from None


def _proposal_view(proposal: _AgentProposal) -> Proposal:
    changes = proposal.exact_changes
    displayed: tuple[ProposedChange, ...]
    if proposal.tool_name == "propose_project_kickoff":
        event = changes.get("event")
        event_fields = event if isinstance(event, dict) else {}
        displayed = (
            ProposedChange(
                "create",
                proposal.storage_destination or "Cloud Storage",
                str(changes.get("document_path", "Configured document destination")),
                {},
                {
                    "path": str(changes.get("document_path", "")),
                    "content": str(changes.get("document_content", "")),
                },
            ),
            ProposedChange(
                "create",
                "Issue Tracker",
                "Configured issue-tracker destination",
                {},
                {"title": str(changes.get("issue_title", ""))},
            ),
            ProposedChange(
                "create",
                "Calendar",
                "Configured calendar",
                {},
                {
                    key: str(event_fields.get(key, ""))
                    for key in ("title", "start", "end")
                },
            ),
        )
    else:
        displayed = (
            ProposedChange(
                _operation(proposal.method),
                "Team 2 API",
                proposal.target,
                {},
                {
                    "exact changes": json.dumps(
                        proposal.exact_changes, sort_keys=True, ensure_ascii=False
                    )
                },
            ),
        )
    return Proposal(
        proposal.proposal_id,
        proposal.digest,
        proposal.method,
        proposal.target,
        proposal.effects,
        displayed,
        proposal.connection_set_id if proposal.authoritative else None,
    )


def _operation(method: str) -> Literal["create", "update", "delete"]:
    if method == "POST":
        return "create"
    if method == "DELETE":
        return "delete"
    return "update"


def _agent_state(status: str) -> State:
    if status == "completed":
        return "succeeded"
    if status == "needs_clarification":
        return "needs clarification"
    if status == "approval_required":
        return "awaiting approval"
    if status == "cancelled":
        return "cancelled"
    return "failed"
