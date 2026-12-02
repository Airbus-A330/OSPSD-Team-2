"""The approved execution API binds session, run, proposal and connections."""

from contextlib import contextmanager
import time

from fastapi.testclient import TestClient

from agent_service.contracts import AgentRequest, StoredRun
from agent_service.store import SQLiteRunStore
from app.approvals import ApprovalStore
from app.identity import IdentityStore
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.user_workflow import UserWorkflowResolver
from tests.test_project_kickoff_workflow import configured_workflow


def test_approval_and_execution_are_bound_to_owner_and_connection_set(
    tmp_path, monkeypatch
):
    identity = IdentityStore(tmp_path / "identity.sqlite")
    now = int(time.time())
    ta = identity.create_session("a", expires_at=now + 600).token
    tb = identity.create_session("b", expires_at=now + 600).token
    a, b = identity.authenticate(ta), identity.authenticate(tb)
    assert a and b
    connections = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for owner in (a, b):
        for provider in ("calendar", "storage", "issue_tracker"):
            connections.connect(
                owner, provider, ProviderConnection("target", "", None, owner.encode())
            )
    set_a, set_b = connections.connection_set(a), connections.connection_set(b)
    runs = SQLiteRunStore(tmp_path / "runs.sqlite")
    assert runs.save_owned(
        "run-a",
        StoredRun(request=AgentRequest(goal="kickoff")),
        a,
        "conversation-a",
        existing=False,
    )
    assert runs.save_owned(
        "run-a2",
        StoredRun(request=AgentRequest(goal="kickoff")),
        a,
        "conversation-a2",
        existing=False,
    )
    calls = []

    @contextmanager
    def build(selected):
        assert all(c.credential == a.encode() for c in selected.values())
        workflow, workflow_calls, *_ = configured_workflow()
        calls.append(workflow_calls)
        yield workflow

    resolver = UserWorkflowResolver(connections, build)
    monkeypatch.setattr(
        "app.main.configured_resolver", lambda *args, **kwargs: resolver
    )
    app = create_app(
        connections=connections,
        dropbox_app_key="key",
        dropbox_app_secret="secret",
        approval_store=ApprovalStore(tmp_path / "approval.sqlite"),
        owns_run=lambda owner, run_id: runs.owns_run(run_id, owner),
    )
    app.state.identity_store = identity
    headers_a, headers_b = (
        {"Authorization": f"Bearer {ta}"},
        {"Authorization": f"Bearer {tb}"},
    )
    action = {
        "tool": "project_kickoff",
        "method": "POST",
        "target": "/workflows/project-kickoff",
        "connection_id": set_a,
        "changes": {
            "event": {
                "title": "Kickoff",
                "start": "2030-01-07T15:00:00Z",
                "end": "2030-01-07T16:00:00Z",
            },
            "document_path": "/kickoff.md",
            "document_content": "agenda",
            "issue_title": "Follow up",
        },
    }
    with TestClient(app) as client:
        assert (
            client.post(
                "/approved/proposals",
                headers=headers_b,
                json={"run_id": "run-a", "action": action},
            ).status_code
            == 404
        )
        wrong_set = {**action, "connection_id": set_b}
        assert (
            client.post(
                "/approved/proposals",
                headers=headers_a,
                json={"run_id": "run-a", "action": wrong_set},
            ).status_code
            == 403
        )
        response = client.post(
            "/approved/proposals",
            headers=headers_a,
            json={"run_id": "run-a", "action": action},
        )
        assert response.status_code == 201
        record = response.json()
        path = f"/approved/proposals/{record['id']}"
        assert client.post(path + "/execute", headers=headers_a).status_code == 409
        assert client.get(path, headers=headers_b).status_code == 404
        assert (
            client.post(
                path + "/approve", headers=headers_b, json={"digest": record["digest"]}
            ).status_code
            == 404
        )
        assert client.post(path + "/execute", headers=headers_b).status_code == 404
        assert calls == []
        assert (
            client.post(
                path + "/approve", headers=headers_a, json={"digest": record["digest"]}
            ).status_code
            == 200
        )
        assert (
            client.post(
                path + "/execute", headers={**headers_a, "X-Connection-Set": set_b}
            ).status_code
            == 403
        )
        assert calls == []
        assert client.post(path + "/execute", headers=headers_a).status_code == 200
        assert calls == [["storage", "issue_tracker", "calendar"]]
        assert client.post(path + "/execute", headers=headers_a).status_code == 409
        second = client.post(
            "/approved/proposals",
            headers=headers_a,
            json={"run_id": "run-a2", "action": action},
        ).json()
        second_path = f"/approved/proposals/{second['id']}"
        assert (
            client.post(
                second_path + "/approve",
                headers=headers_a,
                json={"digest": second["digest"]},
            ).status_code
            == 200
        )
        connections.connect(
            a,
            "issue_tracker",
            ProviderConnection("new-target", "", None, b"replacement"),
        )
        assert (
            client.post(second_path + "/execute", headers=headers_a).status_code == 403
        )
        assert len(calls) == 1
