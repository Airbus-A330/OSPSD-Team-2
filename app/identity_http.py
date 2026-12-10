"""HTTP identity seam backed by independently validated bearer sessions."""

import os
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from google.auth.exceptions import GoogleAuthError
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.ci_identity import calendar_identity
from app.identity import IdentityStore, verify_google_identity

router = APIRouter(prefix="/auth")


class GoogleSignIn(BaseModel):
    """Google Identity Services credential sent directly to the server."""

    model_config = ConfigDict(extra="forbid")
    credential: SecretStr = Field(min_length=1, max_length=16384)


@router.post("/google")
def google_sign_in(
    body: GoogleSignIn, request: Request, response: Response
) -> dict[str, str | int]:
    """Exchange a verified Google identity for a revocable application session."""
    store = getattr(request.app.state, "identity_store", None)
    client_id = os.getenv("GOOGLE_SIGNIN_CLIENT_ID", "")
    if not isinstance(store, IdentityStore) or not client_id:
        raise HTTPException(status_code=503)
    try:
        subject = verify_google_identity(body.credential.get_secret_value(), client_id)
    except (ValueError, GoogleAuthError):
        raise HTTPException(status_code=401) from None
    session = store.create_session(subject, expires_at=int(time.time()) + 3600)
    response.headers["Cache-Control"] = "no-store"
    return {
        "access_token": session.token,
        "token_type": "bearer",
        "expires_at": session.expires_at,
    }


def identity_from_store(request: Request, store: object) -> str:
    """Resolve a request against the specified authoritative session store."""
    if not isinstance(store, IdentityStore):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    authorization = request.headers.get("authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    user_id = store.authenticate(token)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
    return user_id


def identity(request: Request) -> str:
    """Resolve a request to its server-side identity or reject it."""
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and token.startswith("ci."):
        return calendar_identity(request, token)
    return identity_from_store(
        request, getattr(request.app.state, "identity_store", None)
    )


@router.post("/logout", status_code=204)
def logout(request: Request, owner: str = Depends(identity)) -> Response:
    """Revoke the presented session; the same credential cannot be replayed."""
    del owner
    request.app.state.identity_store.revoke(
        request.headers["authorization"].partition(" ")[2]
    )
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
