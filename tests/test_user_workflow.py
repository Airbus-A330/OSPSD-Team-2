"""Per-user workflow resolution never falls back to process credentials."""

from contextlib import contextmanager

import pytest

from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.user_workflow import UserWorkflowResolver, configured_resolver


@pytest.mark.parametrize("provider", ["calendar", "storage"])
@pytest.mark.parametrize("failure", [False, True])
def test_refresh_persists_or_marks_attention_without_rotating_set(
    tmp_path, monkeypatch, provider, failure
):
    from app.provider_oauth import OAuthError

    path = tmp_path / "connections.sqlite"
    store = ProviderConnectionStore(path, b"k" * 32)
    for name in ("calendar", "storage", "issue_tracker"):
        store.connect(
            "owner",
            name,
            ProviderConnection(
                "target",
                "scope",
                1 if name == provider else None,
                b'{"refresh_token":"old"}',
            ),
        )
    set_id = store.connection_set("owner")
    calls = []

    class OAuth:
        def __init__(self, selected):
            assert selected == provider

        def refresh(self, token):
            assert token == "old"
            if failure:
                raise OAuthError("private")
            return {"refresh_token": "old", "access_token": "new"}, 3600

    @contextmanager
    def build(connections):
        calls.append(connections)
        yield "workflow"

    monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)
    resolver = UserWorkflowResolver(store, build)
    if failure:
        with pytest.raises(LookupError), resolver.workflow("owner", set_id):
            pass
    else:
        with resolver.workflow("owner", set_id):
            pass
    assert len(calls) == (0 if failure else 1)
    restarted = ProviderConnectionStore(path, b"k" * 32)
    connection = restarted.get("owner", provider)
    assert connection is not None
    assert connection.status == ("needs_attention" if failure else "connected")
    assert restarted.connection_set("owner") == set_id
    if failure:
        from fastapi.testclient import TestClient
        from app.identity_http import identity
        from app.main import create_app

        app = create_app(connections=restarted)
        app.dependency_overrides[identity] = lambda: "owner"
        with TestClient(app) as client:
            status = client.get("/connections").json()["providers"][provider]
            assert status["status"] == "needs_attention"
            assert status["needs_reconnect"] is True
        restarted.connect(
            "owner",
            provider,
            ProviderConnection("target", "scope", None, b"reconnected"),
        )
        assert restarted.get("owner", provider).status == "connected"
    else:
        assert b"new" in connection.credential


def test_workflow_resolves_only_the_owners_connections_and_fails_closed(tmp_path):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    seen = []

    @contextmanager
    def build(connections):
        seen.append({name: value.credential for name, value in connections.items()})
        yield "controlled-workflow"

    resolver = UserWorkflowResolver(store, build)
    for provider in ("calendar", "storage", "issue_tracker"):
        store.connect(
            "owner-a",
            provider,
            ProviderConnection("a", "", None, f"a-{provider}".encode()),
        )
        store.connect(
            "owner-b",
            provider,
            ProviderConnection("b", "", None, f"b-{provider}".encode()),
        )
    set_a = store.connection_set("owner-a")
    set_b = store.connection_set("owner-b")
    assert not resolver.permission("owner-b", set_a)
    with pytest.raises(PermissionError), resolver.workflow("owner-b", set_a):
        pass
    assert not seen
    with resolver.workflow("owner-b", set_b) as workflow:
        assert workflow == "controlled-workflow"
    assert seen == [
        {
            provider: f"b-{provider}".encode()
            for provider in ("calendar", "storage", "issue_tracker")
        }
    ]
    store.disconnect("owner-b", "storage")
    with pytest.raises(PermissionError), resolver.workflow("owner-b", set_b):
        pass
    with (
        pytest.raises(LookupError),
        resolver.workflow("owner-b", store.connection_set("owner-b")),
    ):
        pass
    assert len(seen) == 1
    assert ProviderConnectionStore(
        tmp_path / "connections.sqlite", b"k" * 32
    ).permission("owner-a", set_a)


