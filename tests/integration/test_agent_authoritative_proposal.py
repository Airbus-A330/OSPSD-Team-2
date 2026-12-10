"""Scripted agent proposals use the authenticated authoritative API."""

from contextlib import contextmanager
import time

from fastapi.testclient import TestClient

from agent_service.approvals import HttpProposalRegistrar
from agent_service.contracts import ConversationMessage, ModelDecision, ToolCall
from agent_service.main import create_agent_app
from agent_service.model import ScriptedModel
from agent_service.store import SQLiteRunStore
from app.approvals import ApprovalStore
from app.identity import IdentityStore
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.user_workflow import UserWorkflowResolver
from tests.agent.conftest import ControlledApi, build_service
from tests.agent.test_tools import KICKOFF_ARGUMENTS
from tests.test_project_kickoff_workflow import configured_workflow


def test_agent_registers_authoritative_proposal_and_owned_approval_executes(
    tmp_path, monkeypatch
):
    identities = IdentityStore(tmp_path / "identity.sqlite")
    expiry = int(time.time()) + 600
    token_a = identities.create_session("a", expires_at=expiry).token
    token_b = identities.create_session("b", expires_at=expiry).token
    owner = identities.authenticate(token_a)
    assert owner
    connections = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        connections.connect(
            owner, provider, ProviderConnection("target", "", None, b"owner-secret")
        )
    set_id = connections.connection_set(owner)
    effects = []

    @contextmanager
    def build(selected):
        assert all(value.credential == b"owner-secret" for value in selected.values())
        workflow, calls, *_ = configured_workflow()
        effects.append(calls)
        yield workflow

    resolver = UserWorkflowResolver(connections, build)
    monkeypatch.setattr(
        "app.main.configured_resolver", lambda *args, **kwargs: resolver
    )
    runs = SQLiteRunStore(tmp_path / "agent.sqlite3")
    api = create_app(
        connections=connections,
        dropbox_app_key="key",
        dropbox_app_secret="secret",
        approval_store=ApprovalStore(tmp_path / "approval.sqlite"),
        owns_run=lambda user, run_id: runs.owns_run(run_id, user),
    )
    api.state.identity_store = identities

    @contextmanager
    def registrar(token, connection_set):
        with TestClient(
            api,
            base_url="https://testserver/approved/",
            headers={"Authorization": f"Bearer {token}"},
        ) as client:
            yield HttpProposalRegistrar(client, connection_set)

    model = ScriptedModel(
        [
            ModelDecision(action="clarification", message="Which date should I use?"),
            ModelDecision(
                action="tool_call",
                message="Prepare proposal",
                tool_call=ToolCall(
                    call_id="1",
                    name="propose_project_kickoff",
                    arguments=KICKOFF_ARGUMENTS,
                ),
            ),
        ]
    )
    agent = create_agent_app(
        build_service(tmp_path, model, ControlledApi()), identities, registrar
    )
    a = {"Authorization": f"Bearer {token_a}", "X-Connection-Set": set_id}
    b = {"Authorization": f"Bearer {token_b}"}
    with TestClient(agent) as agent_client, TestClient(api) as api_client:
        first = agent_client.post(
            "/agent/requests", headers=a, json={"goal": "Prepare the kickoff"}
        ).json()
        assert first["status"] == "needs_clarification"
        response = agent_client.post(
            "/agent/requests",
            headers=a,
            json={"goal": "January 7", "conversation_id": first["conversation_id"]},
        )
        assert model.contexts[-1].goal == "January 7"
        assert model.contexts[-1].conversation == [
            ConversationMessage(role="user", content="Prepare the kickoff"),
            ConversationMessage(role="assistant", content="Which date should I use?"),
        ]
        assert response.status_code == 200
        proposal = response.json()["proposal"]
        assert response.json()["status"] == "approval_required"
        assert proposal["authoritative"] is True
        assert proposal["connection_set_id"] == set_id
        assert token_a not in response.text
        path = f"/approved/proposals/{proposal['proposal_id']}"
        assert (
            api_client.post(
                path + "/approve", headers=b, json={"digest": proposal["digest"]}
            ).status_code
            == 404
        )
        assert api_client.post(path + "/execute", headers=a).status_code == 409
        assert effects == []
        assert (
            api_client.post(
                path + "/approve", headers=a, json={"digest": proposal["digest"]}
            ).status_code
            == 200
        )
        assert api_client.post(path + "/execute", headers=a).status_code == 200
        assert effects == [["storage", "issue_tracker", "calendar"]]
        assert api_client.post(path + "/execute", headers=a).status_code == 409
    assert token_a.encode() not in (tmp_path / "agent.sqlite3").read_bytes()
