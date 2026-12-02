"""Per-user workflow resolution never falls back to process credentials."""

from contextlib import contextmanager

import pytest

from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.user_workflow import UserWorkflowResolver, configured_resolver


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


def test_expired_refreshable_connections_are_left_to_the_builder(tmp_path):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    for provider in ("calendar", "storage", "issue_tracker"):
        store.connect(
            "owner",
            provider,
            ProviderConnection(
                "account",
                "",
                1 if provider != "issue_tracker" else None,
                b"refreshable",
            ),
        )
    connection_set = store.connection_set("owner")
    calls = []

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
