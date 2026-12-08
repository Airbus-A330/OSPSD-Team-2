"""Hosted setup and proposal information seen by a signed-in browser."""

import asyncio

import httpx
from fastapi.testclient import TestClient

from interface.account_client import HTTPAccountClient
from interface.agent_client import HTTPAgentClient
from interface.tests.test_clients import agent_run_payload
from interface.tests.test_web import post
from interface.web import create_app


def test_account_shows_the_missing_or_saved_trello_destination() -> None:
    def account(target: str) -> HTTPAccountClient:
        return HTTPAccountClient(
            "https://api.example",
            token="test",
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    200,
                    json={
                        "connection_set_id": "rev",
                        "providers": {
                            "issue_tracker": {
                                "account_id": target,
                                "status": "connected" if target else "needs_attention",
                                "needs_reconnect": False,
                                "needs_destination": not target,
                            }
                        },
                    },
                )
            ),
        )

    for target in ("", "list-abc"):
        client = account(target)
        view = asyncio.run(client.status())
        trello = next(c for c in view.connections if c.provider == "issue_tracker")
        if not target:
            assert "Choose a list" in trello.message
        else:
            assert trello.target == target and trello.target_revision == "rev"


def test_proposal_shows_readable_offset_and_grouped_approval() -> None:
    payload = agent_run_payload()
    proposal = payload["proposal"]
    assert isinstance(proposal, dict)
    proposal["exact_changes"]["event"] = {
        "title": "Atlas kickoff",
        "start": "2026-12-10T15:00:00-05:00",
        "end": "2026-12-10T15:30:00-05:00",
    }
    agent = HTTPAgentClient(
        "https://agent.example",
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)),
    )
    page = post(
        TestClient(create_app(agent_factory=lambda: agent)),
        "agent_submit",
        message="Plan Atlas",
    ).text
    assert "December 10, 2026" in page and "3:00 PM" in page and "UTC-05:00" in page
    assert 'datetime="2026-12-10T15:00:00-05:00"' in page
    assert "approved together" in page
