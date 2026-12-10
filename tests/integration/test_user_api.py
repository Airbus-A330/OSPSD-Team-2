"""Authentication and isolation at the direct API boundary."""

from contextlib import contextmanager
import time
from unittest.mock import Mock

import pytest
from calendar_contract import CreateEvent, Event
from fastapi.testclient import TestClient

from app.identity import IdentityStore
from app.main import create_app
from app.oauth_state import OAuthStateStore
from app.provider_connections import ProviderConnection, ProviderConnectionStore


@pytest.mark.parametrize("operation", ["disconnect", "target", "authorize"])
def test_connection_operations_cannot_select_another_owner(
    tmp_path, monkeypatch, operation
):
    identities = IdentityStore(tmp_path / "identity.sqlite")
    expiry = int(time.time()) + 60
    token_a = identities.create_session("a", expires_at=expiry).token
    token_b = identities.create_session("b", expires_at=expiry).token
    owner_b = identities.authenticate(token_b)
    assert owner_b
    connections = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    original = ProviderConnection("b-list", "", None, b"b-secret")
    connections.connect(owner_b, "issue_tracker", original)
    set_b = connections.connection_set(owner_b)
    app = create_app(
        connections=connections,
        oauth_states=OAuthStateStore(tmp_path / "oauth.sqlite", b"k" * 32),
    )
    app.state.identity_store = identities

    class OAuth:
        def __init__(self, provider):
            pass

        def authorization_url(self, state, verifier):
            return "https://example.test/authorize?state=" + state

    monkeypatch.setattr("app.connection_http.ProviderOAuth", OAuth)
    headers = {"Authorization": f"Bearer {token_a}"}
    with TestClient(app) as client:
        if operation == "disconnect":
            response = client.delete(
                "/connections/issue_tracker", headers=headers, params={"owner": owner_b}
            )
            assert response.status_code == 404
        elif operation == "target":
            response = client.patch(
                "/connections/issue_tracker/target",
                headers=headers,
                json={"target": "stolen", "owner": owner_b},
            )
            assert response.status_code == 400
        else:
            response = client.post(
                "/connections/issue_tracker/authorize",
                headers=headers,
                params={"owner": owner_b},
            )
            assert response.status_code == 200
        assert "b-secret" not in response.text
    assert connections.get(owner_b, "issue_tracker") == original
    assert connections.connection_set(owner_b) == set_b


def test_direct_api_rejects_cross_user_sets_and_fails_closed(tmp_path):
    identities = IdentityStore(tmp_path / "identities.sqlite")
    expires_at = int(time.time()) + 60
    token_a = identities.create_session("subject-a", expires_at=expires_at).token
    token_b = identities.create_session("subject-b", expires_at=expires_at).token
    owner_a = identities.authenticate(token_a)
    assert owner_a is not None
    connections = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    set_a = connections.connection_set(owner_a)
    calls = []

    @contextmanager
    def builder(selected):
        calls.append(selected)
        yield None

    application = create_app(
        connections=connections,
        issue_builder=builder,
        dropbox_app_key="app-key",
        dropbox_app_secret="app-secret",
    )
    application.state.identity_store = identities
    body = {
        "event": {
            "title": "Kickoff",
            "start": "2030-01-07T15:00:00Z",
            "end": "2030-01-07T16:00:00Z",
        },
        "document_path": "/kickoff.md",
        "document_content": "agenda",
        "issue_title": "Follow up",
    }
    with TestClient(application) as client:
        assert client.get("/events/event-1").status_code == 401
        assert (
            client.get(
                "/events/event-1", headers={"Authorization": "Bearer invalid"}
            ).status_code
            == 401
        )
        a = {"Authorization": f"Bearer {token_a}", "X-Connection-Set": set_a}
        b = {"Authorization": f"Bearer {token_b}", "X-Connection-Set": set_a}
        assert (
            client.post("/workflows/project-kickoff", headers=b, json=body).status_code
            == 404
        )
        assert (
            client.post("/workflows/project-kickoff", headers=a, json=body).status_code
            == 503
        )
        assert client.get("/events/event-1", headers=a).status_code == 503
        identities.revoke(token_a)
        assert client.get("/events/event-1", headers=a).status_code == 401
    assert calls == []


