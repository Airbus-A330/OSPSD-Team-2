"""Credential-free deployment lifecycle and disposable authorization checks."""

import base64
import json
import os
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from google.auth.exceptions import RefreshError, TransportError

from app import credential_store, google_calendar, hosting
from app.composition import get_calendar_service
from app.errors import ProviderFailureError, ProviderUnavailableError
from app.hosting import StartupConfigurationError, create_hosted_app, prepare_runtime
from app.identity import IdentityStore
import time

# Synthetic test fixtures only; these cannot authorize any Google account.
TOKEN_INFO = {
    "client_id": "test-client",
    "client_secret": "test-secret",
    "refresh_token": "test-refresh",
    "token": "test-access",
    "token_uri": "https://oauth2.googleapis.com/token",
    "expiry": "2000-01-01T00:00:00Z",
}
API_TOKEN = "test-only-deployment-key-" + "x" * 32


@pytest.fixture
def runtime(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    path = tmp_path / "token.json"
    monkeypatch.setenv("GOOGLE_CALENDAR_ID", "primary")
    monkeypatch.setenv("CALENDAR_API_TOKEN", API_TOKEN)
    monkeypatch.setenv("GOOGLE_CALENDAR_TOKEN_FILE", str(path))
    monkeypatch.setenv("GOOGLE_CALENDAR_TOKEN_JSON", json.dumps(TOKEN_INFO))
    monkeypatch.setenv("GOOGLE_CALENDAR_NONINTERACTIVE", "1")
    return path


@pytest.mark.parametrize(
    "key",
    [
        "GOOGLE_CALENDAR_ID",
        "CALENDAR_API_TOKEN",
        "GOOGLE_CALENDAR_TOKEN_FILE",
        "GOOGLE_CALENDAR_TOKEN_JSON",
    ],
)
def test_missing_runtime_configuration_fails_at_startup(runtime, monkeypatch, key):
    monkeypatch.delenv(key)
    with pytest.raises(StartupConfigurationError):
        prepare_runtime()


@pytest.mark.parametrize(
    "payload",
    [
        "not-json-private-detail",
        "[]",
        "{}",
        '{"refresh_token": "private-detail"}',
        '{"expiry": "private-detail"}',
    ],
)
def test_invalid_authorization_is_sanitized(runtime, monkeypatch, payload):
    monkeypatch.setenv("GOOGLE_CALENDAR_TOKEN_JSON", payload)
    with pytest.raises(StartupConfigurationError) as caught:
        prepare_runtime()
    assert payload not in str(caught.value)
    assert "private-detail" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert not runtime.exists()


def test_restart_uses_rotated_runtime_secret_instead_of_cached_token(
    runtime, monkeypatch
):
    prepare_runtime()
    if os.name != "nt":
        assert runtime.stat().st_mode & 0o777 == 0o600
    updated = dict(TOKEN_INFO, refresh_token="new-test-refresh")
    monkeypatch.setenv("GOOGLE_CALENDAR_TOKEN_JSON", json.dumps(updated))
    prepare_runtime()
    assert json.loads(runtime.read_text()) == updated
    if os.name != "nt":
        assert runtime.stat().st_mode & 0o777 == 0o600


def test_cached_file_cannot_hide_missing_runtime_secret(runtime, monkeypatch):
    prepare_runtime()
    monkeypatch.delenv("GOOGLE_CALENDAR_TOKEN_JSON")
    with pytest.raises(StartupConfigurationError):
        prepare_runtime()


@pytest.mark.parametrize("discard_cache", [True, False])
def test_restart_recovers_authorization_from_runtime_secret(
    runtime, monkeypatch, discard_cache
):
    from datetime import datetime, timedelta, timezone

    calls = []

    def refresh(credentials, request):
        assert credentials.refresh_token == TOKEN_INFO["refresh_token"]
        calls.append(1)
        credentials.token = f"refreshed-test-access-{len(calls)}"
        credentials.expiry = datetime.now(timezone.utc).replace(
            tzinfo=None
        ) + timedelta(hours=1)

    monkeypatch.setattr(credential_store.Credentials, "refresh", refresh)
    for start in range(2):
        prepare_runtime()
        with TestClient(create_hosted_app()) as client:
            assert client.get("/readyz").status_code == 503
            assert len(calls) == start  # Startup never contacts Google.
            credentials = credential_store.load_hosted_credentials(
                runtime, google_calendar.GOOGLE_CALENDAR_SCOPES
            )
            assert credentials.token == f"refreshed-test-access-{start + 1}"
            if os.name != "nt":
                assert runtime.stat().st_mode & 0o777 == 0o600
            assert client.get("/events/test-event").status_code == 503
        if discard_cache:
            runtime.unlink()  # Simulate Render discarding the local filesystem.
    assert len(calls) == 2


def test_unwritable_or_missing_token_directory_fails_safely(runtime, monkeypatch):
    monkeypatch.setenv(
        "GOOGLE_CALENDAR_TOKEN_FILE", str(runtime.parent / "missing" / "token.json")
    )
    with pytest.raises(StartupConfigurationError):
        prepare_runtime()


def test_readiness_does_not_depend_on_provider_availability(runtime, monkeypatch):
    application = create_hosted_app()
    store = IdentityStore(runtime.parent / "identity.sqlite")
    token = store.create_session("test-owner", expires_at=int(time.time()) + 600).token
    application.state.identity_store = store
    application.state.connection_store = object()
    application.state.oauth_states = object()
    application.state.workflow_resolver = object()
    application.state.approved_execution_ready = True
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "signin-client")
    monkeypatch.setenv("PROVIDER_OAUTH_RETURN_URL", "https://ui.example/")
    for prefix in ("GOOGLE_CALENDAR", "TRELLO_OAUTH"):
        monkeypatch.setenv(prefix + "_CLIENT_ID", "client")
        monkeypatch.setenv(prefix + "_CLIENT_SECRET", "secret")
        monkeypatch.setenv(prefix + "_REDIRECT_URI", "https://app.example/callback")
    monkeypatch.setenv("DROPBOX_APP_KEY", "client")
    monkeypatch.setenv("DROPBOX_APP_SECRET", "secret")
    monkeypatch.setenv("DROPBOX_REDIRECT_URI", "https://app.example/callback")
    provider = Mock()
    provider.get.side_effect = ProviderUnavailableError("Google unavailable")
    application.dependency_overrides[get_calendar_service] = lambda: provider
    with TestClient(application) as client:
        assert client.get("/readyz").status_code == 200
        provider.get.assert_not_called()
        response = client.get(
            "/events/event123", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 503
        assert client.get("/readyz").json() == {"status": "ready"}
        assert client.get("/healthz").status_code == 200
    assert application.state.ready is False
    assert application.state.api_token == ""


def test_readiness_rejects_partial_identity_and_provider_configuration(runtime):
    application = create_hosted_app()
    application.state.identity_store = IdentityStore(runtime.parent / "identity.sqlite")
    application.state.connection_store = object()
    application.state.oauth_states = object()
    application.state.workflow_resolver = object()
    with TestClient(application) as client:
        assert client.get("/readyz").json() == {"status": "not_ready"}


def test_hosted_api_is_protected_but_local_app_is_unchanged(runtime):
    application = create_hosted_app()
    application.state.identity_store = IdentityStore(runtime.parent / "identity.sqlite")
    with TestClient(application) as client:
        assert client.get("/events/test").status_code == 401
        assert (
            client.get(
                "/events/test", headers={"Authorization": "Bearer wrong"}
            ).status_code
            == 401
        )
        assert client.get("/openapi.json").status_code == 200
    from app.main import create_app

    assert TestClient(create_app()).get("/openapi.json").status_code == 200


def test_hosted_missing_token_never_opens_a_browser(runtime, monkeypatch):
    authorize = Mock()
    monkeypatch.setattr(
        google_calendar.InstalledAppFlow, "from_client_secrets_file", authorize
    )
    with pytest.raises(ProviderFailureError, match="operator setup"):
        google_calendar.build_google_calendar_client()
    authorize.assert_not_called()


def test_concurrent_refresh_reloads_persisted_token_once(runtime, monkeypatch):
    prepare_runtime()
    calls = []

    def refresh(credentials, request):
        calls.append(1)
        credentials.token = "updated-test-access"
        from datetime import datetime, timedelta, timezone

        credentials.expiry = datetime.now(timezone.utc).replace(
            tzinfo=None
        ) + timedelta(hours=1)

    monkeypatch.setattr(credential_store.Credentials, "refresh", refresh)
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(
            executor.map(
                lambda _: credential_store.load_hosted_credentials(
                    runtime, google_calendar.GOOGLE_CALENDAR_SCOPES
                ),
                range(4),
            )
        )
    assert len(calls) == 1
    assert all(result.token == "updated-test-access" for result in results)
    assert json.loads(runtime.read_text())["token"] == "updated-test-access"
    if os.name != "nt":
        assert runtime.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "error", [RefreshError("private-secret"), TransportError("private-secret")]
)
def test_hosted_refresh_failure_preserves_state_and_is_sanitized(
    runtime, monkeypatch, error
):
    prepare_runtime()
    before = runtime.read_text()
    monkeypatch.setattr(
        credential_store.Credentials, "refresh", Mock(side_effect=error)
    )
    expected = (
        ProviderUnavailableError
        if isinstance(error, TransportError)
        else ProviderFailureError
    )
    with pytest.raises(expected) as caught:
        google_calendar.build_google_calendar_client()
    assert "private-secret" not in str(caught.value)
    assert runtime.read_text() == before


