"""Request limits reject work before state or provider effects."""

import logging
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.rate_limits import RequestLimits
from app.identity import IdentityStore
from app.main import create_app


def test_limits_reject_before_mutation_and_recover_after_window(caplog):
    now = [100.0]
    app = FastAPI()
    app.add_middleware(RequestLimits, clock=lambda: now[0])
    effects = []

    @app.post("/auth/google")
    def login():
        effects.append("login")
        return {"ok": True}

    @app.post("/approved/proposals/id/execute")
    def execute():
        effects.append("provider")
        return {"ok": True}

    headers = {"Authorization": "Bearer sensitive-token"}
    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        for _ in range(10):
            assert client.post("/auth/google", headers=headers).status_code == 200
        response = client.post("/auth/google", headers=headers)
        assert response.status_code == 429
        assert response.headers["retry-after"] == "60"
        for _ in range(30):
            assert (
                client.post(
                    "/approved/proposals/id/execute", headers=headers
                ).status_code
                == 200
            )
        assert (
            client.post("/approved/proposals/id/execute", headers=headers).status_code
            == 429
        )
        assert effects.count("login") == 10
        assert effects.count("provider") == 30
        assert "sensitive-token" not in caplog.text
        now[0] += 60
        assert client.post("/auth/google", headers=headers).status_code == 200


def test_login_limit_does_not_issue_an_extra_session(tmp_path, monkeypatch, caplog):
    database = tmp_path / "identities.sqlite"
    app = create_app()
    app.state.identity_store = IdentityStore(database)
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "test-client")
    monkeypatch.setattr(
        "app.identity_http.verify_google_identity", lambda *_: "subject"
    )
    with caplog.at_level(logging.WARNING), TestClient(app) as client:
        for _ in range(10):
            assert (
                client.post("/auth/google", json={"credential": "private"}).status_code
                == 200
            )
        assert (
            client.post("/auth/google", json={"credential": "private"}).status_code
            == 429
        )
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM sessions").fetchone() == (10,)
    assert "private" not in caplog.text
