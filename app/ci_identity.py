"""Restricted Calendar sessions issued to the production MS2 Delivery workflow."""

import base64
from dataclasses import dataclass
import os
import re
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter, HTTPException, Request, Response
from google.auth import jwt
import httpx

from app.identity import IdentityStore
from app.provider_connections import ProviderConnectionStore

ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "ospsd-team-2:ms2:delivery:production"
REPOSITORY = "Airbus-A330/OSPSD-Team-2"
REF = "refs/heads/hw3-ms2-submission"
router = APIRouter(prefix="/auth/ci")


@dataclass(frozen=True)
class DeliveryRun:
    jti: str
    expires: int
    run_id: str
    attempt: str
    sha: str


def github_keys() -> dict[str, bytes]:
    """Read RSA signing keys only from GitHub's fixed HTTPS endpoint."""
    with httpx.Client(timeout=5, trust_env=False) as client:
        response = client.get(ISSUER + "/.well-known/jwks")
        response.raise_for_status()
    keys = {}
    for key in response.json()["keys"]:
        if (key.get("kty"), key.get("use"), key.get("alg")) != ("RSA", "sig", "RS256"):
            continue
        e, n = (
            int.from_bytes(base64.urlsafe_b64decode(key[field] + "==="), "big")
            for field in ("e", "n")
        )
        keys[key["kid"]] = (
            rsa.RSAPublicNumbers(e, n)
            .public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
    return keys


def verified_run(token: str) -> DeliveryRun:
    """Authenticate the signature, time window, workflow and protected environment."""
    if not token or len(token) > 16384:
        raise ValueError("Invalid credential")
    header = jwt.decode_header(token)
    if (
        not isinstance(header, dict)
        or header.get("alg") != "RS256"
        or not isinstance(header.get("kid"), str)
        or not header["kid"]
    ):
        raise ValueError("Invalid signing key")
    claims = jwt.decode(token, certs=github_keys(), audience=AUDIENCE)
    expected = {
        "iss": ISSUER,
        "repository_id": "1370672737",
        "repository": REPOSITORY,
        "ref": REF,
        "environment": "production",
        "workflow_ref": f"{REPOSITORY}/.github/workflows/delivery.yml@{REF}",
    }
    if any(claims.get(key) != value for key, value in expected.items()) or claims.get(
        "event_name"
    ) not in ("push", "workflow_dispatch"):
        raise ValueError("Untrusted workflow")
    if (
        not all(type(claims.get(key)) is int for key in ("iat", "nbf", "exp"))
        or not max(claims["iat"], claims["nbf"]) <= time.time() < claims["exp"]
    ):
        raise ValueError("Invalid lifetime")
    for key, pattern in (
        ("jti", r"[A-Za-z0-9_-]{1,128}"),
        ("run_id", r"[1-9][0-9]{0,19}"),
        ("run_attempt", r"[1-9][0-9]{0,9}"),
        ("sha", r"[a-f0-9]{40}"),
    ):
        if not isinstance(claims.get(key), str) or not re.fullmatch(
            pattern, claims[key]
        ):
            raise ValueError("Invalid run identity")
    return DeliveryRun(
        claims["jti"],
        claims["exp"],
        claims["run_id"],
        claims["run_attempt"],
        claims["sha"],
    )


def binding() -> tuple[str, str]:
    """Resolve the operator-selected account and secondary Google Calendar."""
    if os.getenv("MS2_SMOKE_OIDC_ENABLED") != "1":
        raise HTTPException(404)
    owner = os.getenv("MS2_SMOKE_USER_ID", "")
    calendar = os.getenv("MS2_SMOKE_CALENDAR_ID", "")
    if not re.fullmatch(r"[a-f0-9]{32}", owner) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,160}@group\.calendar\.google\.com", calendar
    ):
        raise HTTPException(503, "Dedicated smoke identity or calendar unavailable")
    return owner, calendar


def bearer(request: Request) -> str:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401)
    return token


@router.post("/session")
def exchange(request: Request, response: Response) -> dict[str, str | int]:
    """Exchange a verified GitHub run credential exactly once."""
    owner, calendar = binding()
    try:
        run = verified_run(bearer(request))
    except httpx.HTTPError:
        raise HTTPException(503, "GitHub signing keys unavailable") from None
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise HTTPException(401, "Untrusted Delivery credential") from None
    store = getattr(request.app.state, "identity_store", None)
    connections = getattr(request.app.state, "connection_store", None)
    if not isinstance(store, IdentityStore) or not isinstance(
        connections, ProviderConnectionStore
    ):
        raise HTTPException(503)
    connection = connections.get(owner, "calendar")
    if connection is None or connection.status != "connected":
        raise HTTPException(503, "Dedicated Calendar connection unavailable")
    session = store.create_ci_session(
        owner, calendar, run.jti, run.expires, run.run_id, run.attempt, run.sha
    )
    if session is None:
        raise HTTPException(403, "Credential already exchanged or identity unavailable")
    response.headers["Cache-Control"] = "no-store"
    return {
        "access_token": session.token,
        "expires_at": session.expires_at,
        "token_type": "bearer",
    }


@router.delete("/session", status_code=204)
def revoke(request: Request) -> Response:
    token = bearer(request)
    store = getattr(request.app.state, "identity_store", None)
    if (
        not isinstance(store, IdentityStore)
        or not token.startswith("ci.")
        or len(token) > 128
    ):
        raise HTTPException(401)
    store.revoke_ci_session(token)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


def calendar_identity(request: Request, token: str) -> str:
    """Allow the isolated CI credential only on the four CRUD smoke routes."""
    owner, calendar = binding()
    route = request.scope["route"]
    if (
        route.name not in {"create_event", "get_event", "replace_event", "delete_event"}
        or "x-connection-set" in request.headers
    ):
        raise HTTPException(403)
    store = getattr(request.app.state, "identity_store", None)
    if not isinstance(store, IdentityStore) or not store.valid_ci_session(
        token, owner, calendar
    ):
        raise HTTPException(401)
    request.state.ci_calendar_id = calendar
    return owner