def test_failed_atomic_write_preserves_previous_token(runtime, monkeypatch):
    prepare_runtime()
    before = runtime.read_text()
    monkeypatch.setattr(os, "replace", Mock(side_effect=OSError("test failure")))
    with pytest.raises(OSError):
        credential_store.write_token_atomically(runtime, "replacement")
    assert runtime.read_text() == before
    assert list(runtime.parent.iterdir()) == [runtime]


def test_sdk_refresh_persists_and_stale_client_reuses_new_token(runtime, monkeypatch):
    from datetime import datetime, timedelta, timezone

    info = dict(TOKEN_INFO, expiry="2099-01-01T00:00:00Z")
    monkeypatch.setenv("GOOGLE_CALENDAR_TOKEN_JSON", json.dumps(info))
    prepare_runtime()
    first = credential_store.load_hosted_credentials(
        runtime, google_calendar.GOOGLE_CALENDAR_SCOPES
    )
    stale = credential_store.load_hosted_credentials(
        runtime, google_calendar.GOOGLE_CALENDAR_SCOPES
    )
    refreshed = []

    def refresh(credentials, request):
        refreshed.append(1)
        credentials.token = "sdk-refreshed-test-token"
        credentials.expiry = datetime.now(timezone.utc).replace(
            tzinfo=None
        ) + timedelta(hours=1)

    monkeypatch.setattr(credential_store.Credentials, "refresh", refresh)
    first.refresh(Mock())  # The SDK can invoke this on a 401 after client creation.
    stale.refresh(Mock())
    assert refreshed == [1]
    assert first.token == stale.token == "sdk-refreshed-test-token"
    assert json.loads(runtime.read_text())["token"] == first.token


