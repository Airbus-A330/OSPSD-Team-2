"""Read names for an owner's Trello destinations and selected calendar."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field, TypeAdapter

if TYPE_CHECKING:
    from app.provider_connections import ProviderConnection


class Destination(BaseModel):
    """Only the identifier and display name needed by the destination picker."""

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)


DestinationQuery = Literal["boards", "lists", "trello", "calendar"]


def read_destinations(
    query: DestinationQuery, grant: ProviderConnection, board: str | None = None
) -> list[Destination]:
    """Fetch read-only metadata using this owner's grant and fixed API origins."""
    credentials = json.loads(grant.credential)
    with httpx.Client(timeout=6, follow_redirects=False, trust_env=False) as client:
        if query == "calendar":
            calendar = quote(grant.account_id, safe="")
            response = client.get(
                f"https://www.googleapis.com/calendar/v3/calendars/{calendar}/events",
                headers={"Authorization": "Bearer " + credentials["token"]},
                params={"fields": "summary", "maxResults": 1},
            )
            response.raise_for_status()
            return [Destination(id=grant.account_id, name=response.json()["summary"])]

        if credentials["mode"] == "bearer":
            authorization = "Bearer " + credentials["access_token"]
        elif credentials["mode"] == "key_token":
            key = quote(credentials["api_key"], safe="")
            token = quote(credentials["token"], safe="")
            authorization = f'OAuth oauth_consumer_key="{key}", oauth_token="{token}"'
        else:
            raise ValueError("Unsupported Trello credentials")

        def trello(path: str, **params: str) -> httpx.Response:
            response = client.get(
                f"https://api.trello.com/1/{path}",
                headers={"Authorization": authorization},
                params={"fields": "name", **params},
            )
            return response.raise_for_status()

        if query == "trello":
            path = "lists/" + quote(grant.account_id, safe="")
            selected = Destination.model_validate(trello(path).json())
            parent = Destination.model_validate(trello(path + "/board").json())
            return [
                Destination(id=selected.id, name=f"{parent.name} / {selected.name}")
            ]
        if query == "boards":
            response = trello("members/me/boards", filter="open")
        else:
            if not board:
                raise ValueError("Choose a board")
            response = trello(f"boards/{quote(board, safe='')}/lists", filter="open")
        return TypeAdapter(list[Destination]).validate_json(response.content)
