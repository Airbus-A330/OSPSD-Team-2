"""Regression for #147: review saved effects through owned, read-only HTTP paths."""

from contextlib import contextmanager
import time

from fastapi.testclient import TestClient
import pytest

from agent_service.approvals import ApprovalApiError, HttpProposalRegistrar
from agent_service.main import create_agent_app
from agent_service.model import ScriptedModel
from agent_service.store import SQLiteRunStore
from app.approval_api import create_approval_app
from app.approvals import ApprovalStore
from app.errors import ProviderUnavailableError, PermissionDeniedError
from app.identity import IdentityStore
from app.kickoff_execution import KickoffActions
from tests.agent.conftest import ControlledApi, build_service
from tests.agent.test_service import decision
from tests.agent.test_tools import KICKOFF_ARGUMENTS
from tests.test_project_kickoff_workflow import configured_workflow


@pytest.fixture
def review_boundary(tmp_path):
    identities = IdentityStore(tmp_path / "identity.sqlite")
    tokens = {
        user: identities.create_session(user, expires_at=int(time.time()) + 600).token
        for user in ("alice", "bob")
    }
    runs = SQLiteRunStore(tmp_path / "agent.sqlite3")
    workflow, effects, _, _, issues = configured_workflow()

    @contextmanager
    def workflow_for(owner, connection):
        yield workflow

    actions = KickoffActions(lambda owner, connection: None, workflow_for)
    api = create_approval_app(
        ApprovalStore(tmp_path / "approval.sqlite"),
        lambda request: identities.authenticate(request.headers["authorization"][7:]),
        actions,
        owns_run=lambda owner, run: runs.owns_run(run, owner),
    )
    requests = []

    @api.middleware("http")
    async def capture(request, call_next):
        requests.append((request.method, request.url.path, request.url.query))
        return await call_next(request)

    @contextmanager
    def registrar(token, connection):
        with TestClient(api, headers={"Authorization": f"Bearer {token}"}) as client:
            yield HttpProposalRegistrar(client, connection or None)

    def run_agent(
        goal, tool, arguments, *, user="alice", conversation=None, connection_set="set"
    ):
        # A second write decision must not run after the read tool returns.
        model = ScriptedModel(
            [
                decision(
                    "tool_call",
                    "Use the requested tool",
                    tool_name=tool,
                    arguments=arguments,
                ),
                decision(
                    "tool_call",
                    "Must never execute",
                    tool_name="propose_project_kickoff",
                    arguments=KICKOFF_ARGUMENTS,
                ),
            ]
        )
        api_reads = ControlledApi()
        agent = create_agent_app(
            build_service(tmp_path, model, api_reads), identities, registrar
        )
        body = {"goal": goal}
        if conversation is not None:
            body["conversation_id"] = conversation
        with TestClient(agent) as client:
            response = client.post(
                "/agent/requests",
                headers={
                    "Authorization": f"Bearer {tokens[user]}",
                    **(
                        {"X-Connection-Set": connection_set}
                        if connection_set is not None
                        else {}
                    ),
                },
                json=body,
            )
        assert response.status_code == 200
        assert len(model.contexts) == 1
        assert api_reads.event_ids == []
        assert all(token not in response.text for token in tokens.values())
        return response.json(), model

    def propose(*, connection_set="set", title="Demo Day practice kickoff"):
        return run_agent(
            "Prepare my Demo Day practice kickoff",
            "propose_project_kickoff",
            {
                **KICKOFF_ARGUMENTS,
                "event": {
                    **KICKOFF_ARGUMENTS["event"],
                    "title": title,
                },
            },
            connection_set=connection_set,
        )[0]

    def review(*, project="Demo Day practice", run_id=None, **kwargs):
        return run_agent(
            "What was completed for my Demo Day practice kickoff, and does anything need attention?",
            "read_project_kickoff",
            {"project_name": project, "run_id": run_id},
            **kwargs,
        )

    return api, tokens, effects, issues, requests, propose, review


