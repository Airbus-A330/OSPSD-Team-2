"""Read-only usage page and its API client."""

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from interface.account_client import HTTPAccountClient
from interface.clients import UsageView
from interface.tests.support import FakeAccount
from interface.web import create_app

USAGE = UsageView(
    "2026-12-02T00:00:00Z",
    "2026-12-03T12:00:00Z",
    (("2026-12-02", 3), ("2026-12-03", 5)),
    10,
    7,
    0.7,
    2,
)
SUMMARY_JSON = {
    "window": {"start": "2026-12-02T00:00:00Z", "end": "2026-12-03T12:00:00Z"},
    "sessions_over_time": [{"date": "2026-12-02", "sessions": 3}],
    "requests": 10,
    "approved_changes": 7,
    "approved_change_rate": 0.7,
    "active_users_last_5_minutes": 2,
}


def page(account: FakeAccount | None, *, open_start: bool = True) -> str:
    client = TestClient(
        create_app(account_factory=(lambda: account) if account else None)
    )
    if open_start:
        client.get("/")
    response = client.get("/usage")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.text


def test_usage_page_shows_cards_and_sessions_table() -> None:
    account = FakeAccount(token="usage-session-secret")
    account.usage_view = USAGE

    html = page(account)

    assert "Kickoff Handoff Usage" in html
    for label in (
        "REQUESTS",
        "APPROVED CHANGES",
        "APPROVED CHANGE RATE",
        "ACTIVE USERS",
        "Sessions Over Time",
    ):
        assert label in html
    assert "70%" in html and "7 / 10 requests" in html
    assert "<td>2026-12-03</td><td>5</td>" in html
    assert "usage-session-secret" not in html


def test_usage_page_has_an_explicit_empty_state() -> None:
    account = FakeAccount(token="session")
    account.usage_view = UsageView("s", "e", (("2026-12-03", 0),), 0, 0, None, 0)

    html = page(account)

    assert "No product usage has been recorded yet." in html
    assert "<table" not in html


def test_usage_page_requires_signed_in_session() -> None:
    assert "Sign in on the start page" in page(FakeAccount())
    assert "Open the start page and sign in" in page(
        FakeAccount(token="session"), open_start=False
    )
    assert "not connected in this environment" in page(None)


def test_usage_page_reports_unavailable_service_without_details() -> None:
    class BrokenAccount(FakeAccount):
        async def usage(self) -> UsageView | None:
            raise httpx.ConnectError("private upstream detail")

    html = page(BrokenAccount(token="session"))

    assert "Usage statistics are unavailable right now" in html
    assert "private upstream detail" not in html


def client_for(response: httpx.Response, token: str = "session") -> HTTPAccountClient:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET" and request.url.path == "/usage/summary"
        assert request.headers["authorization"] == f"Bearer {token}"
        return response

    return HTTPAccountClient(
        "http://localhost:8000", token=token, transport=httpx.MockTransport(handler)
    )


def test_account_client_reads_aggregate_summary() -> None:
    view = asyncio.run(client_for(httpx.Response(200, json=SUMMARY_JSON)).usage())
    assert view == UsageView(
        "2026-12-02T00:00:00Z",
        "2026-12-03T12:00:00Z",
        (("2026-12-02", 3),),
        10,
        7,
        0.7,
        2,
    )


def test_account_client_returns_none_when_signed_out_or_expired() -> None:
    assert asyncio.run(client_for(httpx.Response(401)).usage()) is None

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request without a session")

    signed_out = HTTPAccountClient(
        "http://localhost:8000", transport=httpx.MockTransport(refuse)
    )
    assert asyncio.run(signed_out.usage()) is None


@pytest.mark.parametrize(
    "payload",
    [
        {**SUMMARY_JSON, "users": ["someone@example.com"]},
        {**SUMMARY_JSON, "requests": -1},
        {"unexpected": "shape"},
    ],
)
def test_account_client_rejects_unexpected_or_identifying_fields(
    payload: dict[str, object],
) -> None:
    with pytest.raises(httpx.DecodingError):
        asyncio.run(client_for(httpx.Response(200, json=payload)).usage())
