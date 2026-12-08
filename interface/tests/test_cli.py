"""Terminal interface over the real agent and approval HTTP services.

Only the provider workflow is controlled. Identity, connections, the agent
service, proposal registration, approval and execution are the actual
applications, reached through the same HTTP clients the web interface uses.
"""

import ast
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from agent_service.approvals import HttpProposalRegistrar
from agent_service.contracts import ModelDecision, ToolCall
from agent_service.main import create_agent_app
from agent_service.model import ScriptedModel
from agent_service.store import SQLiteRunStore
from app.approvals import ApprovalStore
from app.identity import IdentityStore
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.user_workflow import UserWorkflowResolver
from app.workflows import ProjectKickoffWorkflow
from interface import cli
from tests.agent.conftest import ControlledApi, build_service
from tests.test_project_kickoff_workflow import configured_workflow

API_URL = "http://localhost:8000"
AGENT_URL = "http://localhost:8001"
PROVIDERS = ("calendar", "storage", "issue_tracker")


def proposal_decision(content: str = "Agenda\nReview launch feedback") -> ModelDecision:
    return ModelDecision(
        action="tool_call",
        message="Review the kickoff proposal.",
        tool_call=ToolCall(
            call_id="propose",
            name="propose_project_kickoff",
            arguments={
                "event": {
                    "title": "Milestone 3 launch review",
                    "start": "2030-01-07T15:00:00Z",
                    "end": "2030-01-07T16:00:00Z",
                },
                "document_path": "/team2/milestone-3-kickoff.md",
                "document_content": content,
                "issue_title": "Review launch feedback",
            },
        ),
    )


@dataclass
class Stack:
    """Running API and agent apps plus the CLI's view of them."""

    tokens: dict[str, str]
    owners: dict[str, str]
    connections: ProviderConnectionStore
    provider_calls: list[str]
    forward: Callable[[httpx.Request], httpx.Response]
    requests: list[str] = field(default_factory=list)
    fail: Callable[[httpx.Request], None] | None = None

    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(f"{request.method} {request.url.path}")
            response = self.forward(request)
            if self.fail is not None:
                self.fail(request)
            return response

        return httpx.MockTransport(handler)

    def run(
        self, capsys: pytest.CaptureFixture[str], *argv: str, user: str = "a"
    ) -> tuple[int, str, str]:
        environ = {
            "INTERFACE_API_URL": API_URL,
            "INTERFACE_AGENT_URL": AGENT_URL,
            "TEAM2_SESSION_TOKEN": self.tokens.get(user, user),
        }
        code = cli.main(list(argv), environ=environ, transport=self.transport())
        out, err = capsys.readouterr()
        for token in self.tokens.values():
            assert token not in out and token not in err
        return code, out, err


@pytest.fixture
def decisions() -> list[ModelDecision]:
    return [proposal_decision(), proposal_decision()]


@pytest.fixture
def stack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, decisions: list[ModelDecision]
) -> Iterator[Stack]:
    identities = IdentityStore(tmp_path / "identity.db")
    expires = int(time.time()) + 600
    tokens = {
        user: identities.create_session(user, expires_at=expires).token
        for user in ("a", "b")
    }
    owners = {
        user: identities.authenticate(token) or "" for user, token in tokens.items()
    }
    connections = ProviderConnectionStore(tmp_path / "connections.db", b"k" * 32)
    for owner in owners.values():
        for provider in PROVIDERS:
            connections.connect(
                owner, provider, ProviderConnection("target", "", None, b"fixture")
            )
    workflow, provider_calls, *_ = configured_workflow()

    @contextmanager
    def build(
        _selected: Mapping[str, ProviderConnection],
    ) -> Iterator[ProjectKickoffWorkflow]:
        yield workflow

    monkeypatch.setattr(
        "app.main.configured_resolver",
        lambda *args, **kwargs: UserWorkflowResolver(connections, build),
    )
    runs = SQLiteRunStore(tmp_path / "agent.sqlite3")
    api_app = create_app(
        connections=connections,
        dropbox_app_key="fixture",
        dropbox_app_secret="fixture",
        approval_store=ApprovalStore(tmp_path / "approvals.db"),
        owns_run=lambda owner, run: runs.owns_run(run, owner),
        usage_runs=runs,
    )
    api_app.state.identity_store = identities
    service = build_service(tmp_path, ScriptedModel(decisions), ControlledApi())
    with TestClient(api_app) as api:

        def to(target: TestClient, request: httpx.Request) -> httpx.Response:
            response = target.request(
                request.method,
                request.url.raw_path.decode("ascii"),
                headers=dict(request.headers),
                content=request.content,
            )
            return httpx.Response(response.status_code, content=response.content)

        @contextmanager
        def registrar(
            bearer: str, connection_set: str
        ) -> Iterator[HttpProposalRegistrar]:
            with httpx.Client(
                base_url="http://testserver/approved/",
                headers={"Authorization": f"Bearer {bearer}"},
                transport=httpx.MockTransport(lambda request: to(api, request)),
            ) as client:
                yield HttpProposalRegistrar(client, connection_set)

        with TestClient(create_agent_app(service, identities, registrar)) as agent:
            yield Stack(
                tokens,
                owners,
                connections,
                provider_calls,
                lambda request: to(agent if request.url.port == 8001 else api, request),
            )


