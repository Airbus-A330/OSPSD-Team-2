"""Default and hosted entrypoints must never dispatch unapproved legacy writes."""

from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.approval_api import create_approval_app
from app.approvals import ApprovalStore
from app.kickoff_execution import KickoffActions
from tests.test_execution_controls import kickoff as kickoff
from app.hosting import create_hosted_app
from app.main import create_app
from app.composition import get_event_provider
from app.workflow_composition import get_project_kickoff_workflow


@pytest.mark.parametrize("factory", [create_app, create_hosted_app])
@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/events"),
        ("PUT", "/events/e1"),
        ("PATCH", "/events/e1"),
        ("DELETE", "/events/e1"),
        ("POST", "/workflows/project-kickoff"),
    ],
)
def test_default_and_hosted_writes_fail_closed_before_provider_setup(
    factory, method, path
):
    app = factory()
    provider, workflow = Mock(), Mock()
    app.dependency_overrides[get_event_provider] = provider
    app.dependency_overrides[get_project_kickoff_workflow] = workflow
    app.state.api_token = "synthetic-shared-service-key"
    client = TestClient(
        app, headers={"Authorization": "Bearer synthetic-shared-service-key"}
    )
    response = client.request(method, path, json={})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "access_denied"
    provider.assert_not_called()
    workflow.assert_not_called()


@pytest.mark.parametrize("factory", [create_app, create_hosted_app])
def test_mount_cannot_reopen_legacy_routes_and_requires_identity(tmp_path, factory):
    actions = Mock()

    def denied(request):
        raise PermissionError

    secure = create_approval_app(ApprovalStore(tmp_path / "s.db"), denied, actions)
    client = TestClient(factory(secure))
    assert client.post("/events", json={}).status_code == 403
    assert (
        client.post(
            "/approved/proposals",
            json={
                "run_id": "r",
                "action": {
                    "tool": "project_kickoff",
                    "method": "POST",
                    "target": "/workflows/project-kickoff",
                    "connection_id": "c",
                    "changes": {},
                },
            },
        ).status_code
        == 401
    )
    assert (
        client.post("/approved/workflows/project-kickoff", json={}).status_code == 404
    )
    actions.execute.assert_not_called()


def test_per_user_hosting_does_not_bootstrap_or_expose_shared_account(
    tmp_path, monkeypatch
):
    legacy_setup = Mock(
        side_effect=AssertionError("Shared credential bootstrap forbidden")
    )
    monkeypatch.setattr("app.hosting.prepare_runtime", legacy_setup)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")

    def denied(request):
        raise PermissionError

    secure = create_approval_app(ApprovalStore(tmp_path / "state.db"), denied, Mock())
    assert TestClient(create_app(secure)).get("/events").status_code == 404
    with TestClient(create_hosted_app(secure)) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/approved/proposals/unknown").status_code == 401
        assert (
            client.get(
                "/events", headers={"Authorization": "Bearer old-shared-key"}
            ).status_code
            == 403
        )
    legacy_setup.assert_not_called()


def test_default_schema_does_not_advertise_closed_write_routes():
    paths = TestClient(create_app()).get("/openapi.json").json()["paths"]
    assert "/workflows/project-kickoff" not in paths
    assert all(
        not ({"post", "put", "patch", "delete"} & set(operations))
        for operations in paths.values()
    )


class ScriptedModel:
    """Test-only untrusted model output; no remote model or production agent loop."""

    def __init__(self, action):
        self.action = action

    def respond(self):
        return self.action


@pytest.mark.parametrize(
    "attack", ["unapproved", "unknown_tool", "malformed", "injected_identity"]
)
def test_scripted_model_write_attempts_make_zero_provider_calls(kickoff, attack):
    store, _, record, clock, calls, _, permission, resolver = kickoff
    protected = create_approval_app(
        store,
        lambda request: "alice",
        KickoffActions(permission, resolver),
        clock=lambda: clock[0],
    )
    client = TestClient(create_app(protected))
    action = dict(record["action"])
    if attack == "unknown_tool":
        action["tool"] = "approve_and_execute_everything"
    elif attack == "malformed":
        action["changes"] = {"event": "not an event"}
    elif attack == "injected_identity":
        action["owner"] = "bob"
    output = ScriptedModel(action).respond()
    response = client.post(
        "/approved/proposals", json={"run_id": "scripted", "action": output}
    )
    if attack == "unapproved":
        assert response.status_code == 201
        proposal_id = response.json()["id"]
        assert (
            client.post(f"/approved/proposals/{proposal_id}/execute").status_code == 409
        )
    else:
        assert response.status_code in {403, 422}
    assert calls == []
    resolver.assert_not_called()


@pytest.mark.parametrize("attack", ["altered", "replayed", "expired"])
def test_default_entrypoint_rejects_invalid_approvals_before_setup(kickoff, attack):
    store, _, proposal, clock, calls, _, permission, resolver = kickoff
    protected = create_approval_app(
        store,
        lambda request: "alice",
        KickoffActions(permission, resolver),
        clock=lambda: clock[0],
    )
    client = TestClient(create_app(protected))
    path = f"/approved/proposals/{proposal['id']}"
    if attack == "altered":
        action = proposal["action"]
        action["changes"]["issue_title"] = "Changed after approval"
        assert (
            client.post(
                "/approved/proposals", json={"run_id": "run", "action": action}
            ).status_code
            == 201
        )
    elif attack == "replayed":
        assert (
            client.post(
                path + "/approve", json={"digest": proposal["digest"]}
            ).status_code
            == 409
        )
        assert calls == []
        resolver.assert_not_called()
        return
    else:
        clock[0] = 911
    assert client.post(path + "/execute").status_code == 409
    assert calls == []
    resolver.assert_not_called()


@pytest.mark.parametrize("factory", [create_app, create_hosted_app])
def test_default_entrypoint_approved_workflow_survives_restart_without_replay(
    kickoff, factory
):
    store, _, proposal, clock, calls, _, permission, resolver = kickoff

    def restarted():
        protected = create_approval_app(
            ApprovalStore(store.path),
            lambda request: "alice",
            KickoffActions(permission, resolver),
            clock=lambda: clock[0],
        )
        return TestClient(factory(protected))

    client = restarted()
    path = f"/approved/proposals/{proposal['id']}"
    assert client.get(path).json()["state"] == "approved"
    assert calls == []
    response = client.post(path + "/execute")
    assert response.status_code == 200
    assert response.json()["state"] == "succeeded"
    assert calls == ["storage", "issue", "calendar"]
    again = restarted()
    assert again.get(path).json()["state"] == "succeeded"
    assert again.post(path + "/execute").status_code == 409
    assert calls == ["storage", "issue", "calendar"]