def test_revised_approved_kickoff_is_reviewed_after_restart_without_writes(
    review_boundary,
):
    api, tokens, effects, _, requests, propose, review = review_boundary
    original = propose()
    proposal = original["proposal"]
    with TestClient(
        api, headers={"Authorization": f"Bearer {tokens['alice']}"}
    ) as client:
        revision = client.post(
            f"/proposals/{proposal['proposal_id']}/revisions",
            json={
                "digest": proposal["digest"],
                "document_path": "/updated-agenda.md",
                "issue_title": "Updated follow-up",
            },
        )
        assert revision.status_code == 201
        current = revision.json()
        assert (
            client.post(
                f"/proposals/{current['id']}/approve",
                json={"digest": current["digest"]},
            ).status_code
            == 200
        )
        assert client.post(f"/proposals/{current['id']}/execute").status_code == 200
    assert effects == ["storage", "issue_tracker", "calendar"]
    requests.clear()
    result, model = review(project="", conversation=original["conversation_id"])
    assert result["status"] == "completed"
    assert result["proposal"] is None
    assert (
        model.contexts[0].conversation[0].content
        == "Prepare my Demo Day practice kickoff"
    )
    for text in (
        "file-456",
        "/updated-agenda.md",
        "issue-789",
        "Updated follow-up",
        "event-123",
        "No failed or incomplete step is recorded",
        "not a fresh check",
    ):
        assert text in result["message"]
    assert requests == [
        ("GET", f"/proposals/{proposal['proposal_id']}", "current=true")
    ]
    assert effects == ["storage", "issue_tracker", "calendar"]
    # A fresh conversation can also find the named kickoff after app restart.
    assert review()[0]["message"] == result["message"]


@pytest.mark.parametrize("approve", [False, True])
def test_proposal_and_approval_are_not_reported_as_created_records(
    review_boundary, approve
):
    api, tokens, effects, _, requests, propose, review = review_boundary
    original = propose()
    proposal = original["proposal"]
    if approve:
        with TestClient(
            api, headers={"Authorization": f"Bearer {tokens['alice']}"}
        ) as client:
            assert (
                client.post(
                    f"/proposals/{proposal['proposal_id']}/approve",
                    json={"digest": proposal["digest"]},
                ).status_code
                == 200
            )
    requests.clear()
    result, _ = review()
    assert result["status"] == "completed"
    assert result["message"].count("not_attempted") == 3
    assert "Approval alone does not mean execution" in result["message"]
    assert "file-456" not in result["message"]
    assert effects == []
    assert [method for method, _, _ in requests] == ["GET"]


@pytest.mark.parametrize(
    "error,expected",
    [(ProviderUnavailableError, "uncertain"), (PermissionDeniedError, "failed")],
)
def test_partial_outcomes_preserve_uncertainty_and_never_replay(
    review_boundary, monkeypatch, error, expected
):
    api, tokens, effects, issues, requests, propose, review = review_boundary
    original = propose()
    proposal = original["proposal"]

    def fail(title):
        raise error("private-provider-detail")

    monkeypatch.setattr(issues, "create_issue", fail)
    with TestClient(
        api, headers={"Authorization": f"Bearer {tokens['alice']}"}
    ) as client:
        assert (
            client.post(
                f"/proposals/{proposal['proposal_id']}/approve",
                json={"digest": proposal["digest"]},
            ).status_code
            == 200
        )
        execution = client.post(f"/proposals/{proposal['proposal_id']}/execute")
        assert execution.status_code == 200
        assert execution.json()["state"] == expected
    requests.clear()
    result, _ = review()
    assert "Document: succeeded" in result["message"]
    assert f"Trello card: {expected}" in result["message"]
    assert "Calendar event: not_attempted" in result["message"]
    assert "private-provider-detail" not in result["message"]
    if expected == "uncertain":
        assert "Check the trello card directly before any retry" in result["message"]
    assert effects == ["storage"]
    assert [method for method, _, _ in requests] == ["GET"]


@pytest.mark.parametrize("explicit", [False, True])
def test_other_user_cannot_discover_or_read_kickoff(review_boundary, explicit):
    _, _, effects, _, requests, propose, review = review_boundary
    original = propose()
    requests.clear()
    result, _ = review(user="bob", run_id=original["run_id"] if explicit else None)
    assert result["status"] == "needs_clarification"
    assert "No matching saved kickoff" in result["message"]
    assert original["run_id"] not in result["message"]
    assert requests == []
    assert effects == []


def test_ambiguous_project_requires_owned_run_selection(review_boundary):
    _, _, effects, _, requests, propose, review = review_boundary
    first, second = propose(), propose()
    requests.clear()
    result, _ = review()
    assert result["status"] == "needs_clarification"
    assert first["run_id"] in result["message"]
    assert second["run_id"] in result["message"]
    assert requests == []
    chosen, _ = review(run_id=first["run_id"])
    assert chosen["status"] == "completed"
    assert first["run_id"] in chosen["message"]
    assert effects == []


