"""Authenticated registration and local disconnection of provider connections."""

import json
import re
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictStr

from app.identity_http import identity
from app.provider_connections import (
    ProviderConnection,
    ProviderConnectionStore,
    connection_needs_attention,
)

router = APIRouter(prefix="/connections")
Provider = Literal["calendar", "storage", "issue_tracker"]


class ConnectionRegistration(BaseModel):
    """Credentials supplied to the server after an external authorization step."""

    model_config = ConfigDict(extra="forbid")
    account_id: StrictStr = Field(min_length=1, max_length=512, pattern=r"\S")
    scopes: StrictStr = Field(default="", max_length=4096)
    expires_at: int | None = None
    credentials: dict[str, SecretStr]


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


@router.get("")
def connection_status(
    request: Request, owner: str = Depends(identity)
) -> dict[str, object]:
    """Return owner-scoped connection status without credential material."""
    store = _store(request)
    result: dict[str, object] = {}
    for provider in ("calendar", "storage", "issue_tracker"):
        connection = store.get(owner, provider)
        result[provider] = (
            None
            if connection is None
            else {
                "account_id": connection.account_id,
                "scopes": connection.scopes,
                "expires_at": connection.expires_at,
                "status": "needs_attention"
                if connection_needs_attention(provider, connection)
                else "connected",
                "needs_reconnect": connection_needs_attention(provider, connection),
            }
        )
    return {"connection_set_id": store.connection_set(owner), "providers": result}


@router.delete("/{provider}")
def disconnect(
    provider: Provider, request: Request, owner: str = Depends(identity)
) -> dict[str, str]:
    """Remove the local credential; remote provider revocation is not claimed."""
    if not _store(request).disconnect(owner, provider):
        raise HTTPException(status_code=404, detail="Connection unavailable")
    return {"state": "disconnected", "remote_revocation": "not_attempted"}
