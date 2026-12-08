"""Test the signed-in workspace path for destination discovery and asynchronous chat."""

from dataclasses import replace

import httpx
from fastapi.testclient import TestClient

from interface.clients import AccountView, AgentView, ConnectionView
from interface.tests.support import FakeAccount, FakeAgent, Inputs
from interface.web import create_app


def test_picker_uses_the_browser_account_and_keeps_a_manual_fallback():
    account = FakeAccount("token")
    account.view = AccountView(
        True, "Owner", (ConnectionView("issue_tracker", "attention"),)
    )
    app = create_app(session_factory=lambda token: (None, None, account))
    with TestClient(app) as client:
        response = client.get("/")
        assert "Choose a Trello list" in response.text
        assert "Enter a list ID manually" in response.text
        assert client.get("/workspace/destinations/lists?board=team-board").json() == [
            {"id": "demo", "name": "Demo destination"}
        ]
        assert account.actions == [("lists", "team-board")]
    with TestClient(create_app()) as signed_out:
        signed_out.get("/")
        assert signed_out.get("/workspace/destinations/boards").status_code == 401


def test_async_composer_returns_a_rendered_reply_and_safe_failure():
    class Agent(FakeAgent):
        async def submit(self, message: str) -> AgentView:
            if message == "lost":
                raise httpx.ReadTimeout("private instance details")
            assert message == "hello"
            return self.view

    with TestClient(create_app(agent_factory=Agent)) as client:
        csrf = Inputs(client.get("/").text).values["csrf"]
        form = {"csrf": csrf, "action": "agent_submit", "message": "hello"}
        headers = {"X-Workspace-Chat": "1"}
        reply = client.post("/action", data=form, headers=headers)
        assert reply.status_code == 200
        assert "Review this change." in reply.text
        assert "data-chat-form" in reply.text
        failure = client.post(
            "/action", data={**form, "message": "lost"}, headers=headers
        )
        assert failure.status_code == 502
        assert "could not confirm" in failure.text
        assert "private instance details" not in failure.text


def test_authoritative_proposal_keeps_its_existing_label_while_loading_names():
    agent = FakeAgent()
    assert agent.view.proposal is not None
    agent.view = replace(
        agent.view,
        proposal=replace(agent.view.proposal, connection_set_id="revision-1"),
    )
    with TestClient(create_app(agent_factory=lambda: agent)) as client:
        csrf = Inputs(client.get("/").text).values["csrf"]
        response = client.post(
            "/action", data={"action": "agent_submit", "message": "test", "csrf": csrf}
        )
        assert 'data-destination="calendar" data-revision="revision-1"' in response.text
        assert (
            '<p class="proposal-target">Team calendar / event-123</p>' in response.text
        )
        assert "View full details" in response.text