@pytest.mark.parametrize("authorized", [False, True])
def test_hosted_factory_preserves_lifecycle_state_and_observes_access(
    runtime, monkeypatch, authorized
):
    lifecycle = []
    observed = []
    exported = []
    route_calls = []

    @asynccontextmanager
    async def base_lifespan(app: FastAPI) -> AsyncIterator[dict[str, str]]:
        lifecycle.append("start")
        assert app.state.ready is False
        try:
            yield {"base_resource": "available"}
        finally:
            assert app.state.ready is False
            exported.extend(observed)
            lifecycle.append("stop")

    class ObserveRequests:
        """Controlled telemetry: record responses, export at base shutdown."""

        def __init__(self, app: ASGIApp) -> None:
            self.app = app

        async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
            async def observe(message: Message) -> None:
                if scope["type"] == "http" and message["type"] == "http.response.start":
                    observed.append(message["status"])
                await send(message)

            await self.app(scope, receive, observe)

    base = FastAPI(lifespan=base_lifespan)
    base.add_middleware(ObserveRequests)

    @base.get("/events/{event_id}")
    def read(request: Request, event_id: str) -> dict[str, str]:
        route_calls.append(event_id)
        return {"resource": request.state.base_resource}

    monkeypatch.setattr(hosting, "create_app", lambda: base)
    application = create_hosted_app()
    with TestClient(application) as client:
        assert lifecycle == ["start"]
        assert application.state.ready is True
        response = client.get(
            "/events/synthetic-id",
            headers={"Authorization": f"Bearer {API_TOKEN}"} if authorized else {},
        )
        assert response.status_code == 200
        assert response.json() == {"resource": "available"}
        assert route_calls == ["synthetic-id"]
        assert observed == [response.status_code]
        assert exported == []
    assert lifecycle == ["start", "stop"]
    assert exported == [response.status_code]
    assert application.state.ready is False
    assert application.state.api_token == ""