def ask(stack: Stack, capsys: pytest.CaptureFixture[str]) -> tuple[str, str, str]:
    code, out, _ = stack.run(capsys, "ask", "Prepare our Milestone 3 kickoff")
    assert code == 0
    fields = dict(
        line.split(": ", 1)
        for line in out.splitlines()
        if line.startswith(("Run:", "Digest:"))
    )
    return fields["Run"], fields["Digest"], out


def test_status_without_session_contacts_no_service(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    code = cli.main(["status"], environ={}, transport=httpx.MockTransport(refuse))
    out = capsys.readouterr().out
    assert code == 0
    assert "Signed in: no" in out and "TEAM2_SESSION_TOKEN" in out


def test_status_reports_each_provider_without_credentials(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    owner = stack.owners["a"]
    stored = ProviderConnection("target", "", None, b"secret-credential")
    stack.connections.connect(owner, "issue_tracker", stored)
    stack.connections.mark_attention(owner, "issue_tracker", expected=stored)
    assert stack.connections.disconnect(owner, "storage")

    code, out, _ = stack.run(capsys, "status")

    assert code == 0
    assert "Signed in: yes" in out
    assert "Calendar: connected" in out
    assert "Dropbox: disconnected" in out
    assert "Trello: needs attention" in out
    assert "secret-credential" not in out and "target" not in out


def test_invalid_session_status_reports_signed_out(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = stack.run(capsys, "status", user="revoked-or-forged")
    assert code == 0
    assert "Signed in: no" in out and "Session expired" in out


@pytest.mark.parametrize("command", [["ask", "hello"], ["run", "run-1"]])
def test_invalid_session_is_rejected_by_the_services(
    stack: Stack, capsys: pytest.CaptureFixture[str], command: list[str]
) -> None:
    code, _, err = stack.run(capsys, *command, user="revoked-or-forged")
    assert code == 1
    assert err.strip() == cli.AUTH_REQUIRED
    assert stack.provider_calls == []


def test_missing_session_never_contacts_agent(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    code = cli.main(["run", "run-1"], environ={}, transport=httpx.MockTransport(refuse))
    assert code == 1
    assert capsys.readouterr().err.strip() == cli.AUTH_REQUIRED


def test_ask_shows_exact_proposal_and_approval_executes_exactly_once(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, digest, out = ask(stack, capsys)

    assert "Status: awaiting approval" in out
    assert "Approval: pending your decision" in out
    assert "/team2/milestone-3-kickoff.md" in out
    assert "| Review launch feedback" in out
    assert "Milestone 3 launch review" in out
    assert f"approve {run_id} --digest {digest}" in out
    assert stack.provider_calls == []

    code, out, _ = stack.run(capsys, "run", run_id)
    assert code == 0 and f"Digest: {digest}" in out

    code, out, _ = stack.run(capsys, "approve", run_id, "--digest", digest)
    assert code == 0
    assert "Status: succeeded" in out
    assert "Approval: approved; execution succeeded" in out
    assert "Save document: succeeded" in out
    assert stack.provider_calls == ["storage", "issue_tracker", "calendar"]

    code, _, err = stack.run(capsys, "approve", run_id, "--digest", digest)
    assert code == 1 and "No proposal is awaiting a decision" in err
    code, out, _ = stack.run(capsys, "run", run_id)
    assert code == 0 and "Status: succeeded" in out
    assert stack.provider_calls == ["storage", "issue_tracker", "calendar"]


def test_approval_requires_the_reviewed_digest(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, digest, _ = ask(stack, capsys)
    altered = ("0" if digest[0] != "0" else "1") + digest[1:]

    code, _, err = stack.run(capsys, "approve", run_id, "--digest", altered)

    assert code == 1
    assert "The proposal changed" in err
    assert not any(request.endswith("/approve") for request in stack.requests)
    assert stack.provider_calls == []


def test_connection_change_after_review_blocks_approval(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, digest, _ = ask(stack, capsys)
    assert stack.connections.change_target(stack.owners["a"], "storage", "other")

    code, _, err = stack.run(capsys, "approve", run_id, "--digest", digest)

    assert code == 1
    assert "reconnected" in err
    assert stack.provider_calls == []


def test_reject_cancels_and_later_approval_is_refused(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, digest, _ = ask(stack, capsys)

    code, out, _ = stack.run(capsys, "reject", run_id)
    assert code == 0 and "Status: cancelled" in out

    code, out, _ = stack.run(capsys, "run", run_id)
    assert "Status: cancelled" in out
    code, _, err = stack.run(capsys, "approve", run_id, "--digest", digest)
    assert code == 1 and "No proposal is awaiting a decision" in err
    assert stack.provider_calls == []


def test_other_users_run_is_not_readable_or_decidable(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, digest, _ = ask(stack, capsys)

    for command in (
        ["run", run_id],
        ["approve", run_id, "--digest", digest],
        ["reject", run_id],
        ["ask", "continue", "--continue", run_id],
    ):
        code, out, err = stack.run(capsys, *command, user="b")
        assert code == 1
        assert "may belong to another user" in err
        assert digest not in out + err
    assert stack.provider_calls == []
    code, out, _ = stack.run(capsys, "run", run_id)
    assert "Approval: pending your decision" in out


def test_continue_reuses_the_owned_conversation(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, _, _ = ask(stack, capsys)
    sent: list[bytes] = []
    original = stack.forward

    def record(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/agent/requests":
            sent.append(request.content)
        return original(request)

    stack.forward = record
    code, _, _ = stack.run(capsys, "ask", "Use Friday instead", "--continue", run_id)
    assert code == 0
    assert b'"conversation_id":"conversation-' in sent[0]
    assert b"user_id" not in sent[0] and b"owner" not in sent[0]


def test_usage_counts_real_cli_activity_without_identifying_it(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = stack.run(capsys, "usage")
    assert code == 0 and out.strip() == "No product usage has been recorded yet."

    run_id, digest, _ = ask(stack, capsys)
    stack.run(capsys, "approve", run_id, "--digest", digest)
    stack.run(capsys, "ask", "Another kickoff", user="b")
    code, out, _ = stack.run(capsys, "usage", user="b")

    assert code == 0
    assert "Requests: 2" in out
    assert "Approved changes: 1 / 2 (50%)" in out
    assert "Active users (last 5 minutes): 2" in out
    for private in (run_id, digest, *stack.owners.values(), "Milestone 3"):
        assert private not in out


def test_usage_requires_a_valid_session(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = stack.run(capsys, "usage", user="revoked-or-forged")
    assert code == 1 and err.strip() == cli.AUTH_REQUIRED


@pytest.mark.parametrize(
    "argv",
    [
        ["run", "../agent/runs"],
        ["run", "run id"],
        ["reject", "x" * 129],
        ["approve", "run-1", "--digest", "abc"],
        ["approve", "run-1"],
    ],
)
def test_malformed_arguments_are_rejected_before_any_request(
    capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    with pytest.raises(SystemExit) as exit_info:
        cli.main(
            argv,
            environ={"TEAM2_SESSION_TOKEN": "t"},
            transport=httpx.MockTransport(refuse),
        )
    assert exit_info.value.code == 2
    assert "Traceback" not in capsys.readouterr().err


def test_lost_execution_response_is_reported_uncertain(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    run_id, digest, _ = ask(stack, capsys)

    def lose_execute_response(request: httpx.Request) -> None:
        if request.url.path.endswith("/execute"):
            raise httpx.ReadTimeout("private transport detail", request=request)

    stack.fail = lose_execute_response
    code, out, err = stack.run(capsys, "approve", run_id, "--digest", digest)
    assert code == 1
    assert "uncertain" in err and "do not retry" in err
    assert "private transport detail" not in out + err

    stack.fail = None
    code, out, _ = stack.run(capsys, "run", run_id)
    assert "Status: succeeded" in out
    assert stack.provider_calls == ["storage", "issue_tracker", "calendar"]


def test_service_errors_are_sanitized(capsys: pytest.CaptureFixture[str]) -> None:
    def leak(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500, text="Traceback: provider body refresh_token=raw-provider-secret"
        )

    code = cli.main(
        ["run", "run-1"],
        environ={"TEAM2_SESSION_TOKEN": "cli-session-secret"},
        transport=httpx.MockTransport(leak),
    )
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 1
    assert "raw-provider-secret" not in output
    assert "cli-session-secret" not in output
    assert "Traceback" not in output


def test_invalid_service_url_is_rejected_without_echoing_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main(
        ["status"],
        environ={"INTERFACE_API_URL": "https://user:url-secret@example.com"},
    )
    err = capsys.readouterr().err
    assert code == 2
    assert "INTERFACE_API_URL" in err and "url-secret" not in err


@pytest.mark.parametrize(
    "decisions",
    [[proposal_decision("Agenda\n\x1b[2J\x1b[Hlooks safe\u202e")]],
)
def test_terminal_control_characters_in_proposals_are_neutralized(
    stack: Stack, capsys: pytest.CaptureFixture[str]
) -> None:
    _, _, out = ask(stack, capsys)
    assert "\x1b" not in out and "\u202e" not in out
    assert "\\u001b[2J" in out and "\\u202e" in out


def test_cli_imports_only_presentation_and_existing_http_clients() -> None:
    tree = ast.parse((Path(cli.__file__)).read_text(encoding="utf-8"))
    imported = {
        alias.name if isinstance(node, ast.Import) else node.module or ""
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }
    assert imported <= {
        "argparse",
        "asyncio",
        "collections.abc",
        "io",
        "os",
        "re",
        "sys",
        "unicodedata",
        "httpx",
        "pydantic",
        "interface.account_client",
        "interface.agent_client",
        "interface.clients",
    }
