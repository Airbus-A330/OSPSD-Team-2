"""Hosted credential setup and Team 2's HTTP-only Calendar extensions."""

import os
from collections.abc import Mapping
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow  # type: ignore[import-untyped]
from googleapiclient.discovery import Resource, build  # type: ignore[import-untyped]
from googleapiclient.errors import HttpError  # type: ignore[import-untyped]
from pydantic import ValidationError
from team2_calendar.google import (
    GOOGLE_CALENDAR_SCOPES as GOOGLE_CALENDAR_SCOPES,
    TRANSPORT_ERRORS,
    GoogleCalendarService,
    execute_google_event_get as execute_google_event_get,
    execute_google_event_insert as execute_google_event_insert,
    raise_google_http_error,
    raise_transport_failure,
    translate_google_event as translate_google_event,
    validated_operation_result,
)

from app.credential_store import load_hosted_credentials
from app.errors import InvalidInputError, ProviderFailureError
from app.models import CreateEventRequest, Event, EventPatch, EventReplacement
from app.telemetry.runtime import provider_span


def build_google_calendar_client() -> Resource:
    """Build an authenticated Google Calendar API client.

    Credential and token paths can be configured with the
    ``GOOGLE_CALENDAR_CREDENTIALS_FILE`` and ``GOOGLE_CALENDAR_TOKEN_FILE``
    environment variables. They default to ``credentials.json`` and
    ``token.json`` in the current working directory.

    Returns:
        An authenticated Google Calendar v3 client.

    Raises:
        ProviderUnavailableError: If refreshing saved authorization fails because
            the authentication provider cannot be reached.
    """
    credentials_path = Path(
        os.getenv("GOOGLE_CALENDAR_CREDENTIALS_FILE", "credentials.json")
    )
    token_path = Path(os.getenv("GOOGLE_CALENDAR_TOKEN_FILE", "token.json"))

    credentials: Credentials | None = None
    if os.getenv("GOOGLE_CALENDAR_NONINTERACTIVE") == "1":
        try:
            credentials = load_hosted_credentials(token_path, GOOGLE_CALENDAR_SCOPES)
        except TRANSPORT_ERRORS:
            raise_transport_failure(
                "refresh_credentials",
                "Google authorization refresh failed",
                retryable=True,
            )
    else:
        if token_path.exists():
            credentials = Credentials.from_authorized_user_file(
                str(token_path), GOOGLE_CALENDAR_SCOPES
            )

        if not credentials or not credentials.valid:
            if credentials and credentials.expired and credentials.refresh_token:
                try:
                    credentials.refresh(Request())
                except TRANSPORT_ERRORS:
                    raise_transport_failure(
                        "refresh_credentials",
                        "Google authorization refresh failed",
                        retryable=True,
                    )
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(credentials_path), GOOGLE_CALENDAR_SCOPES
                )
                try:
                    credentials = flow.run_local_server(port=0)
                except TRANSPORT_ERRORS:
                    raise_transport_failure(
                        "authorize_credentials",
                        "Google authorization request failed",
                        retryable=True,
                    )

            token_path.write_text(credentials.to_json(), encoding="utf-8")

    try:
        return build("calendar", "v3", credentials=credentials)
    except TRANSPORT_ERRORS:
        raise_transport_failure(
            "build_calendar_client",
            "Google Calendar client setup failed",
            retryable=True,
        )


class GoogleCalendarProvider(GoogleCalendarService):
    """Adapt shared CRUD to EventProvider and add the hosted list and patch methods."""

    _span = staticmethod(provider_span)
    get_event = GoogleCalendarService.get
    delete_event = GoogleCalendarService.delete

    def create_event(self, event: CreateEventRequest) -> Event:
        return self.create(event)

    def replace_event(self, event_id: str, replacement: EventReplacement) -> Event:
        return self.replace(event_id, replacement)

    def patch_event(self, event_id: str, changes: EventPatch) -> Event:
        """Check fresh existence, then send only supplied fields using patch.

        The preflight bypasses application caches. It is not atomic with the
        subsequent Google mutation, so concurrent external changes can race it.
        """
        current = self.get_event(event_id)
        if (changes.start is None) != (changes.end is None):
            # Application validation may have read cached state. Recheck the
            # resulting interval against this fresh preflight before writing.
            try:
                Event(
                    id=current.id,
                    title=current.title,
                    start=changes.start if changes.start is not None else current.start,
                    end=changes.end if changes.end is not None else current.end,
                )
            except ValidationError:
                raise InvalidInputError("Event end must be after start") from None
        body: dict[str, object] = {}
        if changes.title is not None:
            body["summary"] = changes.title
        if changes.start is not None:
            body["start"] = {"dateTime": changes.start}
        if changes.end is not None:
            body["end"] = {"dateTime": changes.end}
        try:
            result = (
                self._client.events()
                .patch(
                    calendarId=self._calendar_id,
                    eventId=event_id,
                    body=body,
                )
                .execute()
            )
        except HttpError as error:
            raise_google_http_error("patch", error)
        except TRANSPORT_ERRORS:
            raise_transport_failure("patch", "Google Calendar request failed")
        return validated_operation_result("patch", result, event_id=event_id)

    def list_events(self, limit: int) -> list[Event]:
        """Read one bounded page of titled, timed events as domain values.

        Recurrences are expanded. No page token or provider metadata escapes;
        unsupported event shapes and provider failures use service errors.
        """
        try:
            response = (
                self._client.events()
                .list(calendarId=self._calendar_id, maxResults=limit, singleEvents=True)
                .execute()
            )
        except HttpError as error:
            raise_google_http_error("list", error)
        except TRANSPORT_ERRORS:
            raise_transport_failure("list", "Google Calendar request failed")
        if not isinstance(response, Mapping):
            raise ProviderFailureError("Invalid Google Calendar list response")
        items = response.get("items", [])
        if not isinstance(items, list):
            raise ProviderFailureError("Invalid Google Calendar list items")
        return [validated_operation_result("list", item) for item in items[:limit]]
