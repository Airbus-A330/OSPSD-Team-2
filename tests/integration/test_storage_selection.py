"""Owner-scoped storage switching through the browser, API and kickoff resolver."""

import base64
import sys
from contextlib import nullcontext
from datetime import UTC, datetime
from unittest.mock import Mock

import httpx
import pytest
from botocore.exceptions import ClientError  # type: ignore[import-untyped]
from fastapi.testclient import TestClient

from app.identity_http import identity
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.provision_team6 import bucket_connection, main as provision
from app.user_workflow import configured_resolver
from interface.account_client import HTTPAccountClient
from interface.tests.support import Inputs
from interface.web import create_app as create_ui

SETTINGS = {
    "S3_ENDPOINT": "https://storage.googleapis.com",
    "S3_REGION": "auto",
    "S3_BUCKET": "bucket-a",
    "S3_ACCESS_KEY": "private-key-a",
    "S3_SECRET_KEY": "private-secret-a",
}


def test_storage_selection_round_trip_and_approval_binding(tmp_path, monkeypatch):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    api = create_app(connections=store)
    owner = "a"
    api.dependency_overrides[identity] = lambda: owner
    client = TestClient(api)
    ui = TestClient(
        create_ui(
            account_factory=lambda: HTTPAccountClient(
                "http://localhost", token="test", transport=httpx.ASGITransport(app=api)
            )
        )
    )

    def submit(action, **fields):
        csrf = Inputs(ui.get("/").text).values["csrf"]
        return ui.post("/action", data={"csrf": csrf, "action": action, **fields})

    assert 'value="team6"  disabled' in submit("account_status").text
    old_set = store.connection_set(owner)
    path = "/connections/storage/implementation"
    assert client.put(path, json={"implementation": "team6"}).status_code == 409
    assert client.put(path, json={"implementation": "unknown"}).status_code == 400
    assert store.permission(owner, old_set)
    store.connect(owner, "storage_team6", bucket_connection(SETTINGS))
    for provider in ("calendar", "issue_tracker"):
        store.connect(owner, provider, ProviderConnection(provider, "", None, b"{}"))
    old_set = store.connection_set(owner)
    assert "bucket-a" in submit("account_status").text
    assert (
        'value="team6" checked' in submit("select_storage", implementation="team6").text
    )
    status = client.get("/connections?storage_options=true").json()
    assert status["storage_options"] == {
        "selected": "team6",
        "team6_bucket": "bucket-a",
    }
    assert "private-" not in str(status)
    current = status["connection_set_id"]
    assert current != old_set
    # A repeat selection is idempotent, including across processes.
    assert client.put(path, json={"implementation": "team6"}).status_code == 204
    assert (
        ProviderConnectionStore(
            tmp_path / "connections.sqlite", b"k" * 32
        ).connection_set(owner)
        == current
    )
    resolver = api.state.workflow_resolver
    with pytest.raises(PermissionError), resolver.workflow(owner, old_set):
        pass

    owner = "b"
    assert client.get("/connections?storage_options=true").json()[
        "storage_options"
    ] == {"selected": "dropbox", "team6_bucket": None}
    assert client.put(path, json={"implementation": "team6"}).status_code == 409
    owner = "a"
    assert (
        'value="dropbox" checked'
        in submit("select_storage", implementation="dropbox").text
    )
    assert not store.permission(owner, current)
    with (
        pytest.raises(LookupError),
        resolver.workflow(owner, store.connection_set(owner)),
    ):
        pass
    assert store.get(owner, "storage_team6") is not None


def test_selected_bucket_writes_through_the_team6_package(tmp_path, monkeypatch):
    owner = "owner-a"
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    store.connect(owner, "storage_team6", bucket_connection(SETTINGS))
    store.select_storage(owner, team6=True)
    for provider in ("calendar", "issue_tracker"):
        store.connect(owner, provider, ProviderConnection(provider, "", None, b"{}"))
    current = store.connection_set(owner)
    calendar, issues = Mock(), Mock()
    monkeypatch.setattr(
        "app.user_providers.user_calendar_provider", lambda c: nullcontext(calendar)
    )

    # Use the installed Team 6 adapter and observe its actual write at the S3 SDK boundary.

    sdk = Mock()
    sdk.head_object.side_effect = [
        ClientError(
            {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
            "HeadObject",
        ),
        {
            "ContentLength": 5,
            "ETag": '"test"',
            "LastModified": datetime(2030, 1, 1, tzinfo=UTC),
        },
    ]
    constructor = Mock(return_value=sdk)
    monkeypatch.setattr("boto3.client", constructor)
    resolver = configured_resolver(
        store,
        dropbox_app_key="",
        dropbox_app_secret="",
        issue_builder=lambda c: nullcontext(issues),
    )
    with resolver.workflow(owner, current) as workflow:
        document = workflow.storage.create("/notes.md", b"hello")
        assert document.path == "/notes.md" and document.size == 5
        assert sdk.upload_fileobj.call_args.args[1:] == ("bucket-a", "notes.md")
        assert constructor.call_args.kwargs["aws_access_key_id"] == "private-key-a"
        assert workflow.issues is issues


def test_operator_links_and_removes_only_the_specified_owners_bucket(
    tmp_path, monkeypatch
):
    path = tmp_path / "connections.sqlite"
    key = b"k" * 32
    store = ProviderConnectionStore(path, key)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("PROVIDER_CONNECTION_DATABASE", str(path))
    monkeypatch.setenv(
        "PROVIDER_ENCRYPTION_KEY", base64.urlsafe_b64encode(key).decode()
    )
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    other_set = store.connection_set("b")
    monkeypatch.setattr(sys, "argv", ["provision", store.connection_set("a")])
    provision()
    assert store.get("a", "storage_team6") == bucket_connection(SETTINGS)
    assert not store.uses_team6("a")
    assert store.get("b", "storage_team6") is None
    assert store.permission("b", other_set)
    with pytest.raises(SystemExit):
        provision()  # The original set is no longer current.
    monkeypatch.setattr(
        sys, "argv", ["provision", store.connection_set("a"), "--unlink"]
    )
    provision()
    assert store.get("a", "storage_team6") is None