@pytest.mark.parametrize("failure_phase", ["startup", "shutdown"])
def test_hosted_factory_clears_readiness_and_access_after_base_failure(
    runtime, monkeypatch, failure_phase
):
    @asynccontextmanager
    async def base_lifespan(app: FastAPI) -> AsyncIterator[None]:
        if failure_phase == "startup":
            raise RuntimeError("controlled startup failure")
        yield
        raise RuntimeError("controlled shutdown failure")

    base = FastAPI(lifespan=base_lifespan)
    monkeypatch.setattr(hosting, "create_app", lambda: base)
    application = create_hosted_app()
    with pytest.raises(RuntimeError, match=f"controlled {failure_phase} failure"):
        with TestClient(application):
            assert application.state.ready is True
    assert application.state.ready is False
    assert application.state.api_token == ""


@pytest.mark.parametrize(
    "missing",
    [
        None,
        "IDENTITY_DATABASE",
        "PROVIDER_CONNECTION_DATABASE",
        "PROVIDER_ENCRYPTION_KEY",
        "APPROVAL_DATABASE",
        "AGENT_STATE_DATABASE",
        "GOOGLE_SIGNIN_CLIENT_ID",
        "GOOGLE_CALENDAR_CLIENT_ID",
        "GOOGLE_CALENDAR_CLIENT_SECRET",
        "GOOGLE_CALENDAR_REDIRECT_URI",
        "DROPBOX_APP_KEY",
        "DROPBOX_APP_SECRET",
        "DROPBOX_REDIRECT_URI",
        "TRELLO_OAUTH_CLIENT_ID",
        "TRELLO_OAUTH_CLIENT_SECRET",
        "TRELLO_OAUTH_REDIRECT_URI",
        "PROVIDER_OAUTH_RETURN_URL",
    ],
)
def test_hosted_ms2_configuration_builds_real_stores(
    tmp_path, monkeypatch, missing, caplog
):
    for key in (
        "IDENTITY_DATABASE",
        "PROVIDER_CONNECTION_DATABASE",
        "APPROVAL_DATABASE",
        "AGENT_STATE_DATABASE",
    ):
        monkeypatch.setenv(key, str(tmp_path / key))
    secret = "private-synthetic-credential"
    monkeypatch.setenv(
        "PROVIDER_ENCRYPTION_KEY", base64.urlsafe_b64encode(b"x" * 32).decode()
    )
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "test-signin")
    monkeypatch.setenv("PROVIDER_OAUTH_RETURN_URL", "https://ui.example/")
    for prefix in ("GOOGLE_CALENDAR", "TRELLO_OAUTH", "DROPBOX"):
        monkeypatch.setenv(
            prefix + ("_APP_KEY" if prefix == "DROPBOX" else "_CLIENT_ID"),
            "test-client",
        )
        monkeypatch.setenv(
            prefix + ("_APP_SECRET" if prefix == "DROPBOX" else "_CLIENT_SECRET"),
            secret,
        )
        monkeypatch.setenv(prefix + "_REDIRECT_URI", "https://api.example/callback")
    if missing:
        monkeypatch.delenv(missing)
    with TestClient(create_hosted_app()) as client:
        response = client.get("/readyz")
        assert response.status_code == (503 if missing else 200)
        assert response.json() == {"status": "not_ready" if missing else "ready"}
        assert client.get("/healthz").json() == {"status": "alive"}
        assert secret not in caplog.text + response.text


