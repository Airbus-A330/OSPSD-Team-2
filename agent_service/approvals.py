"""HTTP-only registration of agent drafts with the authoritative approval API."""

import math
import re
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictStr

from agent_service.contracts import Proposal


class ApprovalApiError(RuntimeError):
    """Sanitized approval-boundary failure; never includes credentials/response text."""


class ProposalRegistrar(Protocol):
    """Per-user API client; expected owner comes from verified server context."""

    def register(
        self,
        run_id: str,
        proposal: Proposal,
        *,
        timeout_seconds: float | None = None,
        owner: str | None = None,
    ) -> Proposal:
        """Return the API-issued ID/digest after validating its principal."""

    def cancel(self, run_id: str, *, owner: str | None = None) -> None:
        """Confirm cancellation for the same authenticated principal."""

    def inspect(
        self,
        proposal_id: str,
        *,
        timeout_seconds: float | None = None,
        owner: str | None = None,
        current: bool = False,
    ) -> dict[str, JsonValue]:
        """Read matching-principal execution state without replay."""


class _RegisteredProposal(BaseModel):
    """Validated authoritative response; unrelated read extensions are ignored."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    id: StrictStr = Field(pattern=r"^[0-9a-f]{32}$")
    digest: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    run_id: StrictStr
    owner: StrictStr | None = None
    action: dict[str, JsonValue]
    storage_destination: StrictStr | None = None
    state: Literal["pending"]


class HttpProposalRegistrar:
    """Use a caller-owned authenticated HTTP client; never expose it to the model.

    Client base URL must target the approval API (normally /approved/). The
    connection-set reference comes from trusted per-user composition, not model
    output. This client cannot approve or execute proposals and never retries.
    """

    def __init__(
        self,
        client: httpx.Client,
        connection_set_id: str | None,
        *,
        timeout_seconds: float = 10,
    ) -> None:
        if connection_set_id is not None and not connection_set_id.strip():
            raise ValueError("Connection reference required")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Positive finite API timeout required")
        self._timeout = timeout_seconds
        self._client = client
        self._connection = connection_set_id

    def register(
        self,
        run_id: str,
        proposal: Proposal,
        *,
        timeout_seconds: float | None = None,
        owner: str | None = None,
    ) -> Proposal:
        """Register exact changes within the remaining budget, never granting consent."""
        if self._connection is None:
            raise ApprovalApiError("A connection reference is required for proposals")
        timeout = self._remaining_timeout(timeout_seconds)
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", run_id):
            raise ApprovalApiError("Invalid run reference")
        if (proposal.tool_name, proposal.method, proposal.target) != (
            "propose_project_kickoff",
            "POST",
            "/workflows/project-kickoff",
        ):
            raise ApprovalApiError("Unsupported proposal")
        action = {
            "tool": "project_kickoff",
            "method": proposal.method,
            "target": proposal.target,
            "connection_id": self._connection,
            "changes": proposal.exact_changes,
        }
        try:
            response = self._client.post(
                "proposals",
                json={"run_id": run_id, "action": action},
                timeout=timeout,
                follow_redirects=False,
            )
            response.raise_for_status()
            record = _RegisteredProposal.model_validate_json(response.content)
            if (
                record.action != action
                or record.run_id != run_id
                or (owner is not None and record.owner != owner)
            ):
                raise ApprovalApiError("Approval API returned a mismatched proposal")
            return proposal.model_copy(
                update={
                    "proposal_id": record.id,
                    "digest": record.digest,
                    "authoritative": True,
                    "connection_set_id": self._connection,
                    "storage_destination": record.storage_destination,
                    "effects": (
                        *proposal.effects,
                        f"Connection set: {self._connection}",
                    ),
                }
            )
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ApprovalApiError(
                "Approval API unavailable or returned invalid data"
            ) from None

    def _remaining_timeout(self, remaining: float | None) -> float:
        if remaining is None:
            return self._timeout
        if not math.isfinite(remaining) or remaining <= 0:
            raise ApprovalApiError("No approval API time budget remains")
        return min(self._timeout, remaining)

    def inspect(
        self,
        proposal_id: str,
        *,
        timeout_seconds: float | None = None,
        owner: str | None = None,
        current: bool = False,
    ) -> dict[str, JsonValue]:
        """Read API-owned execution status without changing it."""
        timeout = self._remaining_timeout(timeout_seconds)
        if not re.fullmatch(r"[0-9a-f]{32}", proposal_id):
            raise ApprovalApiError("Invalid authoritative proposal ID")
        try:
            response = self._client.get(
                f"proposals/{proposal_id}",
                params={"current": "true"} if current else None,
                timeout=timeout,
                follow_redirects=False,
            )
            response.raise_for_status()
            record: dict[str, JsonValue] = response.json()
            if (
                not isinstance(record, dict)
                or not isinstance(record.get("id"), str)
                or not re.fullmatch(r"[0-9a-f]{32}", str(record["id"]))
                or (not current and record["id"] != proposal_id)
            ) or (owner is not None and record.get("owner") != owner):
                raise ApprovalApiError("Mismatched proposal")
            return record
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ApprovalApiError("Approval status unavailable") from None

    def cancel(self, run_id: str, *, owner: str | None = None) -> None:
        """Confirm cancellation or raise a sanitized error; never retry execution."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", run_id):
            raise ApprovalApiError("Invalid run reference")
        try:
            response = self._client.post(
                f"runs/{run_id}/cancel", timeout=self._timeout, follow_redirects=False
            )
            response.raise_for_status()
            acknowledgement = response.json()
            if (
                not isinstance(acknowledgement, dict)
                or acknowledgement.get("cancelled") is not True
                or acknowledgement.get("previous_effects_undone") is not False
                or (owner is not None and acknowledgement.get("owner") != owner)
            ):
                raise ApprovalApiError("Approval cancellation could not be confirmed")
        except (httpx.HTTPError, ValueError, TypeError):
            raise ApprovalApiError(
                "Approval cancellation could not be confirmed"
            ) from None
