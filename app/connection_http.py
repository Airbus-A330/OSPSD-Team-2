"""Authenticated registration and local disconnection of provider connections."""

import json
import os
import re
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictStr

from app.destination_names import Destination, DestinationQuery, read_destinations
from app.user_workflow import resolve_grant
from app.gcs_kickoff import can_use_bucket, google_storage_client
from app.identity_http import identity
from app.oauth_state import OAuthStateStore
from app.provision_team6 import bucket_connection
from app.provider_oauth import OAuthError, ProviderOAuth
from app.provider_connections import (
    ProviderConnection,
    ProviderConnectionStore,
    connection_requires_reconnect,
)

router = APIRouter(prefix="/connections")
Provider = Literal["calendar", "storage", "issue_tracker"]


def authorization_return_url() -> str:
    """Return the statically configured UI destination after OAuth callback."""
    value = os.getenv("PROVIDER_OAUTH_RETURN_URL", "").strip()
    if not value:
        return "/"
    parsed = urlsplit(value)
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (
            parsed.scheme != "https"
            and not (
                parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        )
    ):
        raise ValueError("Invalid provider return URL")
    return value


class ConnectionRegistration(BaseModel):
    """Credentials supplied to the server after an external authorization step."""

    model_config = ConfigDict(extra="forbid")
    account_id: StrictStr = Field(min_length=1, max_length=512, pattern=r"\S")
    scopes: StrictStr = Field(default="", max_length=4096)
    expires_at: int | None = None
    credentials: dict[str, SecretStr]


class TargetSelection(BaseModel):
    """A non-secret provider execution target."""

    model_config = ConfigDict(extra="forbid")
    target: StrictStr = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")


def _oauth_states(request: Request) -> OAuthStateStore:
    store = getattr(request.app.state, "oauth_states", None)
    if not isinstance(store, OAuthStateStore):
        raise HTTPException(
            status_code=503, detail="Provider authorization unavailable"
        )
    return store


@router.post("/{provider}/authorize")
@router.post("/{provider}/reconnect")
def authorize(
    provider: Provider, request: Request, owner: str = Depends(identity)
) -> dict[str, str]:
    """Start a provider authorization bound to the authenticated owner."""
    try:
        oauth = ProviderOAuth(provider)
        state, verifier = _oauth_states(request).create(owner, provider)
        return {"authorization_url": oauth.authorization_url(state, verifier)}
    except OAuthError:
        raise HTTPException(
            status_code=503, detail="Provider authorization unavailable"
        ) from None


class BucketSelection(BaseModel):
    """Existing Google Cloud Storage bucket the user wants to authorize."""

    model_config = ConfigDict(extra="forbid")
    bucket: StrictStr = Field(
        min_length=3, max_length=222, pattern=r"^[a-z0-9][a-z0-9._-]*[a-z0-9]$"
    )


@router.post("/team6/bucket/authorize")
def authorize_google_bucket(
    body: BucketSelection, request: Request, owner: str = Depends(identity)
) -> dict[str, str]:
    """Bind a bucket and the initiating owner to a single Google consent attempt."""
    try:
        oauth = ProviderOAuth("storage_team6")
        state, verifier = _oauth_states(request).create(
            owner,
            "storage_team6",
            bucket=body.bucket,
            revision=_store(request).connection_set(owner),
        )
        return {"authorization_url": oauth.authorization_url(state, verifier)}
    except OAuthError:
        raise HTTPException(503, "Google Cloud authorization is unavailable") from None