def test_expired_refreshable_connections_are_refreshed_before_build(
    tmp_path, monkeypatch
):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        store.connect(
            "owner",
            provider,
            ProviderConnection(
                "account",
                "",
                1 if provider != "issue_tracker" else None,
                b'{"refresh_token":"refreshable"}',
            ),
        )
    connection_set = store.connection_set("owner")
    calls = []

    class OAuth:
        def __init__(self, provider):
            self.provider = provider

        def refresh(self, refresh_token):
            assert refresh_token == "refreshable"
            return {"refresh_token": refresh_token, "access_token": self.provider}, 3600

    monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)

    @contextmanager
    def build(connections):
        calls.append(connections)
        yield "workflow"

    resolver = UserWorkflowResolver(store, build)
    with resolver.workflow("owner", connection_set):
        pass
    assert len(calls) == 1
    store.connect(
        "owner", "issue_tracker", ProviderConnection("account", "", 1, b"expired")
    )
    with pytest.raises(PermissionError), resolver.workflow("owner", connection_set):
        pass
    with (
        pytest.raises(LookupError),
        resolver.workflow("owner", store.connection_set("owner")),
    ):
        pass
    assert len(calls) == 1


def test_missing_target_fails_before_provider_construction(tmp_path):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        store.connect(
            "owner",
            provider,
            ProviderConnection(
                "" if provider == "calendar" else "target", "", None, b"credential"
            ),
        )
    called = []

    @contextmanager
    def build(connections):
        called.append(connections)
        yield "workflow"

    with (
        pytest.raises(LookupError),
        UserWorkflowResolver(store, build).workflow(
            "owner", store.connection_set("owner")
        ),
    ):
        pass
    assert called == []


def test_trello_refresh_rotates_tokens_without_rotating_connection_set(
    tmp_path, monkeypatch
):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        credential = (
            b'{"mode":"bearer","access_token":"old","refresh_token":"old-refresh"}'
            if provider == "issue_tracker"
            else b"credential"
        )
        store.connect(
            "owner",
            provider,
            ProviderConnection(
                "target", "", 1 if provider == "issue_tracker" else None, credential
            ),
        )
    set_id = store.connection_set("owner")

    class OAuth:
        def __init__(self, provider):
            assert provider == "issue_tracker"

        def refresh(self, refresh_token):
            assert refresh_token == "old-refresh"
            return {
                "mode": "bearer",
                "access_token": "new",
                "refresh_token": "new-refresh",
            }, 3600

    @contextmanager
    def build(connections):
        assert b"new-refresh" in connections["issue_tracker"].credential
        yield "workflow"

    monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)
    with UserWorkflowResolver(store, build).workflow("owner", set_id) as result:
        assert result == "workflow"
    assert store.connection_set("owner") == set_id
    assert b"new-refresh" not in (tmp_path / "connections.sqlite").read_bytes()


def test_failed_refresh_persists_attention_and_never_constructs_provider(
    tmp_path, monkeypatch
):
    from app.provider_oauth import OAuthError

    database = tmp_path / "connections.sqlite"
    store = ProviderConnectionStore(database, b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        credential = (
            b'{"refresh_token":"refresh-secret"}'
            if provider == "issue_tracker"
            else b"credential"
        )
        store.connect(
            "owner",
            provider,
            ProviderConnection(
                "target", "", 1 if provider == "issue_tracker" else None, credential
            ),
        )
    set_id = store.connection_set("owner")
    called = []

    class OAuth:
        def __init__(self, provider):
            pass

        def refresh(self, refresh_token):
            raise OAuthError("failed")

    @contextmanager
    def build(connections):
        called.append(connections)
        yield "workflow"

    monkeypatch.setattr("app.user_workflow.ProviderOAuth", OAuth)
    with (
        pytest.raises(LookupError),
        UserWorkflowResolver(store, build).workflow("owner", set_id),
    ):
        pass
    assert called == []
    restarted = ProviderConnectionStore(database, b"k" * 32)
    assert restarted.get("owner", "issue_tracker").status == "needs_attention"
    assert restarted.connection_set("owner") == set_id


def test_configured_resolver_passes_owned_connections_to_provider_builder(
    tmp_path, monkeypatch
):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        store.connect(
            "owner",
            provider,
            ProviderConnection("account", "", None, provider.encode()),
        )
    set_id = store.connection_set("owner")
    observed = []

    @contextmanager
    def fake_provider_builder(connections, **settings):
        observed.append((connections, settings))
        yield "controlled"

    @contextmanager
    def issue_builder(connection):
        yield None

    monkeypatch.setattr(
        "app.user_workflow.user_workflow_builder", fake_provider_builder
    )
    resolver = configured_resolver(
        store,
        dropbox_app_key="key",
        dropbox_app_secret="secret",
        issue_builder=issue_builder,
    )
    with resolver.workflow("owner", set_id) as workflow:
        assert workflow == "controlled"
    assert {
        provider: connection.credential
        for provider, connection in observed[0][0].items()
    } == {
        provider: provider.encode()
        for provider in ("calendar", "storage", "issue_tracker")
    }
    assert observed[0][1]["issue_builder"] is issue_builder
