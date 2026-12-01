"""Malformed approval responses and transport errors never grant authority."""

import json

import httpx
import pytest

from agent_service.approvals import ApprovalApiError, HttpProposalRegistrar
from agent_service.contracts import Proposal


@pytest.fixture
def draft():
    return Proposal(
        proposal_id="proposal-draft",
        digest="d" * 64,
        tool_name="propose_project_kickoff",
        method="POST",
        target="/workflows/project-kickoff",
        exact_changes={"title": "test"},
        effects=(),
    )


@pytest.mark.parametrize(
    "fault",
    ["wrong_changes", "wrong_run", "bad_id", "bad_digest", "timeout", "redirect"],
)
def test_failed_registration_is_sanitized_and_never_approved(draft, fault):
    requests = []

    def respond(request):
        requests.append(request)
        if fault == "timeout":
            raise httpx.ReadTimeout("private upstream diagnostic", request=request)
        if fault == "redirect":
            return httpx.Response(
                307, headers={"location": "https://untrusted.example"}
            )
        body = json.loads(request.content)
        record = {"id": "a" * 32, "digest": "b" * 64, "state": "pending", **body}
        if fault == "wrong_changes":
            record["action"]["changes"] = {"title": "altered"}
        elif fault == "wrong_run":
            record["run_id"] = "other"
        elif fault == "bad_id":
            record["id"] = "../execute"
        else:
            record["digest"] = "not-a-digest"
        return httpx.Response(201, json=record)

    with httpx.Client(
        base_url="https://approved.example/", transport=httpx.MockTransport(respond)
    ) as client:
        registrar = HttpProposalRegistrar(client, "connection")
        with pytest.raises(ApprovalApiError) as error:
            registrar.register("run-1", draft)
        assert "private" not in str(error.value)
    assert len(requests) == 1
    assert requests[0].url.path == "/proposals"


@pytest.mark.parametrize("remaining", [0, -1, float("nan"), float("inf")])
def test_invalid_remaining_budget_never_starts_request(draft, remaining):
    requests = []
    with httpx.Client(
        base_url="https://approved.example/",
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(500)
        ),
    ) as client:
        with pytest.raises(ApprovalApiError):
            HttpProposalRegistrar(client, "connection").register(
                "run-1", draft, timeout_seconds=remaining
            )
    assert requests == []


@pytest.mark.parametrize("remaining,expected", [(2.5, 2.5), (100, 10)])
def test_registration_timeout_is_capped_by_remaining_budget(draft, remaining, expected):
    def respond(request):
        assert request.extensions["timeout"]["read"] == expected
        body = json.loads(request.content)
        return httpx.Response(
            201, json={"id": "a" * 32, "digest": "b" * 64, "state": "pending", **body}
        )

    with httpx.Client(
        base_url="https://approved.example/", transport=httpx.MockTransport(respond)
    ) as client:
        result = HttpProposalRegistrar(client, "connection").register(
            "run-1", draft, timeout_seconds=remaining
        )
    assert result.authoritative


@pytest.mark.parametrize(
    "fault", ["cancelled_false", "rollback_claim", "missing", "invalid_json"]
)
def test_cancellation_requires_a_valid_acknowledgement(fault):
    requests = []

    def respond(request):
        requests.append(request)
        if fault == "invalid_json":
            return httpx.Response(200, text="not JSON")
        body = {"cancelled": True, "previous_effects_undone": False}
        if fault == "cancelled_false":
            body["cancelled"] = False
        elif fault == "rollback_claim":
            body["previous_effects_undone"] = True
        else:
            body = {}
        return httpx.Response(200, json=body)

    with httpx.Client(
        base_url="https://approved.example/", transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises(ApprovalApiError):
            HttpProposalRegistrar(client, "connection").cancel("run-1")
    assert len(requests) == 1


@pytest.mark.parametrize("run_id", ["../proposals/abc/execute", "", "a/b", "x" * 129])
def test_cancellation_cannot_be_used_as_path_traversal(run_id):
    requests = []
    with httpx.Client(
        base_url="https://approved.example/",
        transport=httpx.MockTransport(
            lambda request: requests.append(request) or httpx.Response(200)
        ),
    ) as client:
        with pytest.raises(ApprovalApiError):
            HttpProposalRegistrar(client, "connection").cancel(run_id)
    assert requests == []