def test_production_disables_raw_credential_registration(tmp_path):
    identities = IdentityStore(tmp_path / "identities.sqlite")
    token = identities.create_session("a", expires_at=int(time.time()) + 60).token
    app = create_app(
        connections=ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    )
    app.state.identity_store = identities
    with TestClient(app, base_url="https://testserver") as client:
        response = client.put(
            "/connections/issue_tracker",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "account_id": "list-a",
                "credentials": {"mode": "bearer", "access_token": "private-token"},
            },
        )
    assert response.status_code == 403
    assert b"private-token" not in (tmp_path / "connections.sqlite").read_bytes()


def test_expired_issue_connection_status_is_private_and_actionable(tmp_path):
    identities = IdentityStore(tmp_path / "identities.sqlite")
    expiry = int(time.time()) + 60
    token_a = identities.create_session("a", expires_at=expiry).token
    token_b = identities.create_session("b", expires_at=expiry).token
    owner = identities.authenticate(token_a)
    assert owner
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    store.connect(owner, "issue_tracker", ProviderConnection("list", "", 1, b"secret"))
    app = create_app(connections=store)
    app.state.identity_store = identities
    with TestClient(app) as client:
        response = client.get(
            "/connections", headers={"Authorization": f"Bearer {token_a}"}
        )
        assert (
            response.json()["providers"]["issue_tracker"]["status"] == "needs_attention"
        )
        assert response.json()["providers"]["issue_tracker"]["needs_reconnect"] is True
        assert "secret" not in response.text
        store.connect(
            owner, "issue_tracker", ProviderConnection("", "", None, b"secret")
        )
        fresh = client.get(
            "/connections", headers={"Authorization": f"Bearer {token_a}"}
        ).json()["providers"]["issue_tracker"]
        assert fresh["needs_destination"] and not fresh["needs_reconnect"]
        store.change_target(owner, "issue_tracker", "list-a")
        saved = client.get(
            "/connections", headers={"Authorization": f"Bearer {token_a}"}
        ).json()["providers"]["issue_tracker"]
        assert saved["account_id"] == "list-a" and not saved["needs_destination"]
        other = client.get(
            "/connections", headers={"Authorization": f"Bearer {token_b}"}
        )
        assert other.json()["providers"]["issue_tracker"] is None


def test_connections_are_owned_encrypted_and_persist_across_restart(tmp_path):
    identities_path = tmp_path / "identity.sqlite"
    database = tmp_path / "connections.sqlite"
    identities = IdentityStore(identities_path)
    expires = int(time.time()) + 60
    token_a = identities.create_session("user-a", expires_at=expires).token
    token_b = identities.create_session("user-b", expires_at=expires).token
    store = ProviderConnectionStore(database, b"k" * 32)
    app = create_app(connections=store, allow_test_credential_registration=True)
    app.state.identity_store = identities
    a = {"Authorization": f"Bearer {token_a}"}
    b = {"Authorization": f"Bearer {token_b}"}
    body = {
        "account_id": "list-a",
        "credentials": {"mode": "bearer", "access_token": "a-secret-token"},
    }
    with TestClient(app, base_url="https://testserver") as client:
        assert client.put("/connections/issue_tracker", json=body).status_code == 401
        assert (
            client.put("/connections/issue_tracker", headers=a, json=body).status_code
            == 204
        )
        assert "a-secret-token" not in client.get("/connections", headers=a).text
        assert (
            client.get("/connections", headers=b).json()["providers"]["issue_tracker"]
            is None
        )
        assert client.delete("/connections/issue_tracker", headers=b).status_code == 404
        assert b"a-secret-token" not in database.read_bytes()
        body["credentials"]["access_token"] = "replacement-secret"
        assert (
            client.put("/connections/issue_tracker", headers=a, json=body).status_code
            == 204
        )
    restarted = create_app(connections=ProviderConnectionStore(database, b"k" * 32))
    restarted.state.identity_store = IdentityStore(identities_path)
    with TestClient(restarted, base_url="https://testserver") as client:
        assert (
            client.get("/connections", headers=a).json()["providers"]["issue_tracker"][
                "account_id"
            ]
            == "list-a"
        )
        assert client.delete("/connections/issue_tracker", headers=a).json() == {
            "state": "disconnected",
            "remote_revocation": "not_supported",
        }
        assert (
            client.get("/connections", headers=a).json()["providers"]["issue_tracker"]
            is None
        )
        identities.revoke(token_a)
        assert client.get("/connections", headers=a).status_code == 401


