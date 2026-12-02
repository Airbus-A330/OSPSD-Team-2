"""The approved execution API binds session, run, proposal and connections."""

import asyncio
from contextlib import contextmanager

import httpx
import time

import pytest
from unittest.mock import Mock
from app.models import Event
from fastapi.testclient import TestClient

from agent_service.approvals import HttpProposalRegistrar
from agent_service.contracts import AgentRequest, ModelDecision, StoredRun, ToolCall
from agent_service.main import create_agent_app
from agent_service.model import ScriptedModel
from agent_service.store import SQLiteRunStore
from app.approvals import ApprovalStore
from app.identity import IdentityStore
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.user_workflow import UserWorkflowResolver
from interface.account_client import HTTPAccountClient
from interface.agent_client import HTTPAgentClient
from tests.agent.conftest import ControlledApi, build_service
from tests.test_project_kickoff_workflow import configured_workflow


@pytest.mark.parametrize("event", ["refresh", "reconnect", "target", "disconnect"])
def test_approval_tracks_connection_revision(tmp_path, monkeypatch, event):
    identities = IdentityStore(tmp_path / "identity.db")
    token = identities.create_session("a", expires_at=int(time.time()) + 600).token
    owner = identities.authenticate(token)
    assert owner
    store = ProviderConnectionStore(tmp_path / "connections.db", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        expired = provider == "storage" and event == "refresh"
        store.connect(
            owner,
            provider,
            ProviderConnection(
                "target",
                "",
                1 if expired else None,
                b'{"refresh_token":"old"}' if expired else b"old",
            ),
        )
    set_id = store.connection_set(owner)
    runs = SQLiteRunStore(tmp_path / "runs.db")
    assert runs.save_owned(
        "run",
        StoredRun(request=AgentRequest(goal="kickoff")),
        owner,
        "conversation",
        existing=False,
    )
    calls = []

    @contextmanager
    def build(connections):
        workflow, steps, *_ = configured_workflow()
        calls.append(steps)
        yield workflow

    resolver = UserWorkflowResolver(store, build)
    monkeypatch.setattr(
        "app.main.configured_resolver", lambda *args, **kwargs: resolver
    )
    app = create_app(
        connections=store,
        dropbox_app_key="key",
        dropbox_app_secret="secret",
        approval_store=ApprovalStore(tmp_path / "approvals.db"),
        owns_run=lambda user, run: runs.owns_run(run, user),
    )
    app.state.identity_store = identities
    headers = {"Authorization": f"Bearer {token}"}
    action = {
        "tool": "project_kickoff",
        "method": "POST",
        "target": "/workflows/project-kickoff",
        "connection_id": set_id,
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
        response = client.post(
            "/approved/proposals",
            headers=headers,
            json={"run_id": "run", "action": action},
        )
        assert response.status_code == 201
        proposal = response.json()
        path = f"/approved/proposals/{proposal['id']}"
        assert (
            client.post(
                path + "/approve", headers=headers, json={"digest": proposal["digest"]}
            ).status_code
            == 200
        )
        if event == "refresh":

            class OAuth:
                def __init__(self, provider):
                    assert provider == "storage"

                def refresh(self, token):
                    assert token == "old"
                    return {"refresh_token": "old", "access_token": "new"}, 3600

            monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)
        elif event == "reconnect":
            store.connect(
                owner, "storage", ProviderConnection("target", "", None, b"replacement")
            )
        elif event == "target":
            assert store.change_target(owner, "storage", "new-target")
        else:
            assert store.disconnect(owner, "storage")
        assert (store.connection_set(owner) == set_id) == (event == "refresh")
        assert client.post(path + "/execute", headers=headers).status_code == (
            200 if event == "refresh" else 403
        )
        assert calls == (
            [["storage", "issue_tracker", "calendar"]] if event == "refresh" else []
        )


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
        reads = []
        calendar_providers = []

        @contextmanager
        def calendar(connection):
            reads.append(connection.account_id)
            provider = Mock()
            calendar_providers.append(provider)
            provider.get_event.return_value = Event(
                id="event-123",
                title="Kickoff",
                start="2030-01-07T15:00:00Z",
                end="2030-01-07T16:00:00Z",
            )
            yield provider

        monkeypatch.setattr("app.main.user_calendar_provider", calendar)
        assert client.get("/runs/run-a/calendar", headers=headers_b).status_code == 404
        assert reads == []
        verification = client.get("/runs/run-a/calendar", headers=headers_a)
        assert verification.status_code == 200
        assert verification.json()["calendar"]["id"] == "event-123"
        assert reads == ["target"]
        calendar_providers[0].create_event.assert_not_called()
        calendar_providers[0].replace_event.assert_not_called()
        calendar_providers[0].delete_event.assert_not_called()
        assert client.post(path + "/execute", headers=headers_a).status_code == 409
        existing_calendar = connections.get(a, "calendar")
        assert existing_calendar
        connections.mark_attention(a, "calendar", expected=existing_calendar)
        attention = client.get("/runs/run-a/calendar", headers=headers_a)
        assert attention.status_code == 503
        assert "reconnect" in attention.text
        assert reads == ["target"]
        assert connections.disconnect(a, "calendar")
        disconnected = client.get("/runs/run-a/calendar", headers=headers_a)
        assert disconnected.status_code == 503
        assert "reconnect" in disconnected.text
        assert reads == ["target"]
        connections.connect(a, "calendar", existing_calendar)
        action["connection_id"] = connections.connection_set(a)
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


def test_signed_in_client_registers_and_executes_via_actual_agent_api(
    tmp_path, monkeypatch
):
    identities = IdentityStore(tmp_path / "identity.db")
    token = identities.create_session(
        "fixture", expires_at=int(time.time()) + 600
    ).token
    owner = identities.authenticate(token)
    assert owner
    connections = ProviderConnectionStore(tmp_path / "connections.db", b"k" * 32)
    for provider in ("storage", "issue_tracker", "calendar"):
        connections.connect(
            owner, provider, ProviderConnection("fixture-target", "", None, b"fixture")
        )
    workflow, calls, *_ = configured_workflow()

    @contextmanager
    def build(_connections):
        yield workflow

    monkeypatch.setattr(
        "app.main.configured_resolver",
        lambda *args, **kwargs: UserWorkflowResolver(connections, build),
    )
    runs = SQLiteRunStore(tmp_path / "agent.sqlite3")
    application = create_app(
        connections=connections,
        dropbox_app_key="fixture",
        dropbox_app_secret="fixture",
        approval_store=ApprovalStore(tmp_path / "approvals.db"),
        owns_run=lambda owner, run: runs.owns_run(run, owner),
    )
    application.state.identity_store = identities
    decision = ModelDecision(
        action="tool_call",
        message="Review",
        tool_call=ToolCall(
            call_id="first",
            name="propose_project_kickoff",
            arguments={
                "event": {
                    "title": "Kickoff",
                    "start": "2030-01-07T15:00:00Z",
                    "end": "2030-01-07T16:00:00Z",
                },
                "document_path": "/controlled.md",
                "document_content": "agenda",
                "issue_title": "Follow up",
            },
        ),
    )
    service = build_service(tmp_path, ScriptedModel([decision]), ControlledApi())
    with TestClient(application) as api:

        def forward(target, request):
            response = target.request(
                request.method,
                request.url.path,
                headers=dict(request.headers),
                content=request.content,
            )
            return httpx.Response(response.status_code, content=response.content)

        @contextmanager
        def registrar(bearer, connection_set):
            with httpx.Client(
                base_url="http://testserver/approved/",
                headers={"Authorization": f"Bearer {bearer}"},
                transport=httpx.MockTransport(lambda request: forward(api, request)),
            ) as client:
                yield HttpProposalRegistrar(client, connection_set)

        with TestClient(create_agent_app(service, identities, registrar)) as agent:

            async def scenario():
                transport = httpx.MockTransport(
                    lambda request: forward(
                        agent if request.url.port == 8001 else api, request
                    )
                )
                account = HTTPAccountClient(
                    "http://localhost:8000", token=token, transport=transport
                )
                client = HTTPAgentClient(
                    "http://localhost:8001",
                    account.session_token,
                    connection_set=account.connection_set,
                    approval_url="http://localhost:8000/approved",
                    transport=transport,
                )
                view = await client.submit("Prepare kickoff")
                assert view.proposal and "approve" in view.available_decisions
                assert calls == []
                result = await client.decide(
                    view.run_id,
                    view.proposal.proposal_id,
                    view.proposal.digest,
                    "approve",
                    "",
                )
                assert result.state == "succeeded"
                assert (await client.refresh(view.run_id)).state == "succeeded"
                assert calls == ["storage", "issue_tracker", "calendar"]

            asyncio.run(scenario())
