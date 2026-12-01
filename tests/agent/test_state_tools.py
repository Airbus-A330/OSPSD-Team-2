"""Owned-run projection bounds and failure paths never expose conversation data."""

from unittest.mock import Mock

import pytest

from agent_service.approvals import ApprovalApiError
from agent_service.contracts import AgentRequest, StoredRun, ToolCall
from agent_service.state_tools import read_owned_run
from agent_service.tools import ToolRejectedError


def call(**arguments):
    return ToolCall(
        call_id="status",
        name="read_run_status",
        arguments={"run_id": "run-1", **arguments},
    )


def test_status_projection_does_not_reinject_original_request_or_action():
    run = StoredRun(
        request=AgentRequest(goal="sensitive-original-goal"),
        execution={
            "state": "uncertain",
            "action": {"changes": {"content": "sensitive-action-content"}},
            "progress": {"storage": {"document": {"path": "/agenda"}}},
        },
    )
    result = read_owned_run(call(), lambda run_id: run).observation
    assert result.outcome == "succeeded" and result.trust == "untrusted_tool_data"
    text = result.model_dump_json()
    assert "sensitive-original" not in text and "sensitive-action" not in text
    assert (
        result.result["execution"]["progress"]["storage"]["document"]["path"]
        == "/agenda"
    )


def test_owner_argument_is_rejected_before_loading_any_state():
    reader = Mock()
    with pytest.raises(ToolRejectedError, match="invalid_tool_arguments"):
        read_owned_run(call(owner="bob"), reader)
    reader.assert_not_called()


def test_unavailable_authoritative_status_is_not_guessed_or_leaked():
    reader = Mock(side_effect=ApprovalApiError("private upstream diagnostic"))
    observation = read_owned_run(call(), reader).observation
    assert observation.outcome == "failed"
    assert observation.result == {"code": "run_status_unavailable", "retryable": False}
    assert "private" not in observation.model_dump_json()


def test_oversized_status_is_rejected_before_model_context():
    run = StoredRun(
        request=AgentRequest(goal="Read state"),
        execution={
            "state": "uncertain",
            "outcome": {"title": "x" * 64_001},
        },
    )
    with pytest.raises(ToolRejectedError, match="run_status_too_large"):
        read_owned_run(call(), lambda run_id: run)
