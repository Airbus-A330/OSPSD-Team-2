"""Send deterministic kickoff proposals through Team 2's approval API."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, Field, JsonValue

from app.workflows import ProjectKickoffRequest
from interface.agent_client import approval_execution_view
from interface.clients import (
    ExecutionView,
    STEP_LABELS,
    StepView,
    uncertain_result,
    validate_service_url,
)


class ManualProposal(BaseModel):
    """Fields needed to confirm the exact API-issued proposal."""

    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    run_id: str = Field(pattern=r"^manual-[a-f0-9]{32}$")
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    action: dict[str, JsonValue]
    state: str
    storage_destination: str | None = None


@dataclass(frozen=True)
class HTTPManualKickoffClient:
    """Use the same consent, execution and recorded outcomes as the assistant."""

    base_url: str
    token: Callable[[], str]
    connection_set: Callable[[], Awaitable[str]]
    transport: httpx.AsyncBaseTransport | None = None

    def __post_init__(self) -> None:
        validate_service_url(self.base_url, "INTERFACE_API_URL")

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url.rstrip("/") + "/approved/",
            headers={"Authorization": "Bearer " + self.token()},
            timeout=90,
            trust_env=False,
            follow_redirects=False,
            transport=self.transport,
        )

    async def review(self, kickoff: ProjectKickoffRequest) -> ManualProposal:
        """Register a draft and verify the API returned the exact requested changes."""
        revision = await self.connection_set()
        changes = kickoff.model_dump(mode="json")
        async with self._client() as client:
            response = await client.post(
                "manual-proposals", json={"connection_id": revision, "kickoff": changes}
            )
            response.raise_for_status()
        proposal = ManualProposal.model_validate(response.json())
        if proposal.state != "pending" or proposal.action != {
            "tool": "project_kickoff",
            "method": "POST",
            "target": "/workflows/project-kickoff",
            "connection_id": revision,
            "changes": changes,
        }:
            raise ValueError("Manual proposal did not match the submitted kickoff")
        return proposal

    async def reject(self, proposal: ManualProposal) -> None:
        """Invalidate a rejected manual proposal in the authoritative store."""
        async with self._client() as client:
            (
                await client.post(f"manual-proposals/{proposal.id}/reject")
            ).raise_for_status()

    async def execute(self, proposal: ManualProposal) -> ExecutionView:
        """Send consent once and dispatch once. Never replay a lost response."""
        path = f"proposals/{proposal.id}"
        try:
            async with self._client() as client:
                consent = await client.post(
                    path + "/approve", json={"digest": proposal.digest}
                )
                if consent.status_code in {401, 403, 404, 409}:
                    return ExecutionView(
                        "failed",
                        "The service refused this approval.",
                        "Check your session and connections, then review a fresh proposal.",
                        tuple(
                            StepView(label, "not attempted")
                            for label in STEP_LABELS.values()
                        ),
                    )
                consent.raise_for_status()
                executed = await client.post(path + "/execute")
                if executed.is_success:
                    return self._result(proposal, executed.json())
        except (ValueError, httpx.HTTPError):
            pass  # A lost response does not establish whether dispatch occurred.
        return uncertain_result()

    async def status(self, proposal: ManualProposal) -> ExecutionView:
        """Read stored execution status without sending consent or dispatching."""
        async with self._client() as client:
            response = await client.get(f"proposals/{proposal.id}")
            response.raise_for_status()
        return self._result(proposal, response.json())

    @staticmethod
    def _result(
        proposal: ManualProposal, record: dict[str, JsonValue]
    ) -> ExecutionView:
        if (
            not isinstance(record, dict)
            or record.get("id") != proposal.id
            or record.get("digest") != proposal.digest
        ):
            raise ValueError("Execution did not match the reviewed proposal")
        view = approval_execution_view(proposal.run_id, record)
        return view.result if view is not None and view.result else uncertain_result()
