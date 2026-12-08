"""Exercise read-only destination lookup through the authenticated connection API."""

from functools import partial
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from app import destination_names
from app.identity import IdentityStore
from app.identity_http import identity
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore


@pytest.fixture
def discovery(tmp_path, monkeypatch):
    store = ProviderConnectionStore(tmp_path / "test.db", b"x" * 32)
    store.connect(
        "alice",
        "issue_tracker",
        ProviderConnection(
            "", "", None, b'{"mode":"bearer","access_token":"alice-only"}'
        ),
    )
    store.connect(
        "alice",
        "calendar",
        ProviderConnection("primary", "", None, b'{"token":"calendar-only"}'),
    )
    requests = []

    def provider(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        responses = {
            "/1/members/me/boards": [
                {"id": "board1", "name": "Team board", "private": "omit"}
            ],
            "/1/boards/board1/lists": [{"id": "list1", "name": "Follow up"}],
            "/1/lists/list1": {"id": "list1", "name": "Follow up"},
            "/1/lists/list1/board": {"id": "board1", "name": "Team board"},
            "/calendar/v3/calendars/primary/events": {"summary": "Course calendar"},
        }
        if request.url.path not in responses:
            return httpx.Response(403, text="private provider error")
        return httpx.Response(200, json=responses[request.url.path])

    client_factory = partial(httpx.Client, transport=httpx.MockTransport(provider))
    monkeypatch.setattr(destination_names.httpx, "Client", client_factory)
    app = create_app(connections=store)
    app.state.identity_store = IdentityStore(tmp_path / "identity.db")
    with TestClient(app) as client:
        yield client, app, store, requests


def test_first_connection_can_pick_a_board_and_list_before_it_has_a_target(discovery):
    client, app, store, requests = discovery
    app.dependency_overrides[identity] = lambda: "alice"
    original = store.connection_set("alice")
    assert client.get("/connections/destinations/boards").json() == [
        {"id": "board1", "name": "Team board"}
    ]
    assert client.get("/connections/destinations/lists?board=board1").json() == [
        {"id": "list1", "name": "Follow up"}
    ]
    assert all(r.headers["Authorization"] == "Bearer alice-only" for r in requests)
    assert all(r.url.params["filter"] == "open" for r in requests)
    assert store.permission("alice", original)
    assert (
        client.patch(
            "/connections/issue_tracker/target", json={"target": "list1"}
        ).status_code
        == 200
    )
    assert not store.permission("alice", original)


def test_names_are_read_for_the_proposal_revision_without_event_contents(discovery):
    client, app, store, requests = discovery
    app.dependency_overrides[identity] = lambda: "alice"
    store.change_target("alice", "issue_tracker", "list1")
    revision = store.connection_set("alice")
    for kind, expected in (
        ("trello", "Team board / Follow up"),
        ("calendar", "Course calendar"),
    ):
        result = client.get(
            f"/connections/destinations/{kind}", params={"revision": revision}
        )
        assert result.json()[0]["name"] == expected
    assert requests[-1].url.params["fields"] == "summary"
    assert requests[-1].headers["Authorization"] == "Bearer calendar-only"
    assert all(r.method == "GET" for r in requests)
    store.change_target("alice", "issue_tracker", "list2")
    stale = client.get(
        "/connections/destinations/trello", params={"revision": revision}
    )
    assert stale.status_code == 409
    assert len(requests) == 3


def test_unlinked_owner_and_invalid_board_never_read_another_users_grant(discovery):
    client, app, store, requests = discovery
    assert client.get("/connections/destinations/boards").status_code == 401
    app.dependency_overrides[identity] = lambda: "bob"
    assert client.get("/connections/destinations/boards").status_code == 409
    assert (
        client.get(
            "/connections/destinations/trello",
            params={"revision": store.connection_set("alice")},
        ).status_code
        == 409
    )
    app.dependency_overrides[identity] = lambda: "alice"
    assert client.get("/connections/destinations/lists").status_code == 422
    assert client.get("/connections/destinations/lists?board=..").status_code == 400
    assert requests == []
    denied = client.get("/connections/destinations/lists?board=unavailable")
    assert denied.status_code == 502
    assert "private provider error" not in denied.text


def test_new_trello_user_can_refresh_an_expired_grant_before_choosing_a_list(
    discovery, monkeypatch
):
    client, app, store, requests = discovery
    app.dependency_overrides[identity] = lambda: "alice"
    store.connect(
        "alice",
        "issue_tracker",
        ProviderConnection(
            "",
            "",
            int(time.time()) - 1,
            b'{"mode":"bearer","access_token":"old","refresh_token":"refresh"}',
        ),
    )

    class OAuth:
        def __init__(self, provider):
            assert provider == "issue_tracker"

        def refresh(self, token):
            assert token == "refresh"
            return {
                "mode": "bearer",
                "access_token": "new",
                "refresh_token": "next",
            }, 3600

    monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)
    assert client.get("/connections/destinations/boards").status_code == 200
    assert requests[0].headers["Authorization"] == "Bearer new"
