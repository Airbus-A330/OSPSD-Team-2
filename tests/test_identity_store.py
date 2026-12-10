"""Session persistence and revocation are independent of provider credentials."""

import sqlite3
import time
from unittest.mock import Mock

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.identity import IdentityStore, verify_google_identity
from app.identity_http import identity, router


def test_sessions_persist_expire_and_revoke(tmp_path):
    path = tmp_path / "identity.sqlite"
    store = IdentityStore(path)
    expiry = int(time.time()) + 60
    first = store.create_session("google-subject-a", expires_at=expiry)
    second = store.create_session("google-subject-a", expires_at=expiry)
    other = store.create_session("google-subject-b", expires_at=expiry)
    reopened = IdentityStore(path)
    owner = reopened.authenticate(first.token)
    assert owner is not None
    assert reopened.authenticate(second.token) == owner
    assert reopened.authenticate(other.token) != owner
    assert reopened.authenticate(first.token, now=expiry) is None
    assert reopened.authenticate("invalid") is None
    with sqlite3.connect(path) as connection:
        assert (
            first.token.encode()
            not in connection.execute("SELECT token_hash FROM sessions").fetchone()[0]
        )
    reopened.revoke(first.token)
    assert store.authenticate(first.token) is None
    assert store.authenticate(second.token) == owner
    recovered = reopened.create_session("google-subject-a", expires_at=expiry)
    assert reopened.authenticate(recovered.token) == owner
    assert reopened.authenticate(first.token) is None


def test_request_identity_requires_a_valid_unrevoked_session(tmp_path):
    store = IdentityStore(tmp_path / "identity.sqlite")
    session = store.create_session("subject", expires_at=int(time.time()) + 60)
    application = FastAPI()
    application.state.identity_store = store

    @application.get("/protected")
    def protected(owner: str = Depends(identity)) -> dict[str, str]:
        return {"owner": owner}

    with TestClient(application) as client:
        assert client.get("/protected").status_code == 401
        assert (
            client.get(
                "/protected", headers={"Authorization": "Bearer invalid"}
            ).status_code
            == 401
        )
        headers = {"Authorization": f"Bearer {session.token}"}
        assert client.get("/protected", headers=headers).json() == {
            "owner": store.authenticate(session.token)
        }
        store.revoke(session.token)
        assert client.get("/protected", headers=headers).status_code == 401


def test_google_sign_in_requires_verified_subject_and_audience(monkeypatch):
    verify = Mock(return_value={"sub": "stable-google-subject"})
    monkeypatch.setattr("app.identity.id_token.verify_oauth2_token", verify)
    assert (
        verify_google_identity("signed-token", "client-id") == "stable-google-subject"
    )
    assert verify.call_args.kwargs["audience"] == "client-id"
    verify.return_value = {}
    with pytest.raises(ValueError):
        verify_google_identity("signed-token", "client-id")


def test_sign_in_and_logout_revoke_session_across_restart(tmp_path, monkeypatch):
    database = tmp_path / "identity.sqlite"
    app = FastAPI()
    app.state.identity_store = IdentityStore(database)
    app.include_router(router)
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "client-id")
    monkeypatch.setattr(
        "app.identity_http.verify_google_identity",
        lambda credential, client_id: "verified-subject",
    )
    with TestClient(app) as client:
        response = client.post("/auth/google", json={"credential": "verified"})
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        token = response.json()["access_token"]
        assert IdentityStore(database).authenticate(token) is not None
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post("/auth/logout", headers=headers).status_code == 204
        assert client.post("/auth/logout", headers=headers).status_code == 401
        assert IdentityStore(database).authenticate(token) is None