@router.get("/{provider}/callback")
def callback(
    provider: Provider,
    request: Request,
    state: str = "",
    code: str = "",
    error: str = "",
) -> RedirectResponse:
    """Consume provider state and persist credentials for its stored owner."""
    try:
        # Both Google scopes use the registered Google callback. Only a matching,
        # single-use stored state can choose a provider, bucket and application owner.
        kind = (
            "storage_team6"
            if provider == "calendar" and state.startswith("gcs.")
            else provider
        )
        attempt = _oauth_states(request).consume(state, kind)
        if error or not code or len(code) > 4096:
            raise ValueError("Authorization denied")
        oauth = ProviderOAuth(kind)
        values = oauth.exchange(state, attempt.verifier, code)
        expires_in = values.pop("_expires_in", None)
        expires_at = int(time.time()) + int(expires_in) if expires_in else None
        store = _store(request)
        if kind == "storage_team6":
            target = attempt.bucket
            with google_storage_client(values.get("token", "")) as client:
                if not can_use_bucket(client, target):
                    raise HTTPException(
                        403,
                        "Google could not confirm object read and create permissions on this bucket. Check its name and Google account, then connect again.",
                    )
        elif kind == "calendar":
            target = "primary"
        elif kind == "storage":
            target = values.pop("_account_id", "") or "dropbox"
        else:
            existing = store.get(attempt.owner, kind)
            target = existing.account_id if existing else ""
        store.connect(
            attempt.owner,
            kind,
            ProviderConnection(
                target,
                oauth.scopes,
                expires_at,
                json.dumps(values, separators=(",", ":")).encode(),
            ),
            expected_revision=attempt.revision or None,
        )
        return RedirectResponse(
            authorization_return_url(),
            status_code=303,
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )
    except httpx.HTTPError:
        raise HTTPException(
            502, "Google Cloud could not verify bucket access. Try connecting again."
        ) from None
    except (ValueError, OAuthError):
        raise HTTPException(
            status_code=400, detail="Provider authorization failed"
        ) from None


@router.get("/destinations/{kind}")
def destinations(
    kind: DestinationQuery,
    request: Request,
    board: str | None = Query(None, pattern=r"^[A-Za-z0-9_-]{1,128}$"),
    revision: str | None = Query(None, min_length=1, max_length=128),
    owner: str = Depends(identity),
) -> list[Destination]:
    """List Trello choices or read the selected destination for an exact proposal."""
    if kind == "lists" and not board:
        raise HTTPException(422, "Choose a Trello board.")
    selected = kind in {"calendar", "trello"}
    store = _store(request)
    if selected and (not revision or not store.permission(owner, revision)):
        raise HTTPException(409, "The proposal's destinations have changed.")
    try:
        grant = resolve_grant(
            store, owner, "calendar" if kind == "calendar" else "issue_tracker"
        )
    except LookupError:
        raise HTTPException(409, "Refresh the provider connection.") from None
    if selected and not grant.account_id:
        raise HTTPException(409, "Choose a destination first.")
    try:
        choices = read_destinations(kind, grant, board)
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        raise HTTPException(
            502, "Could not read the provider's destination names."
        ) from None
    if selected and revision and not store.permission(owner, revision):
        raise HTTPException(409, "The proposal's destinations have changed.")
    return choices


@router.patch("/{provider}/target")
def update_target(
    provider: Provider,
    body: TargetSelection,
    request: Request,
    owner: str = Depends(identity),
) -> dict[str, str]:
    """Select a target for an existing owned connection."""
    store = _store(request)
    if store.get(owner, provider) is None:
        raise HTTPException(status_code=404, detail="Connection unavailable")
    store.change_target(owner, provider, body.target)
    return {"status": "connected"}


def _store(request: Request) -> ProviderConnectionStore:
    store = getattr(request.app.state, "connection_store", None)
    if not isinstance(store, ProviderConnectionStore):
        raise HTTPException(status_code=503, detail="Connection store unavailable")
    return store


def _validate(provider: Provider, values: dict[str, str]) -> None:
    if provider == "calendar":
        required = {"refresh_token", "client_id", "client_secret"}
        allowed = required | {"token", "token_uri"}
        if (
            values.get("token_uri", "https://oauth2.googleapis.com/token")
            != "https://oauth2.googleapis.com/token"
        ):
            raise HTTPException(
                status_code=422, detail="Invalid connection credentials"
            )
    elif provider == "storage":
        required = {"refresh_token"}
        allowed = required
    elif values.get("mode") == "bearer":
        required = {"mode", "access_token"}
        allowed = required
    elif values.get("mode") == "key_token":
        required = {"mode", "api_key", "token"}
        allowed = required
    else:
        raise HTTPException(status_code=422, detail="Invalid connection credentials")
    if (
        not required <= values.keys()
        or not values.keys() <= allowed
        or any(not value.strip() for value in values.values())
    ):
        raise HTTPException(status_code=422, detail="Invalid connection credentials")