def test_web_role_serves_ui_and_api_on_one_origin(monkeypatch, tmp_path):
    monkeypatch.setenv("IDENTITY_DATABASE", str(tmp_path / "identity.sqlite"))
    host = "ospsd-team-2-5ogi.onrender.com"
    monkeypatch.setenv("SERVICE_ROLE", "web")
    monkeypatch.setenv("INTERFACE_ALLOWED_HOSTS", host)
    monkeypatch.setenv("INTERFACE_API_URL", f"https://{host}")
    monkeypatch.setenv("INTERFACE_SECURE_COOKIE", "1")
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "example-web-client")
    with TestClient(create_hosted_app(), base_url=f"https://{host}") as client:
        home = client.get("/")
        assert home.status_code == 200
        assert 'id="google-sign-in"' in home.text
        assert "example-web-client" in home.text
        assert "Secure" in home.headers["set-cookie"]
        assert client.get("/static/account.js").status_code == 200
        assert client.get("/usage").status_code == 200
        assert client.get("/healthz").json() == {"status": "alive"}
        assert client.get("/readyz").json()["status"] in {"ready", "not_ready"}
        assert client.get("/connections").status_code == 401
        assert client.get("/usage/summary").status_code == 401
        assert client.get("/workspace/destinations/boards").status_code == 401
        assert client.post("/action", data={"action": "sign_in"}).status_code == 403
        assert client.get("/", headers={"Host": "other.example"}).status_code == 400
        client.cookies.clear()
        for path, title in (
            ("/static/privacy.html", "Privacy Policy"),
            ("/static/terms.html", "Terms of Service"),
        ):
            assert f'<a href="{path}">{title}</a>' in home.text
            policy = client.get(path, follow_redirects=False)
            assert policy.status_code == 200
            assert policy.headers["content-type"].startswith("text/html")
            assert f"<h1>{title}</h1>" in policy.text


def test_hosted_workspace_forwards_signed_in_trello_board_and_list_queries(
    monkeypatch, tmp_path
):
    from interface import web
    from interface.clients import AccountView, ConnectionView
    from interface.tests.support import FakeAccount

    monkeypatch.setenv("IDENTITY_DATABASE", str(tmp_path / "identity.sqlite"))
    monkeypatch.setenv("SERVICE_ROLE", "web")
    account = FakeAccount("controlled")
    account.view = AccountView(
        True, "Owner", (ConnectionView("issue_tracker", "attention"),)
    )
    workspace = web.create_app(session_factory=lambda token: (None, None, account))
    monkeypatch.setattr(web, "create_environment_app", lambda: workspace)

    with TestClient(create_hosted_app()) as client:
        home = client.get("/")
        assert "Enter a list ID manually" in home.text
        for path, query in (("boards", {}), ("lists", {"board": "team-board"})):
            response = client.get(f"/workspace/destinations/{path}", params=query)
            assert response.status_code == 200
            assert response.json() == [{"id": "demo", "name": "Demo destination"}]

    assert account.actions == [("boards", ""), ("lists", "team-board")]
