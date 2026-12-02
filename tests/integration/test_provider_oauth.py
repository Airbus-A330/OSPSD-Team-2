"""Controlled provider onboarding through the authenticated HTTP boundary."""

import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.identity import IdentityStore
from app.main import create_app
from app.oauth_state import OAuthStateStore
from app.provider_connections import ProviderConnectionStore
from app.provider_oauth import OAuthError


@pytest.mark.parametrize("provider", ["calendar", "storage", "issue_tracker"])
def test_callback_uses_stored_owner_and_never_returns_credentials(
    tmp_path, monkeypatch, provider
):
    monkeypatch.setenv("PROVIDER_OAUTH_RETURN_URL", "https://ui.example/account")
    identities = IdentityStore(tmp_path / "identity.db")
    token_a = identities.create_session("a", expires_at=int(time.time()) + 100).token
    token_b = identities.create_session("b", expires_at=int(time.time()) + 100).token
    owner_a = identities.authenticate(token_a)
    owner_b = identities.authenticate(token_b)
    states = OAuthStateStore(tmp_path / "oauth.db", b"k" * 32)
    connections = ProviderConnectionStore(tmp_path / "connections.db", b"k" * 32)
    app = create_app(connections=connections, oauth_states=states)
    app.state.identity_store = identities

    class ControlledOAuth:
        scopes = "test-scope"

        def __init__(self, selected):
            assert selected == provider

        def authorization_url(self, state, verifier):
            return "https://provider.example/authorize?state=" + state

        def exchange(self, state, verifier, code):
            assert code == "short-lived-code"
            if provider == "issue_tracker":
                return {
                    "mode": "bearer",
                    "access_token": "private-access-token",
                    "refresh_token": "private-refresh-token",
                }
            return {"refresh_token": "private-refresh-token"}

    monkeypatch.setattr("app.connection_http.ProviderOAuth", ControlledOAuth)
    with TestClient(
        app, base_url="https://testserver", follow_redirects=False
    ) as client:
        assert client.post(f"/connections/{provider}/authorize").status_code == 401
        response = client.post(
            f"/connections/{provider}/authorize",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        state = parse_qs(urlsplit(response.json()["authorization_url"]).query)["state"][
            0
        ]
        wrong = client.get(
            f"/connections/{'storage' if provider != 'storage' else 'calendar'}/callback",
            params={"state": state, "code": "short-lived-code"},
        )
        assert wrong.status_code == 400
        response = client.get(
            f"/connections/{provider}/callback",
            params={"state": state, "code": "short-lived-code", "owner": owner_b},
        )
        assert response.status_code == 303
        assert response.headers["location"] == "https://ui.example/account"
        assert "private-refresh-token" not in response.text
        assert connections.get(owner_a, provider) is not None
        assert connections.get(owner_b, provider) is None
        assert (
            client.get(
                f"/connections/{provider}/callback",
                params={"state": state, "code": "short-lived-code"},
            ).status_code
            == 400
        )
        if provider == "issue_tracker":
            target = client.patch(
                f"/connections/{provider}/target",
                headers={"Authorization": f"Bearer {token_a}"},
                json={"target": "list-a"},
            )
            assert target.status_code == 200
        original = connections.get(owner_a, provider)
        assert original
        connections.mark_attention(owner_a, provider, expected=original)
        old_set = connections.connection_set(owner_a)
        response = client.post(
            f"/connections/{provider}/reconnect",
            headers={"Authorization": f"Bearer {token_a}"},
        )
        new_state = parse_qs(urlsplit(response.json()["authorization_url"]).query)[
            "state"
        ][0]
        response = client.get(
            f"/connections/{provider}/callback",
            params={"state": new_state, "code": "short-lived-code"},
        )
        assert response.status_code == 303
        assert connections.connection_set(owner_a) != old_set
        assert connections.get(owner_a, provider).status == "connected"
        if provider == "issue_tracker":
            assert connections.get(owner_a, provider).account_id == "list-a"
            status = client.get(
                "/connections", headers={"Authorization": f"Bearer {token_a}"}
            ).json()["providers"][provider]
            assert status["status"] == "connected"
            from app.user_providers import user_trello_issue_creator

            observed = []

            class Trello:
                def __init__(self, **kwargs):
                    observed.append(kwargs)

                def close(self):
                    pass

            monkeypatch.setattr("app.user_providers.TrelloIssueProvider", Trello)
            reconnected = connections.get(owner_a, provider)
            assert reconnected is not None
            with user_trello_issue_creator(reconnected):
                pass
            assert observed == [
                {"access_token": "private-access-token", "list_id": "list-a"}
            ]


def test_state_expiry_and_wrong_provider_are_rejected(tmp_path):
    store = OAuthStateStore(tmp_path / "oauth.db", b"k" * 32)
    state, _ = store.create("a", "calendar", now=100)
    with pytest.raises(ValueError):
        store.consume(state, "storage", now=101)
    with pytest.raises(ValueError):
        store.consume(state, "calendar", now=400)


@pytest.mark.parametrize(
    "case", ["unknown", "denied", "missing_code", "exchange_failure", "redirect"]
)
def test_callback_rejects_invalid_input_and_never_redirects_to_external_site(
    tmp_path, monkeypatch, case
):
    states = OAuthStateStore(tmp_path / "oauth.db", b"k" * 32)
    connections = ProviderConnectionStore(tmp_path / "connections.db", b"k" * 32)
    app = create_app(connections=connections, oauth_states=states)
    state, _ = states.create("owner", "calendar")

    class OAuth:
        scopes = "scope"

        def __init__(self, provider):
            pass

        def exchange(self, state, verifier, code):
            if case == "exchange_failure":
                raise OAuthError("private token")
            return {"refresh_token": "private-token"}

    monkeypatch.setattr("app.connection_http.ProviderOAuth", OAuth)
    params = {"state": "unknown" if case == "unknown" else state, "code": "code"}
    if case == "denied":
        params["error"] = "access_denied"
    if case == "missing_code":
        params.pop("code")
    if case == "redirect":
        params["return_to"] = "//evil.example"
    with TestClient(
        app, base_url="https://testserver", follow_redirects=False
    ) as client:
        response = client.get("/connections/calendar/callback", params=params)
    assert response.status_code == (303 if case == "redirect" else 400)
    assert response.headers.get("location", "/") == "/"
    assert "private" not in response.text
    assert (connections.get("owner", "calendar") is not None) == (case == "redirect")