@router.put("/{provider}", status_code=status.HTTP_204_NO_CONTENT)
def connect(
    provider: Provider,
    body: ConnectionRegistration,
    request: Request,
    owner: str = Depends(identity),
) -> None:
    """Register or replace one owner's encrypted connection; never return secrets."""
    if not getattr(request.app.state, "allow_test_credential_registration", False):
        raise HTTPException(
            status_code=403, detail="Direct credential registration disabled"
        )
    if request.url.scheme != "https" and request.url.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise HTTPException(status_code=400, detail="HTTPS required")
    values = {
        name: value.get_secret_value() for name, value in body.credentials.items()
    }
    _validate(provider, values)
    if provider == "issue_tracker" and not re.fullmatch(
        r"[A-Za-z0-9_-]{1,128}", body.account_id
    ):
        raise HTTPException(status_code=422, detail="Invalid connection target")
    _store(request).connect(
        owner,
        provider,
        ProviderConnection(
            body.account_id,
            body.scopes,
            body.expires_at,
            json.dumps(values, separators=(",", ":")).encode(),
        ),
    )


class StorageSelection(BaseModel):
    """Document storage implementation for future kickoff proposals."""

    model_config = ConfigDict(extra="forbid")
    implementation: Literal["dropbox", "team6"]


@router.put("/storage/implementation", status_code=204)
def select_storage(
    body: StorageSelection, request: Request, owner: str = Depends(identity)
) -> None:
    """Switch the owner's document destination without disconnecting any account."""
    _store(request).select_storage(owner, team6=body.implementation == "team6")


@router.put("/team6/bucket", status_code=204)
def connect_team6_bucket(request: Request, owner: str = Depends(identity)) -> None:
    """Attach the API's configured bucket only to the operator-designated owner."""
    if owner != os.getenv("TEAM6_BUCKET_OWNER_ID", "").strip():
        raise HTTPException(
            403, "No Google Cloud bucket has been assigned to this account."
        )
    try:
        grant = bucket_connection(os.environ)
    except ValueError:
        raise HTTPException(
            503, "Google Cloud storage settings are incomplete or invalid."
        ) from None
    _store(request).connect(owner, "storage_team6", grant, replace=False)


@router.delete("/team6/bucket", status_code=204)
def disconnect_team6_bucket(request: Request, owner: str = Depends(identity)) -> None:
    """Unlink only the caller's bucket and invalidate its existing approvals."""
    _store(request).disconnect(owner, "storage_team6")


@router.get("")
def connection_status(
    request: Request, owner: str = Depends(identity), storage_options: bool = False
) -> dict[str, object]:
    """Return owner-scoped connection status without credential material."""
    store = _store(request)
    result: dict[str, object] = {}
    for provider in ("calendar", "storage", "issue_tracker"):
        connection = store.get(owner, provider)
        if connection is None:
            result[provider] = None
            continue
        reconnect = connection_requires_reconnect(provider, connection)
        needs_destination = (
            provider == "issue_tracker"
            and not connection.account_id.strip()
            and not reconnect
        )
        result[provider] = {
            "account_id": connection.account_id,
            "scopes": connection.scopes,
            "expires_at": connection.expires_at,
            "status": "needs_attention"
            if reconnect or needs_destination
            else "connected",
            "needs_reconnect": reconnect,
            **(
                {"needs_destination": needs_destination}
                if provider == "issue_tracker"
                else {}
            ),
        }
    response: dict[str, object] = {
        "connection_set_id": store.connection_set(owner),
        "providers": result,
    }
    if storage_options:
        grant = store.get(owner, "storage_team6")
        response["storage_options"] = {
            "selected": "team6" if store.uses_team6(owner) else "dropbox",
            "team6_bucket": grant.account_id
            if grant and grant.status == "connected"
            else None,
        }
    return response


@router.delete("/{provider}")
def disconnect(
    provider: Provider, request: Request, owner: str = Depends(identity)
) -> dict[str, str]:
    """Revoke supported provider access and always remove the local credential."""
    store = _store(request)
    connection = store.get(owner, provider)
    if connection is None:
        raise HTTPException(status_code=404, detail="Connection unavailable")
    remote_revocation = ProviderOAuth.revoke(provider, connection.credential)
    store.disconnect(owner, provider)
    return {"state": "disconnected", "remote_revocation": remote_revocation}