def test_calendar_reads_use_only_the_authenticated_users_connection(
    tmp_path, monkeypatch
):
    identities = IdentityStore(tmp_path / "identities.sqlite")
    expiry = int(time.time()) + 60
    token_a = identities.create_session("a", expires_at=expiry).token
    token_b = identities.create_session("b", expires_at=expiry).token
    owner_a, owner_b = (
        identities.authenticate(token_a),
        identities.authenticate(token_b),
    )
    assert owner_a and owner_b
    connections = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    connections.connect(
        owner_a, "calendar", ProviderConnection("calendar-a", "", None, b"secret-a")
    )
    connections.connect(
        owner_b, "calendar", ProviderConnection("calendar-b", "", None, b"secret-b")
    )
    set_b = connections.connection_set(owner_b)
    calls = []

    @contextmanager
    def open_calendar(connection):
        calls.append(connection.account_id)
        provider = Mock()
        provider.get_event.return_value = Event(
            id="event-1",
            title=connection.account_id,
            start="2030-01-07T15:00:00Z",
            end="2030-01-07T16:00:00Z",
        )
        yield provider

    monkeypatch.setattr("app.main.user_calendar_provider", open_calendar)
    monkeypatch.setenv("GOOGLE_CALENDAR_ID", "shared-bad")
    app = create_app(connections=connections)
    app.state.identity_store = identities
    headers_a = {"Authorization": f"Bearer {token_a}"}
    with TestClient(app) as client:
        assert (
            client.get(
                "/events/event-1", headers={**headers_a, "X-Connection-Set": set_b}
            ).status_code
            == 404
        )
        assert calls == []
        response = client.get("/events/event-1", headers=headers_a)
        assert response.status_code == 200
        assert response.json()["title"] == "calendar-a"
        assert calls == ["calendar-a"]
        connections.disconnect(owner_a, "calendar")
        assert client.get("/events/event-1", headers=headers_a).status_code == 503
        identities.revoke(token_a)
        assert client.get("/events/event-1", headers=headers_a).status_code == 401
        assert calls == ["calendar-a"]


def test_calendar_writes_use_only_the_authenticated_users_connection(
    tmp_path, monkeypatch
):
    identities = IdentityStore(tmp_path / "identities.sqlite")
    token = identities.create_session(
        "subject-a", expires_at=int(time.time()) + 60
    ).token
    owner = identities.authenticate(token)
    assert owner
    connections = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    connections.connect(
        owner,
        "calendar",
        ProviderConnection("calendar-a", "", None, b"secret-a"),
    )
    calls = []

    @contextmanager
    def open_calendar(connection):
        provider = Mock()
        provider.create_event.return_value = Event(
            id="created-1",
            title="Kickoff",
            start="2030-01-07T15:00:00Z",
            end="2030-01-07T16:00:00Z",
        )
        calls.append((connection.account_id, provider))
        yield provider

    monkeypatch.setattr("app.main.user_calendar_provider", open_calendar)
    app = create_app(connections=connections)
    app.state.identity_store = identities
    with TestClient(app) as client:
        response = client.post(
            "/events",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "title": "Kickoff",
                "start": "2030-01-07T15:00:00Z",
                "end": "2030-01-07T16:00:00Z",
            },
        )
    assert response.status_code == 201
    assert response.json()["id"] == "created-1"
    assert calls[0][0] == "calendar-a"
    calls[0][1].create_event.assert_called_once_with(
        CreateEvent(
            title="Kickoff",
            start="2030-01-07T15:00:00Z",
            end="2030-01-07T16:00:00Z",
        )
    )


def test_calendar_read_refresh_failure_persists_reconnect_state(tmp_path, monkeypatch):
    from app.provider_oauth import OAuthError

    identities = IdentityStore(tmp_path / "identity.sqlite")
    token = identities.create_session("owner", expires_at=int(time.time()) + 600).token
    owner = identities.authenticate(token)
    assert owner
    database = tmp_path / "connections.sqlite"
    connections = ProviderConnectionStore(database, b"k" * 32)
    connections.connect(
        owner,
        "calendar",
        ProviderConnection("primary", "scope", 1, b'{"refresh_token":"expired"}'),
    )

    class OAuth:
        def __init__(self, provider):
            assert provider == "calendar"

        def refresh(self, refresh_token):
            raise OAuthError("sensitive provider detail")

    monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)
    app = create_app(connections=connections)
    app.state.identity_store = identities
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        response = client.get("/events/event-1", headers=headers)
        assert response.status_code == 503
        assert "sensitive provider detail" not in response.text
        status = client.get("/connections", headers=headers).json()
        assert status["providers"]["calendar"]["needs_reconnect"] is True
    reopened = ProviderConnectionStore(database, b"k" * 32)
    connection = reopened.get(owner, "calendar")
    assert connection is not None
    assert connection.status == "needs_attention"
