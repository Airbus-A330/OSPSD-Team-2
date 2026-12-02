"""Tests of owner isolation and encrypted provider connection persistence."""

import sqlite3

import pytest
from cryptography.exceptions import InvalidTag

from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.provider_connections import connection_needs_attention


def test_expired_trello_access_token_with_refresh_is_not_a_reconnect_failure():
    refreshable = ProviderConnection("list", "scope", 1, b'{"refresh_token":"private"}')
    assert not connection_needs_attention("issue_tracker", refreshable)


def test_refresh_preserves_set_and_reconnect_invalidates_it(tmp_path):
    path = tmp_path / "connections.db"
    store = ProviderConnectionStore(path, b"k" * 32)
    original = ProviderConnection("target", "scope", 1, b"old-secret")
    store.connect("a", "calendar", original)
    set_id = store.connection_set("a")
    store.refresh_credentials(
        "a", "calendar", credential=b"new-secret", expires_at=10, expected=original
    )
    assert store.connection_set("a") == set_id
    refreshed = store.get("a", "calendar")
    assert refreshed == ProviderConnection("target", "scope", 10, b"new-secret")
    assert b"new-secret" not in path.read_bytes()
    assert refreshed is not None
    store.mark_attention("a", "calendar", expected=refreshed)
    assert (
        ProviderConnectionStore(path, b"k" * 32).get("a", "calendar").status
        == "needs_attention"
    )
    store.connect("a", "calendar", original)
    assert store.connection_set("a") != set_id
    assert store.get("a", "calendar").status == "connected"


def test_connections_are_isolated_persisted_and_reconnectable(tmp_path):
    database = tmp_path / "connections.sqlite"
    key = b"k" * 32
    store = ProviderConnectionStore(database, key)
    first = ProviderConnection("account", "calendar", None, b"secret-token")
    store.connect("user-a", "calendar", first)
    assert store.get("user-b", "calendar") is None
    assert ProviderConnectionStore(database, key).get("user-a", "calendar") == first
    assert b"secret-token" not in database.read_bytes()
    assert "secret-token" not in repr(first)
    assert not store.disconnect("user-b", "calendar")
    assert store.disconnect("user-a", "calendar")
    assert store.get("user-a", "calendar") is None
    replacement = ProviderConnection("new-account", "calendar", 123, b"new-token")
    store.connect("user-a", "calendar", replacement)
    assert store.get("user-a", "calendar") == replacement


def test_ciphertext_cannot_be_moved_to_another_owner(tmp_path):
    database = tmp_path / "connections.sqlite"
    store = ProviderConnectionStore(database, b"k" * 32)
    store.connect("user-a", "calendar", ProviderConnection("a", "", None, b"secret"))
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE provider_connections SET owner = ?", ("user-b",))
    with pytest.raises(InvalidTag):
        store.get("user-b", "calendar")
