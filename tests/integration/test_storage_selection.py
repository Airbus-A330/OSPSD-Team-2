"""Owner-scoped storage switching through the browser, API and kickoff resolver."""

import base64
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from threading import Event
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
from interface.agent_client import HTTPAgentClient
from interface.tests.test_cli import (
    API_URL,
    AGENT_URL,
    decisions as decisions,
    stack as stack,
)
from tests.test_project_kickoff_workflow import ControlledStorage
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

    team6_radio = re.search(
        r'<input\b[^>]*value="team6"[^>]*>', submit("account_status").text
    )
    assert team6_radio and "disabled" not in team6_radio.group()
    old_set = store.connection_set(owner)
    path = "/connections/storage/implementation"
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
    for provider in ("calendar", "storage", "issue_tracker"):
        store.connect(owner, provider, ProviderConnection(provider, "", None, b"{}"))
    page = submit("select_storage", implementation="team6").text
    assert 'value="team6" checked' in page
    assert "Bucket setup required" in page
    status = client.get("/connections?storage_options=true").json()
    assert status["storage_options"] == {"selected": "team6", "team6_bucket": None}
    assert status["connection_set_id"] in page
    assert "bucket-a" not in page
    with pytest.raises(PermissionError):
        store.storage_destination(owner, status["connection_set_id"])
    with (
        pytest.raises(LookupError),
        resolver.workflow(owner, status["connection_set_id"]),
    ):
        pass
    assert (
        'value="dropbox" checked'
        in submit("select_storage", implementation="dropbox").text
    )
    assert not store.permission(owner, status["connection_set_id"])
    submit("select_storage", implementation="team6")
    store.connect(
        owner, "storage_team6", bucket_connection({**SETTINGS, "S3_BUCKET": "bucket-b"})
    )
    page = submit("account_status").text
    assert 'value="team6" checked' in page and "bucket-b" in page
    assert "Bucket setup required" not in page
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


def test_google_cloud_connection_card_uses_only_the_assigned_owners_render_bucket(
    tmp_path, monkeypatch
):
    store = ProviderConnectionStore(tmp_path / "connections.sqlite", b"k" * 32)
    api = create_app(connections=store)
    owner = "owner-a"
    api.dependency_overrides[identity] = lambda: owner
    ui = TestClient(
        create_ui(
            account_factory=lambda: HTTPAccountClient(
                "http://localhost", token="test", transport=httpx.ASGITransport(app=api)
            )
        )
    )

    def submit(action):
        csrf = Inputs(ui.get("/").text).values["csrf"]
        return ui.post("/action", data={"csrf": csrf, "action": action})

    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("TEAM6_BUCKET_OWNER_ID", owner)
    assert "Connect Google Cloud" in submit("account_status").text
    page = submit("connect_team6").text
    assert "Google Cloud Storage · connected" in page and "bucket-a" in page
    assert "private-" not in page
    assert store.get(owner, "storage_team6") == bucket_connection(SETTINGS)
    revision = store.connection_set(owner)
    submit("connect_team6")
    assert store.permission(owner, revision)
    assert not store.uses_team6(owner)
    owner = "other"
    submit("account_status")
    page = submit("connect_team6").text
    assert "No Google Cloud bucket has been assigned to this account" in page
    assert "bucket-a" not in page
    assert store.get(owner, "storage_team6") is None
    submit("disconnect_team6")
    assert store.permission("owner-a", revision)
    owner = "owner-a"
    submit("account_status")
    assert "Google Cloud Storage · disconnected" in submit("disconnect_team6").text
    assert not store.permission(owner, revision)
    monkeypatch.delenv("S3_SECRET_KEY")
    assert (
        "Google Cloud storage settings are incomplete" in submit("connect_team6").text
    )
    assert store.get(owner, "storage_team6") is None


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


