"""Tests of owner isolation and encrypted provider connection persistence."""

import sqlite3

import pytest
from cryptography.exceptions import InvalidTag

from app.provider_connections import ProviderConnection, ProviderConnectionStore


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
