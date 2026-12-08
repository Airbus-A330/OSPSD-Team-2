"""Controlled service adapters and browser-form helpers for interface tests."""

from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Literal

from calendar_contract import CreateEvent, Event
from fastapi import FastAPI

from app.errors import PermissionDeniedError, ProviderFailureError
from app.main import create_app
from app.identity_http import identity
from app.workflow_composition import get_project_kickoff_workflow
from app.workflows import DocumentResult, IssueResult, ProjectKickoffWorkflow
from app.destination_names import Destination, DestinationQuery
from interface.clients import (
    AccountView,
    AgentView,
    ConnectionView,
    Decision,
    Proposal,
    ProposedChange,
    UsageView,
)

FORM = {
    "title": "  Project kickoff  ",
    "start": "2030-01-15T10:00:00-05:00",
    "end": "2030-01-15T10:30:00-05:00",
    "document_path": "/projects/alpha/kickoff.md",
    "document_content": "Agenda\nDiscuss next steps",
    "issue_title": "Follow up",
}


class Inputs(HTMLParser):
    def __init__(self, html: str) -> None:
        super().__init__()
        self.values: dict[str, str] = {}
        self.feed(html)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = dict(attrs)
        if tag == "input" and data.get("name"):
            self.values[str(data["name"])] = data.get("value") or ""


@dataclass
class ControlledVerticals:
    """Only the true provider boundaries are replaced in API integration tests."""

    calls: list[str]
    failure: str = ""
    uncertain: bool = False

    def check(self, step: str) -> None:
        self.calls.append(step)
        if self.failure == step:
            if self.uncertain:
                raise ProviderFailureError("Synthetic unconfirmed write")
            raise PermissionDeniedError("Synthetic access rejection")

    def create(self, request: CreateEvent) -> Event:
        self.check("calendar")
        return Event(id="controlled-event", **request.model_dump())

    def create_issue(self, title: str) -> IssueResult:
        self.check("issue_tracker")
        return IssueResult(id="controlled-issue", title=title)


@dataclass
class ControlledDocuments:
    verticals: ControlledVerticals

    def create(self, path: str, content: bytes) -> DocumentResult:
        self.verticals.check("storage")
        return DocumentResult(id="controlled-document", path=path)


def controlled_api(
    failure: str = "", uncertain: bool = False
) -> tuple[FastAPI, list[str]]:
    calls: list[str] = []
    verticals = ControlledVerticals(calls, failure, uncertain)
    workflow = ProjectKickoffWorkflow(
        verticals, ControlledDocuments(verticals), verticals
    )
    app = create_app()
    app.dependency_overrides[identity] = lambda: "controlled-test-owner"
    app.dependency_overrides[get_project_kickoff_workflow] = lambda: workflow
    return app, calls


class FakeAgent:
    """Provisional service adapter, never selected by production configuration."""

    def __init__(self) -> None:
        self.decisions: list[tuple[str, str, str, Decision, str]] = []
        self.view = AgentView(
            "run-1",
            "awaiting approval",
            "Review this change.",
            Proposal(
                "proposal-1",
                "a" * 64,
                "PUT",
                "/events/event-123",
                ("Replace one Calendar event.",),
                (
                    ProposedChange(
                        "update",
                        "Calendar",
                        "Team calendar / event-123",
                        {"title": "Old title"},
                        {"title": "New title <script>bad()</script>"},
                    ),
                ),
            ),
            available_decisions=("approve", "reject", "change"),
        )

    async def submit(self, message: str) -> AgentView:
        return self.view

    async def refresh(self, run_id: str) -> AgentView:
        return self.view

    async def decide(
        self,
        run_id: str,
        proposal_id: str,
        digest: str,
        decision: Decision,
        clarification: str,
    ) -> AgentView:
        self.decisions.append((run_id, proposal_id, digest, decision, clarification))
        self.view = AgentView(
            run_id,
            "preparing" if decision == "change" else "succeeded",
            f"Decision recorded: {decision}",
        )
        return self.view


class FakeAccount:
    def __init__(self, token: str = "") -> None:
        self.actions: list[tuple[str, str]] = []
        self.token = token
        self.view = AccountView(bool(token), "Test account")
        self.usage_view: UsageView | None = None

    async def status(self) -> AccountView:
        return self.view

    async def usage(self) -> UsageView | None:
        return self.usage_view if self.token else None

    def session_token(self) -> str:
        return self.token

    async def sign_in(self, credential: str) -> AccountView:
        self.actions.append(("sign_in", credential))
        self.token = "test-session"
        return self._connected("attention")

    async def authorize(self, provider: str) -> str:
        self.actions.append(("reconnect", provider))
        return "https://accounts.example/authorize"

    async def disconnect(self, provider: str) -> AccountView:
        self.actions.append(("disconnect", provider))
        return self._connected("disconnected")

    async def authorize_bucket(self, bucket: str) -> str:
        self.actions.append(("team6_authorize", bucket))
        return "https://accounts.example/authorize"

    async def disconnect_bucket(self) -> AccountView:
        self.actions.append(("team6_disconnect", ""))
        return self.view

    async def select_storage(self, implementation: str) -> AccountView:
        self.actions.append(("select_storage", implementation))
        return self.view

    async def destinations(
        self, kind: DestinationQuery, board: str | None, revision: str | None
    ) -> list[Destination]:
        self.actions.append((kind, board or revision or ""))
        return [Destination(id="demo", name="Demo destination")]

    async def update_target(self, provider: str, target: str) -> AccountView:
        self.actions.append(("target", f"{provider}:{target}"))
        return self._connected("connected")

    async def logout(self) -> AccountView:
        self.actions.append(("logout", ""))
        self.token = ""
        self.view = AccountView(False, "Signed out")
        return self.view

    def _connected(
        self, state: Literal["connected", "disconnected", "attention", "unavailable"]
    ) -> AccountView:
        self.view = AccountView(
            True,
            "Test user",
            (
                ConnectionView(
                    "Calendar",
                    state,
                    "Reconnect required",
                ),
            ),
        )
        return self.view
