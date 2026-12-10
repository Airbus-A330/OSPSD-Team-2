"""Optional, read-only provider navigation metadata for confirmed kickoff writes."""

import json
from collections.abc import Mapping
from urllib.parse import parse_qs, quote, urlsplit

import httpx

from app.provider_connections import ProviderConnection


def safe_resource_url(step: str, value: object) -> str | None:
    """Allow provider navigation URLs, never arbitrary schemes or credential URLs."""
    if not isinstance(value, str) or any(ord(char) < 33 for char in value):
        return None
    try:
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or url.username
            or url.password
            or url.port not in {None, 443}
        ):
            return None
        allowed = {
            "calendar": {"calendar.google.com", "www.google.com"},
            "issue_tracker": {"trello.com"},
            "storage": {"www.dropbox.com", "dropbox.com", "console.cloud.google.com"},
        }
        if url.hostname not in allowed.get(step, set()) or url.fragment:
            return None
        query = parse_qs(url.query)
        if step == "calendar":
            if not url.path.startswith("/calendar/event") or set(query) - {
                "eid",
                "ctz",
            }:
                return None
        elif step == "issue_tracker":
            if not url.path.startswith("/c/") or url.query:
                return None
        elif url.hostname == "console.cloud.google.com":
            if not url.path.startswith("/storage/browser/_details/") or url.query:
                return None
        elif set(query) - {"preview"}:
            return None
        return value
    except ValueError:
        return None


class ProviderResourceLinks:
    """Resolve links using the same owner/target snapshot that performed the write.

    Lookup is optional: failures must never change the confirmed write outcome.
    No sharing links, permission changes, temporary download URLs or retries.
    """

    def __init__(
        self,
        connections: Mapping[str, ProviderConnection],
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.connections = connections
        self.transport = transport

    def __call__(self, step: str, reference: str) -> str | None:
        if step == "storage" and "storage_team6" in self.connections:
            grant = self.connections["storage_team6"]
            if (
                "https://www.googleapis.com/auth/devstorage.read_write"
                not in grant.scopes.split()
            ):
                return None
            return safe_resource_url(
                step,
                "https://console.cloud.google.com/storage/browser/_details/"
                + quote(grant.account_id, safe="")
                + "/"
                + quote(reference.lstrip("/"), safe=""),
            )
        grant = self.connections[step]
        credential = json.loads(grant.credential)
        with httpx.Client(
            timeout=3, follow_redirects=False, trust_env=False, transport=self.transport
        ) as client:
            if step == "calendar":
                response = client.get(
                    "https://www.googleapis.com/calendar/v3/calendars/"
                    + quote(grant.account_id, safe="")
                    + "/events/"
                    + quote(reference, safe=""),
                    headers={"Authorization": "Bearer " + credential["token"]},
                    params={"fields": "id,htmlLink"},
                )
                field = "htmlLink"
            elif step == "issue_tracker":
                if credential["mode"] == "bearer":
                    authorization = "Bearer " + credential["access_token"]
                else:
                    key, token = (
                        quote(credential[k], safe="") for k in ("api_key", "token")
                    )
                    authorization = (
                        f'OAuth oauth_consumer_key="{key}", oauth_token="{token}"'
                    )
                response = client.get(
                    "https://api.trello.com/1/cards/" + quote(reference, safe=""),
                    headers={"Authorization": authorization},
                    params={"fields": "id,url"},
                )
                field = "url"
            else:
                response = client.post(
                    "https://api.dropboxapi.com/2/files/get_metadata",
                    headers={"Authorization": "Bearer " + credential["access_token"]},
                    json={"path": reference},
                )
                field = "preview_url"
            response.raise_for_status()
            data = response.json()
            # A mismatched resource never becomes a navigation target.
            if step == "storage":
                if reference not in {data.get("id"), data.get("path_lower")}:
                    return None
            elif data.get("id") != reference:
                return None
            return safe_resource_url(step, data.get(field))
