"""HTTP adapter for Team 2 identity and provider-connection endpoints."""

from typing import Literal
from urllib.parse import quote, urlencode, urlsplit

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    TypeAdapter,
    ValidationError,
)

from app.destination_names import Destination, DestinationQuery
from interface.clients import (
    AccountView,
    ConnectionView,
    UsageView,
    validate_service_url,
)

PROVIDER_LABELS = {
    "calendar": "Calendar",
    "storage": "Dropbox",
    "issue_tracker": "Issue Tracker",
}


class _SessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: StrictStr
    token_type: StrictStr
    expires_at: StrictInt


class _ProviderStatus(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: StrictStr
    needs_reconnect: bool
    needs_destination: bool = False
    account_id: StrictStr = ""


class _StorageOptions(BaseModel):
    selected: Literal["dropbox", "team6"]
    team6_bucket: StrictStr | None


class _ConnectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_set_id: StrictStr
    providers: dict[str, _ProviderStatus | None]
    storage_options: _StorageOptions | None = None


class _AuthorizationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorization_url: StrictStr


class _UsageWindow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start: StrictStr
    end: StrictStr


class _DailySessions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: StrictStr
    sessions: StrictInt = Field(ge=0)


class _UsageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window: _UsageWindow
    sessions_over_time: list[_DailySessions]
    requests: StrictInt = Field(ge=0)
    approved_changes: StrictInt = Field(ge=0)
    approved_change_rate: float | None = Field(ge=0, le=1)
    active_users_last_5_minutes: StrictInt = Field(ge=0)


class HTTPAccountClient:
    """Keep one browser session's bearer token off rendered pages and URLs."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        validate_service_url(base_url, "INTERFACE_API_URL")
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self._token = token

    def session_token(self) -> str:
        """Return the in-memory bearer for same-session backend adapters."""
        return self._token

    async def sign_in(self, credential: str) -> AccountView:
        """Exchange a Google identity credential for an application session."""
        response = await self._request(
            "POST", "/auth/google", json={"credential": credential}, authenticated=False
        )
        session = _SessionResponse.model_validate(response.json())
        if session.token_type.lower() != "bearer" or not session.access_token:
            raise httpx.DecodingError(
                "Identity service returned an invalid session", request=response.request
            )
        self._token = session.access_token
        return await self.status()

    async def connection_set(self) -> str:
        """Get the current connection-set revision for proposal registration."""
        response = await self._request("GET", "/connections")
        return _ConnectionResponse.model_validate(response.json()).connection_set_id

    async def status(self) -> AccountView:
        """Read sanitized provider states for the authenticated user."""
        if not self._token:
            return AccountView(False, "Signed out")
        response = await self._request(
            "GET", "/connections?storage_options=true", allow_unauthorized=True
        )
        if response.status_code == 401:
            self._token = ""
            return AccountView(False, "Session expired")
        payload = _ConnectionResponse.model_validate(response.json())
        connections = []
        for provider, label in PROVIDER_LABELS.items():
            item = payload.providers.get(provider)
            if item is None:
                connections.append(
                    ConnectionView(provider, "disconnected", f"Connect {label}.")
                )
            elif (
                provider == "issue_tracker"
                and item.needs_destination
                and not item.needs_reconnect
            ):
                connections.append(
                    ConnectionView(
                        provider,
                        "needs_destination",
                        "Trello is connected. Choose a list for new cards.",
                    )
                )
            elif item.needs_reconnect or item.status != "connected":
                connections.append(
                    ConnectionView(
                        provider,
                        "attention",
                        f"Reconnect {label} before using it.",
                    )
                )
            else:
                connections.append(
                    ConnectionView(
                        provider,
                        "connected",
                        f"{label} is connected.",
                        item.account_id if provider == "issue_tracker" else "",
                        payload.connection_set_id
                        if provider == "issue_tracker"
                        else "",
                    )
                )
        options = payload.storage_options
        return AccountView(
            True,
            "Google account",
            tuple(connections),
            options.selected if options else None,
            options.team6_bucket if options else None,
        )

    async def usage(self) -> UsageView | None:
        """Read aggregate usage counts, or ``None`` when not signed in."""
        if not self._token:
            return None
        response = await self._request("GET", "/usage/summary", allow_unauthorized=True)
        if response.status_code == 401:
            return None
        try:
            payload = _UsageResponse.model_validate(response.json())
        except (ValueError, ValidationError):
            raise httpx.DecodingError(
                "Usage service returned an invalid response", request=response.request
            ) from None
        return UsageView(
            payload.window.start,
            payload.window.end,
            tuple((day.date, day.sessions) for day in payload.sessions_over_time),
            payload.requests,
            payload.approved_changes,
            payload.approved_change_rate,
            payload.active_users_last_5_minutes,
        )

    async def authorize(self, provider: str) -> str:
        """Start provider authorization and return its HTTPS destination."""
        self._require_provider(provider)
        response = await self._request(
            "POST", f"/connections/{quote(provider, safe='')}/authorize"
        )
        return self._authorization_url(response)

    async def authorize_bucket(self, bucket: str) -> str:
        """Request consent to access the user's chosen Google Cloud bucket."""
        response = await self._request(
            "POST", "/connections/team6/bucket/authorize", json={"bucket": bucket}
        )
        return self._authorization_url(response)

    @staticmethod
    def _authorization_url(response: httpx.Response) -> str:
        url = _AuthorizationResponse.model_validate(response.json()).authorization_url
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
        ):
            raise httpx.DecodingError(
                "Connection service returned an invalid authorization URL",
                request=response.request,
            )
        return url

    async def disconnect(self, provider: str) -> AccountView:
        """Disconnect only the authenticated user's selected provider."""
        self._require_provider(provider)
        await self._request("DELETE", f"/connections/{quote(provider, safe='')}")
        return await self.status()

    async def disconnect_bucket(self) -> AccountView:
        """Remove the signed-in user's bucket grant."""
        await self._request("DELETE", "/connections/team6/bucket")
        return await self.status()

    async def select_storage(self, implementation: str) -> AccountView:
        """Select document storage through the authenticated API."""
        await self._request(
            "PUT",
            "/connections/storage/implementation",
            json={"implementation": implementation},
        )
        return await self.status()

    async def destinations(
        self, kind: DestinationQuery, board: str | None, revision: str | None
    ) -> list[Destination]:
        """Read only names and IDs from the owner's connection API."""
        query = urlencode(
            {key: val for key, val in (("board", board), ("revision", revision)) if val}
        )
        response = await self._request(
            "GET", f"/connections/destinations/{kind}?{query}"
        )
        return TypeAdapter(list[Destination]).validate_json(response.content)

    async def update_target(self, provider: str, target: str) -> AccountView:
        """Select a non-secret destination for an owned provider connection."""
        self._require_provider(provider)
        await self._request(
            "PATCH",
            f"/connections/{quote(provider, safe='')}/target",
            json={"target": target},
        )
        return await self.status()

    async def logout(self) -> AccountView:
        """Revoke the application session and discard its bearer locally."""
        if self._token:
            try:
                await self._request("POST", "/auth/logout")
            finally:
                self._token = ""
        return AccountView(False, "Signed out")

    @staticmethod
    def _require_provider(provider: str) -> None:
        if provider not in PROVIDER_LABELS:
            raise ValueError("Unknown provider")

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, str] | None = None,
        authenticated: bool = True,
        allow_unauthorized: bool = False,
    ) -> httpx.Response:
        headers = (
            {"Authorization": f"Bearer {self._token}"}
            if authenticated and self._token
            else {}
        )
        async with httpx.AsyncClient(
            timeout=15,
            follow_redirects=False,
            transport=self.transport,
            trust_env=False,
        ) as client:
            response = await client.request(
                method, f"{self.base_url}{path}", json=json, headers=headers
            )
        if not (allow_unauthorized and response.status_code == 401):
            response.raise_for_status()
        return response
