"""Provider authorization settings and exchanges use controlled HTTP."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from app.provider_oauth import ProviderOAuth


@pytest.mark.parametrize(
    "provider,prefix",
    [
        ("calendar", "GOOGLE_CALENDAR"),
        ("storage", "DROPBOX"),
        ("issue_tracker", "TRELLO_OAUTH"),
    ],
)
def test_authorization_url_uses_fixed_https_callback_and_pkce(
    monkeypatch, provider, prefix
):
    monkeypatch.setenv(
        prefix + ("_APP_KEY" if provider == "storage" else "_CLIENT_ID"), "test-client"
    )
    monkeypatch.setenv(
        prefix + ("_APP_SECRET" if provider == "storage" else "_CLIENT_SECRET"),
        "test-secret",
    )
    monkeypatch.setenv(
        prefix + "_REDIRECT_URI",
        "https://app.example/connections/" + provider + "/callback",
    )
    url = ProviderOAuth(provider).authorization_url("test-state", "v" * 64)
    query = parse_qs(urlsplit(url).query)
    assert query["state"] == ["test-state"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"] == [
        base64.urlsafe_b64encode(hashlib.sha256(("v" * 64).encode()).digest())
        .decode()
        .rstrip("=")
    ]
    assert "test-secret" not in url
    if provider == "issue_tracker":
        assert "offline_access" in query["scope"][0]


def test_trello_refresh_returns_rotated_tokens(monkeypatch):
    monkeypatch.setenv("TRELLO_OAUTH_CLIENT_ID", "client")
    monkeypatch.setenv("TRELLO_OAUTH_CLIENT_SECRET", "secret")
    monkeypatch.setenv("TRELLO_OAUTH_REDIRECT_URI", "https://app.example/callback")

    def send(request):
        assert b'"refresh_token":"old"' in request.content
        return httpx.Response(
            200,
            json={
                "access_token": "new-access",
                "refresh_token": "new-refresh",
                "expires_in": 3600,
            },
        )

    original = httpx.Client
    monkeypatch.setattr(
        "app.provider_oauth.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(send), **kwargs),
    )
    values, expiry = ProviderOAuth("issue_tracker").refresh("old")
    assert values == {
        "mode": "bearer",
        "access_token": "new-access",
        "refresh_token": "new-refresh",
    }
    assert expiry == 3600


@pytest.mark.parametrize(
    "provider,prefix", [("calendar", "GOOGLE_CALENDAR"), ("storage", "DROPBOX")]
)
def test_refresh_uses_provider_endpoint_and_preserves_refresh_token(
    monkeypatch, provider, prefix
):
    monkeypatch.setenv(
        prefix + ("_APP_KEY" if provider == "storage" else "_CLIENT_ID"), "client"
    )
    monkeypatch.setenv(
        prefix + ("_APP_SECRET" if provider == "storage" else "_CLIENT_SECRET"),
        "secret",
    )
    monkeypatch.setenv(prefix + "_REDIRECT_URI", "https://app.example/callback")

    def send(request):
        assert b"refresh_token=old" in request.content
        return httpx.Response(200, json={"access_token": "new", "expires_in": 3600})

    original = httpx.Client
    monkeypatch.setattr(
        "app.provider_oauth.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(send), **kwargs),
    )
    values, duration = ProviderOAuth(provider).refresh("old")
    assert values["refresh_token"] == "old"
    assert values["token" if provider == "calendar" else "access_token"] == "new"
    assert duration == 3600


@pytest.mark.parametrize(
    "provider,credential,expected_url",
    [
        (
            "calendar",
            b'{"refresh_token":"calendar-refresh"}',
            "https://oauth2.googleapis.com/revoke",
        ),
        (
            "storage",
            b'{"access_token":"dropbox-access"}',
            "https://api.dropboxapi.com/2/auth/token/revoke",
        ),
    ],
)
def test_revoke_uses_supported_provider_endpoint(
    monkeypatch, provider, credential, expected_url
):
    requests = []

    def send(request):
        requests.append(request)
        return httpx.Response(200)

    original = httpx.Client
    monkeypatch.setattr(
        "app.provider_oauth.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(send), **kwargs),
    )

    assert ProviderOAuth.revoke(provider, credential) == "revoked"
    assert requests[0].url == expected_url
    if provider == "calendar":
        assert requests[0].content == b"token=calendar-refresh"
    else:
        assert requests[0].headers["Authorization"] == "Bearer dropbox-access"


def test_revoke_failure_is_sanitized_and_trello_is_explicitly_unsupported(
    monkeypatch,
):
    def fail(request):
        raise httpx.ConnectError("private provider detail", request=request)

    original = httpx.Client
    monkeypatch.setattr(
        "app.provider_oauth.httpx.Client",
        lambda **kwargs: original(transport=httpx.MockTransport(fail), **kwargs),
    )

    assert ProviderOAuth.revoke("calendar", b'{"refresh_token":"secret"}') == "failed"
    assert ProviderOAuth.revoke("issue_tracker", b'{"access_token":"secret"}') == (
        "not_supported"
    )
