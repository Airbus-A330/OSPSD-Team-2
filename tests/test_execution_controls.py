"""Durable budgets and guarded real workflow tests; providers are controlled."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from calendar_contract import Event
from fastapi.testclient import TestClient

from app.approval_api import create_approval_app
from app.approvals import ApprovalStore, ExactAction, ExecutionHalted, ExecutionLimits
from app.kickoff_execution import KickoffActions
from app.errors import PermissionDeniedError, ProviderUnavailableError
from app.workflows import ProjectKickoffWorkflow


@pytest.fixture
def ledger(tmp_path):
    store = ApprovalStore(tmp_path / "state.sqlite3")
    action = ExactAction(
        tool="kickoff", method="POST", target="/kickoff", connection_id="c", changes={}
    )
    proposal = store.propose("alice", "run", action, now=0, expires=100)
    store.approve("alice", proposal, action.digest(), now=1)
    store.claim(
        "alice",
        proposal,
        action,
        now=2,
        limits=ExecutionLimits(
            steps=2, seconds=10, tokens=10, cost_micros=10, retries=0
        ),
    )
    return store, proposal


@pytest.mark.parametrize(
    "charge",
    [
        {"steps": 3},
        {"tokens": 11},
        {"cost_micros": 11},
        {"retries": 1},
    ],
)
def test_exhaustion_remains_halted_after_restart(ledger, charge):
    store, proposal = ledger
    with pytest.raises(ExecutionHalted, match="limit_exhausted"):
        store.checkpoint("alice", proposal, now=3, **charge)
    with pytest.raises(ExecutionHalted, match="limit_exhausted"):
        ApprovalStore(store.path).checkpoint("alice", proposal, now=4, steps=0)


def test_deadline_stop_is_durable_even_if_wall_clock_moves_back(ledger):
    store, proposal = ledger
    with pytest.raises(ExecutionHalted, match="limit_exhausted"):
        store.checkpoint("alice", proposal, now=12, steps=0)
    with pytest.raises(ExecutionHalted, match="limit_exhausted"):
        ApprovalStore(store.path).checkpoint("alice", proposal, now=3, steps=0)


def test_usage_and_step_reservations_survive_restart_at_exact_limit(ledger):
    store, proposal = ledger
    store.checkpoint("alice", proposal, now=3, tokens=10, cost_micros=10)
    restarted = ApprovalStore(store.path)
    restarted.checkpoint("alice", proposal, now=4)
    with pytest.raises(ExecutionHalted):
        restarted.checkpoint("alice", proposal, now=5)


@pytest.mark.parametrize("charge", [{"tokens": -1}, {"retries": True}, {"steps": 0.5}])
def test_invalid_usage_cannot_refund_budget(ledger, charge):
    store, proposal = ledger
    with pytest.raises(ValueError):
        store.checkpoint("alice", proposal, now=3, **charge)


def test_concurrent_workers_cannot_overreserve_remaining_step(ledger):
    store, proposal = ledger
    store.checkpoint("alice", proposal, now=3)

    def reserve(_):
        try:
            ApprovalStore(store.path).checkpoint("alice", proposal, now=4)
        except ExecutionHalted:
            return False
        return True

    with ThreadPoolExecutor(max_workers=3) as workers:
        assert sum(workers.map(reserve, range(3))) == 1
    assert store.inspect("alice", proposal)["budget"]["halted"] == "limit_exhausted"


def test_other_user_cannot_consume_budget_or_change_progress(ledger):
    store, proposal = ledger
    with pytest.raises(ExecutionHalted):
        store.checkpoint("bob", proposal, now=3)
    with pytest.raises(ValueError):
        store.record_progress("bob", proposal, {"storage": "fake"})
    assert store.inspect("alice", proposal)["progress"] == {}


@pytest.fixture
def kickoff(tmp_path):
    store = ApprovalStore(tmp_path / "state.sqlite3")
    clock = [10.0]
    calls = []
    storage, issues, calendar = Mock(), Mock(), Mock()

    def create_document(path, content):
        calls.append("storage")
        return SimpleNamespace(id="d1", path=path)

    storage.create.side_effect = create_document
    issues.create_issue.side_effect = lambda title: (
        calls.append("issue") or SimpleNamespace(id="i1", title=title)
    )
    calendar.create.side_effect = lambda event: (
        calls.append("calendar") or Event(id="e1", **event.model_dump())
    )
    workflow = ProjectKickoffWorkflow(calendar, storage, issues)
    permission = Mock()
    resolver = Mock(side_effect=lambda owner, connection: nullcontext(workflow))
    actions = KickoffActions(permission, resolver)
    app = create_approval_app(
        store,
        lambda request: "alice",
        actions,
        clock=lambda: clock[0],
        owns_run=lambda owner, run: (owner, run) == ("alice", "run"),
    )
    client = TestClient(app)
    body = {
        "run_id": "run",
        "action": {
            "tool": "project_kickoff",
            "method": "POST",
            "target": "/workflows/project-kickoff",
            "connection_id": "alice-connections",
            "changes": {
                "event": {
                    "title": "Kickoff",
                    "start": "2026-12-01T10:00:00Z",
                    "end": "2026-12-01T11:00:00Z",
                },
                "document_path": "/agenda",
                "document_content": "Agenda",
                "issue_title": "Follow up",
            },
        },
    }
    response = client.post("/proposals", json=body)
    assert response.status_code == 201
    proposal = response.json()
    assert (
        client.post(
            f"/proposals/{proposal['id']}/approve", json={"digest": proposal["digest"]}
        ).status_code
        == 200
    )
    return store, client, proposal, clock, calls, storage, permission, resolver


def test_guarded_real_workflow_records_each_step_and_executes_once(kickoff):
    store, client, proposal, _, calls, _, _, resolver = kickoff
    response = client.post(f"/proposals/{proposal['id']}/execute")
    assert response.status_code == 200
    assert response.json()["state"] == "succeeded"
    assert calls == ["storage", "issue", "calendar"]
    resolver.assert_called_once_with("alice", "alice-connections")
    progress = ApprovalStore(store.path).inspect("alice", proposal["id"])["progress"]
    assert progress["storage"]["document"]["id"] == "d1"
    assert progress["calendar"]["event"]["id"] == "e1"
    assert client.post(f"/proposals/{proposal['id']}/execute").status_code == 409
    assert len(calls) == 3


def test_identity_revocation_between_steps_blocks_later_writes(kickoff):
    store, _, proposal, clock, calls, _, permission, resolver = kickoff
    identity = Mock(side_effect=["alice", "alice", "alice", PermissionError("revoked")])
    client = TestClient(
        create_approval_app(
            store,
            identity,
            KickoffActions(permission, resolver),
            clock=lambda: clock[0],
        )
    )
    response = client.post(f"/proposals/{proposal['id']}/execute")
    assert response.status_code == 502
    assert calls == ["storage"]
    assert (
        store.inspect("alice", proposal["id"])["progress"]["storage"]["document"]["id"]
        == "d1"
    )


@pytest.mark.parametrize(
    "error,state",
    [
        (PermissionDeniedError(), "failed"),
        (ProviderUnavailableError(), "uncertain"),
    ],
)
def test_provider_failure_keeps_shared_step_details_without_replay(
    kickoff, error, state
):
    store, client, proposal, _, calls, storage, _, _ = kickoff
    storage.create.side_effect = error
    response = client.post(f"/proposals/{proposal['id']}/execute")
    assert response.status_code == 200
    assert response.json()["state"] == state
    assert response.json()["outcome"]["failed_step"] == "storage"
    assert (
        response.json()["outcome"]["steps"]["issue_tracker"]["outcome"]
        == "not_attempted"
    )
    assert calls == []
    assert storage.create.call_count == 1
    assert client.post(f"/proposals/{proposal['id']}/execute").status_code == 409
    assert storage.create.call_count == 1


@pytest.mark.parametrize("stop", ["cancel", "deadline", "revoke"])
def test_stop_between_provider_steps_preserves_durable_progress(kickoff, stop):
    store, client, proposal, clock, calls, storage, permission, _ = kickoff
    original = storage.create.side_effect

    def create_then_stop(path, content):
        result = original(path, content)
        if stop == "cancel":
            store.cancel("alice", "run")
        elif stop == "deadline":
            clock[0] = 41
        else:
            permission.side_effect = PermissionError("private connection details")
        return result

    storage.create.side_effect = create_then_stop
    response = client.post(f"/proposals/{proposal['id']}/execute")
    assert response.status_code in {409, 502}
    assert calls == ["storage"]
    saved = ApprovalStore(store.path).inspect("alice", proposal["id"])
    assert saved["progress"]["storage"]["document"]["id"] == "d1"
    assert saved["state"] == "uncertain"
    assert "private connection" not in response.text
    assert client.post(f"/proposals/{proposal['id']}/execute").status_code in {403, 409}
    assert calls == ["storage"]
