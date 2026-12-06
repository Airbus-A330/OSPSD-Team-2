"""Server-side provider authorization-code and refresh exchanges."""

import base64
import hashlib
import json
import os
import re
import time
from datetime import timezone
from urllib.parse import urlencode, urlsplit

import httpx
import requests
from google_auth_oauthlib.flow import Flow  # type: ignore[import-untyped]
from oauthlib.oauth2 import OAuth2Error  # type: ignore[import-untyped]

from app.gcs_kickoff import GCS_SCOPE
from app.google_calendar import GOOGLE_CALENDAR_SCOPES


class OAuthError(Exception):
    """A sanitized provider authorization or configuration failure."""


class ProviderOAuth:
    """Perform provider OAuth exchanges with application-owned client secrets."""

    def __init__(self, provider: str) -> None:
        self.provider = provider
        prefix = {
            "calendar": "GOOGLE_CALENDAR",
            "storage_team6": "GOOGLE_CALENDAR",
            "storage": "DROPBOX",
            "issue_tracker": "TRELLO_OAUTH",
        }[provider]
        self.client_id = os.getenv(
            prefix + ("_APP_KEY" if provider == "storage" else "_CLIENT_ID"), ""
        )
        self.client_secret = os.getenv(
            prefix + ("_APP_SECRET" if provider == "storage" else "_CLIENT_SECRET"), ""
        )
        self.redirect_uri = os.getenv(prefix + "_REDIRECT_URI", "")
        redirect = urlsplit(self.redirect_uri)
        if (
            not self.client_id
            or not self.client_secret
            or redirect.scheme != "https"
            or not redirect.netloc
            or redirect.username
            or redirect.password
            or redirect.fragment
            or redirect.query
        ):
            raise OAuthError("Provider authorization is not configured")
        if provider == "calendar":
            self.scopes = " ".join(GOOGLE_CALENDAR_SCOPES)
        elif provider == "storage_team6":
            self.scopes = GCS_SCOPE
        elif provider == "storage":
            self.scopes = "files.content.write files.metadata.read"
        else:
            self.scopes = os.getenv(
                "TRELLO_OAUTH_SCOPES",
                "read:member:trello read:board:trello write:card:trello offline_access",
            )
        if provider == "issue_tracker" and "offline_access" not in self.scopes.split():
            raise OAuthError("Provider authorization is not configured")

    def _google_flow(self, state: str, verifier: str) -> Flow:
        config = {
            "web": {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [self.redirect_uri],
            }
        }
        return Flow.from_client_config(
            config,
            scopes=self.scopes.split(),
            state=state,
            redirect_uri=self.redirect_uri,
            code_verifier=verifier,
        )

    def authorization_url(self, state: str, verifier: str) -> str:
        """Construct a provider authorization URL with a server-held verifier."""
        if self.provider in {"calendar", "storage_team6"}:
            url, _ = self._google_flow(state, verifier).authorization_url(
                access_type="offline",
                prompt="consent",
                code_challenge=base64.urlsafe_b64encode(
                    hashlib.sha256(verifier.encode()).digest()
                )
                .decode()
                .rstrip("="),
                code_challenge_method="S256",
            )
            return str(url)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .decode()
            .rstrip("=")
        )
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        if self.provider == "storage":
            params.update({"token_access_type": "offline"})
            base = "https://www.dropbox.com/oauth2/authorize"
        else:
            params.update(
                {
                    "scope": self.scopes,
                    "prompt": "consent",
                    "audience": "api.atlassian.com",
                }
            )
            base = "https://auth.atlassian.com/authorize"
        return base + "?" + urlencode(params)

    def exchange(self, state: str, verifier: str, code: str) -> dict[str, str]:
        """Exchange a short-lived authorization code without exposing tokens."""
        try:
            if self.provider in {"calendar", "storage_team6"}:
                flow = self._google_flow(state, verifier)
                flow.fetch_token(code=code)
                credentials = flow.credentials
                if not credentials.refresh_token:
                    raise OAuthError("Provider did not grant offline access")
                return {
                    "token": credentials.token or "",
                    "refresh_token": credentials.refresh_token,
                    "_expires_in": str(
                        max(
                            1,
                            int(
                                credentials.expiry.replace(
                                    tzinfo=timezone.utc
                                ).timestamp()
                                - time.time()
                            ),
                        )
                    )
                    if credentials.expiry
                    else "3600",
                }
            url = (
                "https://api.dropboxapi.com/oauth2/token"
                if self.provider == "storage"
                else "https://auth.atlassian.com/oauth/token"
            )
            payload = {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code_verifier": verifier,
            }
            with httpx.Client(
                timeout=10, follow_redirects=False, trust_env=False
            ) as client:
                response = (
                    client.post(url, data=payload)
                    if self.provider == "storage"
                    else client.post(url, json=payload)
                )
                response.raise_for_status()
                result = response.json()
            if not isinstance(result, dict):
                raise OAuthError("Provider authorization failed")
            refresh = result.get("refresh_token")
            access = result.get("access_token")
            if (
                not isinstance(refresh, str)
                or not refresh
                or not isinstance(access, str)
                or not access
            ):
                raise OAuthError("Provider did not grant offline access")
            expires = result.get("expires_in")
            if not isinstance(expires, int) or expires <= 0:
                raise OAuthError("Provider returned invalid expiration")
            if self.provider == "storage":
                account_id = result.get("account_id")
                return {
                    **(
                        {"_account_id": account_id}
                        if isinstance(account_id, str)
                        and re.fullmatch(r"dbid:[A-Za-z0-9_-]{8,120}", account_id)
                        else {}
                    ),
                    "refresh_token": refresh,
                    "access_token": access,
                    "_expires_in": str(expires),
                }
            return {
                "mode": "bearer",
                "access_token": access,
                "refresh_token": refresh,
                "_expires_in": str(expires),
            }
        except (
            httpx.HTTPError,
            requests.RequestException,
            OAuth2Error,
            ValueError,
            KeyError,
        ):
            raise OAuthError("Provider authorization failed") from None

    def refresh(self, refresh_token: str) -> tuple[dict[str, str], int]:
        """Refresh a user token using the relevant provider endpoint."""
        payload = {
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }
        try:
            with httpx.Client(
                timeout=10, follow_redirects=False, trust_env=False
            ) as client:
                urls = {
                    "calendar": "https://oauth2.googleapis.com/token",
                    "storage_team6": "https://oauth2.googleapis.com/token",
                    "storage": "https://api.dropboxapi.com/oauth2/token",
                    "issue_tracker": "https://auth.atlassian.com/oauth/token",
                }
                response = (
                    client.post(urls[self.provider], json=payload)
                    if self.provider == "issue_tracker"
                    else client.post(urls[self.provider], data=payload)
                )
                response.raise_for_status()
                result = response.json()
            if not isinstance(result, dict):
                raise OAuthError("Provider refresh failed")
            access, refresh, expires = (
                result.get("access_token"),
                result.get("refresh_token"),
                result.get("expires_in"),
            )
            if self.provider != "issue_tracker" and refresh is None:
                refresh = refresh_token
            if (
                not isinstance(access, str)
                or not access
                or not isinstance(refresh, str)
                or not refresh
                or not isinstance(expires, int)
                or expires <= 0
            ):
                raise OAuthError("Provider refresh failed")
            if self.provider in {"calendar", "storage_team6"}:
                return {"token": access, "refresh_token": refresh}, expires
            if self.provider == "storage":
                return {"access_token": access, "refresh_token": refresh}, expires
            return {
                "mode": "bearer",
                "access_token": access,
                "refresh_token": refresh,
            }, expires
        except (httpx.HTTPError, ValueError):
            raise OAuthError("Provider refresh failed") from None

    @staticmethod
    def revoke(provider: str, credential: bytes) -> str:
        """Revoke provider access when the provider exposes a supported endpoint.

        Local disconnection remains authoritative when a remote endpoint is
        unavailable. Trello's OAuth flow does not expose a compatible token
        revocation endpoint, so that provider is reported as unsupported.
        """
        if provider == "issue_tracker":
            return "not_supported"
        try:
            values = json.loads(credential)
            token = values.get(
                "refresh_token" if provider == "calendar" else "access_token"
            )
            if not isinstance(token, str) or not token:
                return "failed"
            with httpx.Client(
                timeout=10, follow_redirects=False, trust_env=False
            ) as client:
                if provider == "calendar":
                    response = client.post(
                        "https://oauth2.googleapis.com/revoke", data={"token": token}
                    )
                else:
                    response = client.post(
                        "https://api.dropboxapi.com/2/auth/token/revoke",
                        headers={"Authorization": f"Bearer {token}"},
                    )
                response.raise_for_status()
            return "revoked"
        except (httpx.HTTPError, ValueError, TypeError):
            return "failed"