def test_legacy_dropbox_resolver_cannot_accept_a_team6_revision(tmp_path):
    from app.database import transaction

    path = tmp_path / "rollback.sqlite"
    store = ProviderConnectionStore(path, b"k" * 32)
    store.connect("owner", "storage", ProviderConnection("dropbox", "", None, b"{}"))
    store.connect("owner", "storage_team6", bucket_connection(SETTINGS))
    store.select_storage("owner", team6=True)
    approved_revision = store.connection_set("owner")
    assert store.permission("owner", approved_revision)
    # Exact permission query from the pre-selector resolver, against the same database.
    with transaction(path) as db:
        assert (
            db.execute(
                "SELECT 1 FROM connection_sets WHERE owner=$1 AND set_id=$2",
                ("owner", approved_revision),
            ).fetchone()
            is None
        )


@pytest.mark.parametrize("team6", [False, True])
def test_approval_card_keeps_registered_destination_after_switch(stack, team6):
    owner = stack.owners["a"]
    stack.connections.connect(
        owner,
        "storage",
        ProviderConnection("dbid:account12345678", "", None, b"fixture"),
    )
    stack.connections.connect(owner, "storage_team6", bucket_connection(SETTINGS))
    stack.connections.select_storage(owner, team6=team6)
    account = HTTPAccountClient(
        API_URL, token=stack.tokens["a"], transport=stack.transport()
    )
    agent = HTTPAgentClient(
        AGENT_URL,
        stack.tokens["a"],
        approval_url=API_URL + "/approved",
        connection_set=account.connection_set,
        transport=stack.transport(),
    )
    label = "Team 6 · bucket-a" if team6 else "Dropbox · account ending in 12345678"
    with TestClient(create_ui(agent_factory=lambda: agent)) as ui:
        csrf = Inputs(ui.get("/").text).values["csrf"]

        def submit(action, **fields):
            return ui.post(
                "/action", data={"csrf": csrf, "action": action, **fields}
            ).text

        page = submit("agent_submit", message="Prepare kickoff")
        assert f"Create · {label}</h4>" in page
        assert "/team2/milestone-3-kickoff.md" in page
        stack.connections.select_storage(owner, team6=not team6)
        refreshed = submit("agent_refresh")
        assert f"Create · {label}</h4>" in refreshed
        fields = Inputs(refreshed).values
        with httpx.Client(
            base_url=API_URL + "/approved/",
            headers={"Authorization": "Bearer " + stack.tokens["a"]},
            transport=stack.transport(),
        ) as client:
            record = client.get("proposals/" + fields["proposal_id"]).json()
            assert record["storage_destination"] == label
            assert record["digest"] == fields["digest"]
            denied = client.post(
                "proposals/" + fields["proposal_id"] + "/approve",
                json={"digest": record["digest"]},
            )
            assert denied.status_code == 403
        assert stack.provider_calls == []


def test_switch_during_approved_execution_stops_after_inflight_write(
    stack, monkeypatch
):
    owner = stack.owners["a"]
    stack.connections.connect(owner, "storage_team6", bucket_connection(SETTINGS))
    stack.connections.select_storage(owner, team6=True)
    dispatched, release = Event(), Event()
    create = ControlledStorage.create

    def blocked_create(self, path, content):
        dispatched.set()
        assert release.wait(10)
        return create(self, path, content)

    monkeypatch.setattr(ControlledStorage, "create", blocked_create)
    with httpx.Client(
        base_url=API_URL,
        headers={"Authorization": "Bearer " + stack.tokens["a"]},
        transport=stack.transport(),
    ) as client:
        revision = stack.connections.connection_set(owner)
        result = client.post(
            AGENT_URL + "/agent/requests",
            json={"goal": "Prepare kickoff"},
            headers={"X-Connection-Set": revision},
        ).json()
        proposal = result["proposal"]
        path = "/approved/proposals/" + proposal["proposal_id"]
        assert (
            client.post(
                path + "/approve", json={"digest": proposal["digest"]}
            ).status_code
            == 200
        )
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(client.post, path + "/execute")
            try:
                assert dispatched.wait(10)
                assert (
                    client.put(
                        "/connections/storage/implementation",
                        json={"implementation": "dropbox"},
                    ).status_code
                    == 204
                )
            finally:
                release.set()
            assert future.result().status_code >= 400
        record = client.get(path).json()
        assert record["state"] == "uncertain"
        assert (
            record["progress"]["storage"]["document"]["path"]
            == "/team2/milestone-3-kickoff.md"
        )
        assert stack.provider_calls == ["storage"]
