"""Test the production trust policy and Calendar-only credential through HTTP."""

import json
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from google.auth import crypt, jwt
import pytest

from app import ci_identity as ci
from app.main import create_app
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from scripts.smoke_calendar import smoke_calendar
from tests.integration.test_shared_conformance import sdk as sdk

CALENDAR = "disposable@group.calendar.google.com"


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def assertion(signing_key, monkeypatch):
    public = signing_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    monkeypatch.setattr(ci, "github_keys", lambda: {"trusted": public})
    signer = crypt.RSASigner.from_string(
        signing_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )

    def sign(*, omit=None, header=None, **updates):
        now = int(time.time())
        claims = dict(
            iss=ci.ISSUER,
            aud=ci.AUDIENCE,
            iat=now,
            nbf=now,
            exp=now + 300,
            repository=ci.REPOSITORY,
            repository_id="1370672737",
            ref="refs/heads/hw3-ms3-submission",
            workflow_ref=(
                f"{ci.REPOSITORY}/.github/workflows/delivery.yml"
                "@refs/heads/hw3-ms3-submission"
            ),
            event_name="push",
            environment="production",
            jti="one-assertion",
            sha="a" * 40,
            run_id="123",
            run_attempt="1",
        )
        claims.update(updates)
        claims.pop(omit, None)
        return jwt.encode(signer, claims, key_id="trusted", header=header).decode()

    return sign


@pytest.mark.parametrize(
    "updates",
    [
        {"iss": "other"},
        {"aud": "other"},
        {"repository_id": "123"},
        {"repository": "someone/fork"},
        {"ref": "refs/heads/hw3-ms2-submission"},
        {"ref": "refs/heads/other"},
        {"workflow_ref": "untrusted workflow"},
        {"event_name": "pull_request"},
        {"environment": "disposable"},
        {"exp": 1},
        {"nbf": 2**32},
        {"iat": 2**32},
        {"run_attempt": "0"},
        {"run_id": "invalid"},
        {"sha": "short"},
        {"omit": "jti"},
        {"omit": "nbf"},
        {"header": {"alg": "HS256"}},
    ],
)
def test_untrusted_claims_are_rejected(assertion, updates):
    with pytest.raises(ValueError):
        ci.verified_run(assertion(**updates))


def test_bad_signature_rejected(assertion):
    token = assertion()
    header, payload, signature = token.split(".")
    with pytest.raises(ValueError):
        ci.verified_run(
            ".".join(
                [header, payload, ("A" if signature[0] != "A" else "B") + signature[1:]]
            )
        )


def test_real_routes_pin_calendar_and_preserve_user_session(
    tmp_path, monkeypatch, assertion, sdk
):
    monkeypatch.setenv("IDENTITY_DATABASE", str(tmp_path / "identity.db"))
    connections = ProviderConnectionStore(tmp_path / "provider.db", bytes(32))
    app = create_app(connections=connections)
    store = app.state.identity_store
    session = store.create_session(
        "dedicated-google-subject", expires_at=int(time.time()) + 3600
    )
    owner = store.authenticate(session.token)
    monkeypatch.setenv("MS2_SMOKE_USER_ID", owner)
    monkeypatch.setenv("MS2_SMOKE_CALENDAR_ID", CALENDAR)
    monkeypatch.delenv("MS2_SMOKE_OIDC_ENABLED", raising=False)
    monkeypatch.setattr("app.user_providers.build", lambda *a, **kw: sdk)
    with TestClient(app) as client:
        oidc = {"Authorization": "Bearer " + assertion()}
        endpoint = "/auth/ci/session"
        assert client.post(endpoint, headers=oidc).status_code == 404
        monkeypatch.setenv("MS2_SMOKE_OIDC_ENABLED", "1")
        assert client.post(endpoint, headers=oidc).status_code == 503
        connections.connect(
            owner,
            "calendar",
            ProviderConnection(
                "primary",
                "events",
                None,
                json.dumps(
                    {
                        "refresh_token": "fake",
                        "client_id": "test",
                        "client_secret": "test",
                        "token": "test",
                    }
                ).encode(),
            ),
        )
        monkeypatch.setenv("MS2_SMOKE_CALENDAR_ID", "primary")
        assert client.post(endpoint, headers=oidc).status_code == 503
        monkeypatch.setenv("MS2_SMOKE_CALENDAR_ID", CALENDAR)
        exchange = client.post(endpoint, headers=oidc)
        assert exchange.status_code == 200
        assert exchange.headers["cache-control"] == "no-store"
        token = exchange.json()["access_token"]
        assert store.authenticate(token) is None
        assert store.authenticate(session.token) == owner
        assert client.post(endpoint, headers=oidc).status_code == 403
        client.headers["Authorization"] = "Bearer " + token
        for method, path in [
            ("GET", "/connections"),
            ("POST", "/workflows/project-kickoff"),
            ("POST", "/auth/logout"),
            ("GET", "/events"),
            ("PATCH", "/events/one"),
        ]:
            assert client.request(method, path).status_code == 403
        assert (
            client.get("/events/one", headers={"X-Connection-Set": "other"}).status_code
            == 403
        )
        report = {}
        smoke_calendar(client, report, ready=True)
        assert report == {"cleanup": "confirmed", "smoke": "passed"}
        for method in ("insert", "get", "update", "delete"):
            assert {
                call.kwargs["calendarId"]
                for call in getattr(sdk.events.return_value, method).call_args_list
            } == {CALENDAR}
        monkeypatch.setenv("MS2_SMOKE_USER_ID", "f" * 32)
        assert client.get("/events/one").status_code == 401
        monkeypatch.setenv("MS2_SMOKE_USER_ID", owner)
        monkeypatch.setenv("MS2_SMOKE_CALENDAR_ID", "other@group.calendar.google.com")
        assert client.get("/events/one").status_code == 401
        monkeypatch.setenv("MS2_SMOKE_CALENDAR_ID", CALENDAR)
        assert client.delete(endpoint).status_code == 204
        assert client.get("/events/one").status_code == 401
        assert client.post(endpoint, headers=oidc).status_code == 403
        assert store.authenticate(session.token) == owner


def test_ci_session_expires_at_fifteen_minutes(tmp_path, monkeypatch):
    from app.identity import IdentityStore

    store = IdentityStore(tmp_path / "db")
    now = int(time.time())
    login = store.create_session("dedicated", expires_at=now + 3600)
    owner = store.authenticate(login.token)
    monkeypatch.setattr(time, "time", lambda: now)
    session = store.create_ci_session(
        owner, "test", "unique", now + 60, "12", "1", "f" * 40
    )
    assert session.expires_at == now + 900
    monkeypatch.setattr(time, "time", lambda: now + 899)
    assert store.valid_ci_session(session.token, owner, "test")
    monkeypatch.setattr(time, "time", lambda: now + 900)
    assert not store.valid_ci_session(session.token, owner, "test")
    assert store.authenticate(login.token) == owner
