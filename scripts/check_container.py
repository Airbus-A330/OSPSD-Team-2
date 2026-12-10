"""Offline container smoke check for the per-user API boundary."""

import base64
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import uvicorn

from app.hosting import create_hosted_app
from app.identity import IdentityStore


@contextmanager
def running_api():
    """Start the real hosted application on an ephemeral loopback port."""
    server = uvicorn.Server(
        uvicorn.Config(create_hosted_app(), host="127.0.0.1", port=0, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started, "Server failed to start"
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        assert not thread.is_alive(), "Server failed to stop"


def request(base: str, path: str, *, token: str = "", method: str = "GET"):
    """Send a local request and return its status and decoded body."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    req = urllib.request.Request(base + path, headers=headers, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=3)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        payload = response.read()
        return response.status, json.loads(payload) if payload else None


def check_api(directory: Path) -> None:
    """Verify readiness and session enforcement without provider credentials."""
    settings = {
        "IDENTITY_DATABASE": "",
        "PROVIDER_CONNECTION_DATABASE": "",
        "PROVIDER_ENCRYPTION_KEY": "",
        "DROPBOX_APP_KEY": "",
        "DROPBOX_APP_SECRET": "",
    }
    with patch.dict(os.environ, settings):
        with running_api() as base:
            assert request(base, "/healthz") == (200, {"status": "alive"})
            assert request(base, "/readyz") == (503, {"status": "not_ready"})
            assert request(base, "/events/test-event")[0] == 503

        identity_path = directory / "identity.sqlite"
        os.environ.update(
            {
                "IDENTITY_DATABASE": str(identity_path),
                "PROVIDER_CONNECTION_DATABASE": str(directory / "connections.sqlite"),
                "PROVIDER_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"k" * 32).decode(),
                "GOOGLE_SIGNIN_CLIENT_ID": "synthetic-signin-client",
                "PROVIDER_OAUTH_RETURN_URL": "https://ui.example/",
                "GOOGLE_CALENDAR_CLIENT_ID": "synthetic-calendar-client",
                "GOOGLE_CALENDAR_CLIENT_SECRET": "synthetic-calendar-secret",
                "GOOGLE_CALENDAR_REDIRECT_URI": "https://app.example/connections/calendar/callback",
                "DROPBOX_APP_KEY": "synthetic-app-key",
                "DROPBOX_APP_SECRET": "synthetic-app-secret",
                "DROPBOX_REDIRECT_URI": "https://app.example/connections/storage/callback",
                "TRELLO_OAUTH_CLIENT_ID": "synthetic-trello-client",
                "TRELLO_OAUTH_CLIENT_SECRET": "synthetic-trello-secret",
                "TRELLO_OAUTH_REDIRECT_URI": "https://app.example/connections/issue_tracker/callback",
                "APPROVAL_DATABASE": str(directory / "approvals.sqlite"),
                "AGENT_STATE_DATABASE": str(directory / "runs.sqlite"),
            }
        )
        identities = IdentityStore(identity_path)
        token = identities.create_session(
            "synthetic-owner", expires_at=int(time.time()) + 600
        ).token
        with running_api() as base:
            assert request(base, "/readyz") == (200, {"status": "ready"})
            assert request(base, "/events/test-event")[0] == 401
            assert request(base, "/events/test-event", token="invalid")[0] == 401
            # A valid session alone cannot use a shared provider account.
            assert request(base, "/events/test-event", token=token)[0] == 503
            assert request(base, "/connections", token=token)[0] == 200
            assert request(base, "/auth/logout", token=token, method="POST")[0] == 204
            assert request(base, "/connections", token=token)[0] == 401
            assert request(base, "/readyz")[0] == 200


def main() -> None:
    """Verify image contents and the authenticated API with networking disabled."""
    getuid = getattr(os, "getuid", None)
    assert callable(getuid), "Container check requires a POSIX runtime"
    assert getuid() == 10001, "Runtime must use the unprivileged service user"
    assert not list(Path("/app").glob("*.json")), "Unexpected runtime JSON inputs"
    assert not Path("/app/.git").exists(), "Git history must not enter the image"
    assert not list(Path("/app/app").rglob("*.json")), "Unexpected JSON in app sources"
    with tempfile.TemporaryDirectory(prefix="api-smoke-") as directory:
        check_api(Path(directory))
    print("PASS: non-root image, readiness, authenticated API and session revocation")


if __name__ == "__main__":
    main()
