"""A browser's conversation retains previous turns without replaying decisions."""

from fastapi.testclient import TestClient

from interface.clients import AgentView
from interface.tests.support import FakeAccount, FakeAgent
from interface.tests.test_web import post
from interface.web import create_app


def test_turns_survive_refresh_but_stay_in_their_own_session() -> None:
    agent = FakeAgent()
    app = create_app(agent_factory=lambda: agent, account_factory=FakeAccount)
    client = TestClient(app)
    post(client, "sign_in", credential="test")
    agent.view = AgentView("r1", "needs clarification", "What date?")
    post(client, "agent_submit", message="Plan <Atlas>")
    agent.view = AgentView("r2", "succeeded", "Thursday works.")
    post(client, "agent_submit", message="Thursday")
    page = post(client, "agent_refresh").text
    positions = [
        page.index(s)
        for s in ("Plan &lt;Atlas&gt;", "What date?", "Thursday", "Thursday works.")
    ]
    assert positions == sorted(positions)
    assert page.count("Thursday works.") == 1
    assert "Plan <Atlas>" not in page
    assert "Plan &lt;Atlas&gt;" not in TestClient(app).get("/").text
    post(client, "logout")
    assert (
        "Plan &lt;Atlas&gt;" not in post(client, "sign_in", credential="another").text
    )