@pytest.mark.parametrize(
    "saved, query",
    [
        ("Training kickoff", "AI kickoff"),
        ("C++ kickoff", "C# kickoff"),
        ("Release 2.1 kickoff", "Release 1.2 kickoff"),
    ],
)
def test_project_search_does_not_return_a_different_project(
    review_boundary, saved, query
):
    _, _, effects, _, requests, propose, review = review_boundary
    propose(title=saved)
    requests.clear()
    result, _ = review(project=query)
    assert result["status"] == "needs_clarification"
    assert "No matching saved kickoff" in result["message"]
    assert requests == []
    assert effects == []


def test_project_search_selects_the_matching_language_and_version(review_boundary):
    _, _, effects, _, _, propose, review = review_boundary
    target = propose(title="C++ SDK release 1.2 kickoff")
    propose(title="C# SDK release 1.2 kickoff")
    propose(title="C++ SDK release 2.1 kickoff")

    result, _ = review(project="c++ 1.2")

    assert result["status"] == "completed"
    assert target["run_id"] in result["message"]
    assert effects == []


def test_status_read_failure_does_not_invent_success(review_boundary, monkeypatch):
    _, _, effects, _, _, propose, review = review_boundary
    propose()

    def fail(*args, **kwargs):
        raise ApprovalApiError("secret diagnostic")

    monkeypatch.setattr(HttpProposalRegistrar, "inspect", fail)
    result, _ = review()
    assert result["status"] == "failed"
    assert "execution status could not be retrieved" in result["message"]
    assert "secret diagnostic" not in result["message"]
    assert "succeeded" not in result["message"]
    assert effects == []


def test_revised_title_is_found_in_current_conversation(review_boundary):
    api, tokens, _, _, requests, propose, review = review_boundary
    original = propose()
    proposal = original["proposal"]
    with TestClient(
        api, headers={"Authorization": f"Bearer {tokens['alice']}"}
    ) as client:
        revision = client.post(
            f"/proposals/{proposal['proposal_id']}/revisions",
            json={"digest": proposal["digest"], "title": "Renamed Beta kickoff"},
        )
        assert revision.status_code == 201
    requests.clear()
    result, _ = review(project="Renamed Beta", conversation=original["conversation_id"])
    assert result["status"] == "completed"
    assert original["run_id"] in result["message"]
    assert len(requests) == 1 and requests[0][0] == "GET"
    wrong, _ = review(project="Named Beta", conversation=original["conversation_id"])
    assert wrong["status"] == "needs_clarification"
    assert "No matching saved kickoff" in wrong["message"]


@pytest.mark.parametrize(
    "field,value", [("owner", "other-user"), ("run_id", "other-run")]
)
def test_mismatched_authoritative_record_is_not_disclosed(
    review_boundary, monkeypatch, field, value
):
    _, _, effects, _, _, propose, review = review_boundary
    propose()
    original_inspect = HttpProposalRegistrar.inspect

    def mismatched(*args, **kwargs):
        record = original_inspect(*args, **kwargs)
        return {**record, field: value, "outcome": {"secret": "other-account-data"}}

    monkeypatch.setattr(HttpProposalRegistrar, "inspect", mismatched)
    result, _ = review()
    assert result["status"] == "failed"
    assert "other-account-data" not in result["message"]
    assert effects == []


def test_cancelled_kickoff_review_never_reopens_execution(review_boundary):
    api, tokens, effects, _, requests, propose, review = review_boundary
    original = propose()
    with TestClient(
        api, headers={"Authorization": f"Bearer {tokens['alice']}"}
    ) as client:
        assert client.post(f"/runs/{original['run_id']}/cancel").status_code == 200
    requests.clear()
    result, _ = review()
    assert result["status"] == "completed"
    assert "cancelled" in result["message"]
    assert result["message"].count("not_attempted") == 3
    assert effects == []
    assert [method for method, _, _ in requests] == ["GET"]


def test_review_needs_no_current_provider_connection_but_proposals_still_do(
    review_boundary,
):
    _, _, effects, _, requests, propose, review = review_boundary
    original = propose()
    requests.clear()
    result, _ = review(connection_set=None)
    assert result["status"] == "completed"
    assert original["run_id"] in result["message"]
    assert [method for method, _, _ in requests] == ["GET"]
    requests.clear()
    rejected = propose(connection_set=None)
    assert rejected["status"] == "failed"
    assert rejected["proposal"] is None
    assert requests == []
    assert effects == []
