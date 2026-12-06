"""Self-service Google bucket authorization and create-only kickoff writes."""

import html
import re
from contextlib import nullcontext
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient

from app.errors import StorageConflictError
from app.gcs_kickoff import GCS_SCOPE
from app.identity_http import identity
from app.main import create_app
from app.oauth_state import OAuthStateStore
from app.provider_connections import ProviderConnectionStore, ProviderConnection
from app.provider_oauth import ProviderOAuth
from app.user_workflow import configured_resolver, resolve_connection
from interface.account_client import HTTPAccountClient
from interface.tests.support import Inputs
from interface.web import create_app as create_ui


def test_personal_google_buckets_from_browser_through_approved_storage_boundary(
    tmp_path, monkeypatch
):
    store = ProviderConnectionStore(tmp_path / "connections", b"k" * 32)
    api = create_app(
        connections=store, oauth_states=OAuthStateStore(tmp_path / "oauth", b"k" * 32)
    )
    owner = "alice"
    api.dependency_overrides[identity] = lambda: owner
    client = TestClient(api, follow_redirects=False)
    ui = TestClient(
        create_ui(
            account_factory=lambda: HTTPAccountClient(
                "http://localhost", token="test", transport=httpx.ASGITransport(app=api)
            )
        )
    )
    monkeypatch.delenv("TEAM6_BUCKET_OWNER_ID", raising=False)
    for suffix, value in (
        ("CLIENT_ID", "test"),
        ("CLIENT_SECRET", "test"),
        ("REDIRECT_URI", "https://team.example/connections/calendar/callback"),
    ):
        monkeypatch.setenv("GOOGLE_CALENDAR_" + suffix, value)

    objects = {}

    def google(request):
        user = request.headers["Authorization"].removeprefix("Bearer ")
        path = request.url.path
        bucket = path.split("/b/")[1].split("/")[0]
        if bucket != user + "-bucket":
            return httpx.Response(403)
        if path.endswith("/iam/testPermissions"):
            assert request.url.params.get_list("permissions") == [
                "storage.objects.create",
                "storage.objects.get",
            ]
            return httpx.Response(
                200, json={"permissions": request.url.params.get_list("permissions")}
            )
        if request.method == "GET":
            return httpx.Response(404)
        assert request.method == "POST" and path == f"/upload/storage/v1/b/{bucket}/o"
        assert request.url.params["ifGenerationMatch"] == "0"
        key = request.url.params["name"]
        if (bucket, key) in objects:
            return httpx.Response(412)
        objects[bucket, key] = request.content
        return httpx.Response(
            200,
            json={
                "bucket": bucket,
                "name": key,
                "size": str(len(request.content)),
                "etag": "abc",
                "updated": "2030-01-01T12:00:00Z",
            },
        )

    def google_client(token):
        return httpx.Client(
            base_url="https://storage.googleapis.com",
            headers={"Authorization": "Bearer " + token},
            transport=httpx.MockTransport(google),
        )

    monkeypatch.setattr("app.connection_http.google_storage_client", google_client)
    monkeypatch.setattr("app.user_providers.google_storage_client", google_client)
    monkeypatch.setattr(
        ProviderOAuth,
        "exchange",
        lambda self, state, verifier, code: {
            "token": code,
            "refresh_token": "refresh-" + code,
            "_expires_in": "3600",
        },
    )
    monkeypatch.setattr(
        "app.user_providers.user_calendar_provider", lambda grant: nullcontext(Mock())
    )
    resolver = configured_resolver(
        store,
        dropbox_app_key="",
        dropbox_app_secret="",
        issue_builder=lambda grant: nullcontext(Mock()),
    )

    def submit(action, **fields):
        csrf = Inputs(ui.get("/").text).values["csrf"]
        return ui.post("/action", data={"csrf": csrf, "action": action, **fields})

    def start(bucket):
        submit("account_status")
        page = submit("connect_team6", bucket=bucket)
        link = re.search(r'href="(https://accounts.google.com/[^"]+)"', page.text)
        assert link
        params = parse_qs(urlsplit(html.unescape(link[1])).query)
        assert params["scope"] == [GCS_SCOPE]
        assert params["code_challenge_method"] == ["S256"]
        assert params["redirect_uri"] == [
            "https://team.example/connections/calendar/callback"
        ]
        return params["state"][0]

    def finish(state, code):
        return client.get(
            "/connections/calendar/callback", params={"state": state, "code": code}
        ).status_code

    assert (
        client.post(
            "/connections/team6/bucket/authorize",
            json={"bucket": "https://bad.example/path"},
        ).status_code
        == 400
    )
    for owner in ("alice", "bob"):
        for provider in ("calendar", "issue_tracker"):
            store.connect(
                owner, provider, ProviderConnection(provider, "", None, b"{}")
            )
        state = start(owner + "-bucket")
        assert finish(state, owner) == 303
        assert finish(state, owner) == 400
        assert store.get(owner, "calendar").account_id == "calendar"
        assert owner + "-bucket" in submit("account_status").text
        submit("select_storage", implementation="team6")
        with resolver.workflow(owner, store.connection_set(owner)) as workflow:
            result = workflow.storage.create("/kickoff.md", owner.encode())
            assert result.path == "/kickoff.md" and result.size == len(owner)
            with pytest.raises(StorageConflictError):
                workflow.storage.create("/kickoff.md", b"replacement")
    assert objects == {
        ("alice-bucket", "kickoff.md"): b"alice",
        ("bob-bucket", "kickoff.md"): b"bob",
    }
    before = store.connection_set("bob")
    assert finish(start("alice-bucket"), "bob") == 403
    assert store.permission("bob", before)
    stale = start("bob-bucket")
    submit("disconnect_team6")
    assert finish(stale, "bob") == 400
    assert store.get("bob", "storage_team6") is None
    assert store.get("alice", "storage_team6").account_id == "alice-bucket"


def test_expired_google_bucket_grant_refreshes_without_changing_the_approved_destination(
    tmp_path, monkeypatch
):
    store = ProviderConnectionStore(tmp_path / "connections", b"k" * 32)
    store.connect(
        "alice",
        "storage_team6",
        ProviderConnection(
            "alice-bucket", GCS_SCOPE, 1, b'{"token":"old","refresh_token":"demo"}'
        ),
    )
    revision = store.connection_set("alice")
    monkeypatch.setenv("GOOGLE_CALENDAR_CLIENT_ID", "test")
    monkeypatch.setenv("GOOGLE_CALENDAR_CLIENT_SECRET", "test")
    monkeypatch.setenv(
        "GOOGLE_CALENDAR_REDIRECT_URI",
        "https://team.example/connections/calendar/callback",
    )
    post = Mock(
        return_value=httpx.Response(
            200,
            json={"access_token": "fresh", "expires_in": 3600},
            request=httpx.Request("POST", "https://oauth2.googleapis.com/token"),
        )
    )
    monkeypatch.setattr(httpx.Client, "post", post)
    grant = resolve_connection(store, "alice", "storage_team6")
    assert post.call_args.args == ("https://oauth2.googleapis.com/token",)
    assert grant.account_id == "alice-bucket" and b"fresh" in grant.credential
    assert store.permission("alice", revision)
