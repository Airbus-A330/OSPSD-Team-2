"""Google Calendar v3 implementation for the shared Calendar contract."""

import json
import logging
import ssl
from collections.abc import Mapping
from contextlib import AbstractContextManager, nullcontext
from datetime import datetime
from typing import Any, Never

from calendar_contract import CreateEvent, Event, ReplaceEvent
from calendar_contract.timestamps import validate_time_range
from google.auth.exceptions import TransportError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build  # type: ignore[import-untyped]
from googleapiclient.errors import HttpError  # type: ignore[import-untyped]
from httplib2 import HttpLib2Error  # type: ignore[import-untyped]
from pydantic import ValidationError

from .errors import (
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
    ProviderFailureError,
    ProviderUnavailableError,
    ServiceError,
)

GOOGLE_CALENDAR_SCOPES = ("https://www.googleapis.com/auth/calendar.events",)
TRANSPORT_ERRORS = (
    HttpLib2Error,
    TransportError,
    TimeoutError,
    ConnectionError,
    ssl.SSLError,
)
logger = logging.getLogger(__name__)

# Machine-readable Google error reasons that report a quota or rate limit
# rather than a permission failure. Google returns them with HTTP 403 (and
# rateLimitExceeded also with 429); see the Calendar API error guide.
_LIMIT_REASONS = frozenset(
    {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded"}
)


def translate_google_event(provider_event: Mapping[str, Any]) -> Event:
    """Translate a timed Google event without exposing its metadata.

    Args:
        provider_event: JSON response from the Google Calendar events API.

    Returns:
        The event's identifier, title, and unchanged dateTime strings.
    """
    return Event(
        id=provider_event["id"],
        title=provider_event.get("summary", ""),
        start=provider_event["start"]["dateTime"],
        end=provider_event["end"]["dateTime"],
    )


def _validated_google_event(value: object, *, event_id: str | None = None) -> Event:
    """Reject unsupported success data and never expose a cancelled resource."""
    if not isinstance(value, Mapping):
        raise ProviderFailureError("Invalid Google Calendar event response")
    if event_id is not None and value.get("id") != event_id:
        raise ProviderFailureError("Unexpected Google Calendar event identifier")
    if value.get("status") == "cancelled":
        if event_id is not None:
            raise NotFoundError("Google Calendar event is cancelled")
        raise ProviderFailureError("Unsupported cancelled Google Calendar event")
    try:
        event = translate_google_event(value)
    except (KeyError, TypeError, ValidationError):
        raise ProviderFailureError("Unsupported Google Calendar event data") from None
    if not event.id.strip():
        raise ProviderFailureError("Unexpected Google Calendar event identifier")
    return event


def execute_google_event_get(
    client: Any, *, calendar_id: str, event_id: str
) -> dict[str, object]:
    """Read one event using an already configured Google Calendar v3 client.

    Args:
        client: Authenticated client owned and configured by the caller. Uses
            Any because the SDK generates service methods dynamically.
        calendar_id: Google calendar identifier, or ``primary`` for the
            authenticated user's primary calendar. No default is selected here.
        event_id: Google event ID within that calendar, not an iCalendar UID.

    Returns:
        Raw Google event data for the translation boundary, not an HTTP response.

    Raises:
        googleapiclient.errors.HttpError: If Google rejects the request.
            Transport failures also propagate to the caller.
    """
    return client.events().get(calendarId=calendar_id, eventId=event_id).execute()


def execute_google_event_insert(
    client: Any, *, calendar_id: str, event: CreateEvent
) -> dict[str, object]:
    """Create one timed Google Calendar event using domain request values.

    Args:
        client: Authenticated client owned and configured by the caller.
        calendar_id: Google calendar identifier, or ``primary``.
        event: Provider-independent event creation request.

    Returns:
        Raw Google event data for translation inside this module.
    """
    body = {
        "summary": event.title,
        "start": {"dateTime": event.start},
        "end": {"dateTime": event.end},
    }
    return client.events().insert(calendarId=calendar_id, body=body).execute()


def _google_error_reasons(error: HttpError) -> set[str]:
    """Extract Google's machine-readable error reasons from a failure body.

    Args:
        error: The HTTP failure raised by the Google Calendar SDK.

    Returns:
        The ``reason`` values from the structured error response, or an
        empty set when the body has no structured reasons.
    """
    try:
        payload = json.loads(error.content)
    except (TypeError, ValueError):
        return set()
    if not isinstance(payload, dict):
        return set()
    detail = payload.get("error")
    if not isinstance(detail, dict):
        return set()
    entries = detail.get("errors")
    if not isinstance(entries, list):
        return set()
    reasons: set[str] = set()
    for entry in entries:
        if isinstance(entry, dict):
            reason = entry.get("reason")
            if isinstance(reason, str):
                reasons.add(reason)
    return reasons


def _translate_google_error(
    error: HttpError, *, retryable_read: bool = False, shared_write: bool = False
) -> ServiceError:
    """Translate a Google HTTP failure into the matching service error.

    Classification uses the response status and, for 403, Google's
    machine-readable error reasons: Google also returns 403 for quota and
    rate-limit failures, and those are provider failures, not permission
    failures. Human-readable messages never cross the provider boundary.

    Args:
        error: The HTTP failure raised by the Google Calendar SDK.

    Returns:
        The service error defined by the Level 5 contract for the failure.
    """
    if error.status_code == 404:
        return NotFoundError("Google Calendar reported that the event does not exist")
    if error.status_code == 403 and not (_google_error_reasons(error) & _LIMIT_REASONS):
        return PermissionDeniedError("Google Calendar denied access to the event")
    quota_rejected = error.status_code == 429 or (
        error.status_code == 403 and bool(_google_error_reasons(error) & _LIMIT_REASONS)
    )
    if ((retryable_read or shared_write) and quota_rejected) or (
        retryable_read and error.status_code >= 500
    ):
        return ProviderUnavailableError("Google Calendar is temporarily unavailable")
    return ProviderFailureError("Google Calendar request failed")


def raise_google_http_error(
    operation: str,
    error: HttpError,
    *,
    retryable_read: bool = False,
    shared_write: bool = False,
) -> Never:
    """Log safe Google HTTP context and raise its service-level translation."""
    logger.warning(
        "Google Calendar operation failed: operation=%s status=%s",
        operation,
        error.status_code,
        extra={
            "provider_operation": operation,
            "provider_status": error.status_code,
        },
    )
    raise _translate_google_error(
        error, retryable_read=retryable_read, shared_write=shared_write
    ) from None


def raise_transport_failure(
    operation: str, message: str, *, retryable: bool = False
) -> Never:
    """Log a transport category without exposing exception or request data."""
    logger.warning(
        "Google Calendar transport failed: operation=%s",
        operation,
        extra={"provider_operation": operation},
    )
    if retryable:
        raise ProviderUnavailableError(message) from None
    raise ProviderFailureError(message) from None


def validated_operation_result(
    operation: str, value: object, *, event_id: str | None = None
) -> Event:
    """Validate a Google success payload and log safe context on rejection."""
    try:
        return _validated_google_event(value, event_id=event_id)
    except (NotFoundError, ProviderFailureError):
        logger.warning(
            "Google Calendar response rejected: operation=%s",
            operation,
            extra={"provider_operation": operation},
        )
        raise


def validate_event_id(event_id: str) -> None:
    """Accept opaque identifiers while rejecting blank values before a Google call."""
    if not event_id.strip():
        raise InvalidInputError("Event ID must contain a non-whitespace character")


class GoogleCalendarService:
    """Shared CRUD operations and timed meeting discovery for one Google calendar."""

    # The hosted adapter supplies its existing tracing hook.
    @staticmethod
    def _span(operation: str) -> AbstractContextManager[None]:
        return nullcontext()

    def __init__(self, client: Resource, *, calendar_id: str) -> None:
        self._client = client
        self._calendar_id = calendar_id

    def close(self) -> None:
        """Release the transport created by the factory."""
        self._client.close()

    def delete(self, event_id: str) -> None:
        """Delete one event using Google events.delete, without retries.

        Args:
            event_id: Unchanged identifier within the configured calendar.

        Raises:
            NotFoundError: If Google reports a missing or already deleted event.
            PermissionDeniedError: If Google denies access.
            ProviderFailureError: If another Google or transport failure occurs.
                A lost response may leave the deletion outcome uncertain.
        """
        validate_event_id(event_id)
        with self._span("Delete"):
            try:
                self._client.events().delete(
                    calendarId=self._calendar_id, eventId=event_id
                ).execute()
            except HttpError as error:
                if error.status_code == 410 and "deleted" in _google_error_reasons(
                    error
                ):
                    logger.warning(
                        "Google Calendar operation failed: operation=delete status=%s",
                        error.status_code,
                        extra={
                            "provider_operation": "delete",
                            "provider_status": error.status_code,
                        },
                    )
                    raise NotFoundError(
                        "Google Calendar event is already deleted"
                    ) from None
                raise_google_http_error("delete", error, shared_write=True)
            except TRANSPORT_ERRORS:
                raise_transport_failure("delete", "Google Calendar request failed")

    def get(self, event_id: str) -> Event:
        """Retrieve a Google event and translate it into the domain model.

        Args:
            event_id: Identifier of the event to retrieve.

        Returns:
            The event in the service's public representation.

        Raises:
            NotFoundError: If Google reports that the event does not exist.
            PermissionDeniedError: If Google denies access to the event.
            ProviderUnavailableError: If a quota, rate-limit, server, or
                transport failure temporarily prevents retrieval.
            ProviderFailureError: If Google rejects the request for another
                reason or returns unsupported event data.
        """
        validate_event_id(event_id)
        with self._span("Get"):
            try:
                provider_event = execute_google_event_get(
                    self._client,
                    calendar_id=self._calendar_id,
                    event_id=event_id,
                )
            except HttpError as error:
                raise_google_http_error("get", error, retryable_read=True)
            except TRANSPORT_ERRORS:
                raise_transport_failure(
                    "get", "Google Calendar request failed", retryable=True
                )
            return validated_operation_result("get", provider_event, event_id=event_id)

    def create(self, request: CreateEvent) -> Event:
        """Create a Google event and return its translated domain representation.

        Args:
            request: Provider-independent event creation request.

        Returns:
            The created event with its Google-generated identifier.

        Raises:
            PermissionDeniedError: If Google denies the event creation.
            ProviderFailureError: If another Google or transport failure occurs.
        """
        with self._span("Create"):
            try:
                provider_event = execute_google_event_insert(
                    self._client,
                    calendar_id=self._calendar_id,
                    event=request,
                )
            except HttpError as error:
                raise_google_http_error("insert", error, shared_write=True)
            except TRANSPORT_ERRORS:
                raise_transport_failure("insert", "Google Calendar request failed")
            return validated_operation_result("insert", provider_event)

    def replace(self, event_id: str, request: ReplaceEvent) -> Event:
        """Fully update an event using Google events.update, without retries.

        Google HTTP/transport failures use the existing service error mapping.
        A fresh read rejects missing/cancelled events before mutation. This is
        not atomic with the write; concurrent external changes remain possible.
        A lost response can leave the write outcome unknown to the caller.
        """
        self.get(event_id)
        with self._span("Replace"):
            try:
                provider_event = (
                    self._client.events()
                    .update(
                        calendarId=self._calendar_id,
                        eventId=event_id,
                        body={
                            "summary": request.title,
                            "start": {"dateTime": request.start},
                            "end": {"dateTime": request.end},
                        },
                    )
                    .execute()
                )
            except HttpError as error:
                raise_google_http_error("update", error, shared_write=True)
            except TRANSPORT_ERRORS:
                raise_transport_failure("update", "Google Calendar request failed")
            return validated_operation_result(
                "update", provider_event, event_id=event_id
            )

    def list_upcoming(self, start: datetime, end: datetime) -> list[Event]:
        """List meetings in a timezone-aware window using Meeting Prep's interface."""
        return self.list_events_between(start.isoformat(), end.isoformat())

    def list_events_between(self, start: str, end: str) -> list[Event]:
        """List timed events overlapping the RFC 3339 window in start order.

        The Google API expands recurring events and orders the entire paged
        result. Date-only events cannot be represented by the shared Event.
        """
        try:
            validate_time_range(start, end)
        except ValueError as error:
            raise InvalidInputError(str(error)) from None

        params = dict(calendarId=self._calendar_id, timeMin=start, timeMax=end)
        events: list[Event] = []
        seen_tokens: set[str] = set()
        while True:
            try:
                page = (
                    self._client.events()
                    .list(**params, singleEvents=True, orderBy="startTime")
                    .execute()
                )
            except HttpError as error:
                raise_google_http_error("list", error, retryable_read=True)
            except TRANSPORT_ERRORS:
                raise_transport_failure(
                    "list", "Google Calendar request failed", retryable=True
                )
            if not isinstance(page, Mapping) or not isinstance(
                page.get("items", []), list
            ):
                raise ProviderFailureError("Invalid Google Calendar list response")
            for item in page.get("items", []):
                if _is_all_day(item):
                    continue
                events.append(validated_operation_result("list", item))
            token = page.get("nextPageToken")
            if token is None:
                return events
            if not isinstance(token, str) or not token or token in seen_tokens:
                raise ProviderFailureError("Invalid Google Calendar page token")
            params["pageToken"] = token
            seen_tokens.add(token)


def _is_all_day(item: object) -> bool:
    if not isinstance(item, Mapping):
        return False
    for field in ("start", "end"):
        boundary = item.get(field)
        if (
            not isinstance(boundary, Mapping)
            or "date" not in boundary
            or "dateTime" in boundary
        ):
            return False
    return True


def create_calendar_service(
    credentials: Credentials, calendar_id: str = "primary"
) -> GoogleCalendarService:
    """Build a service using the caller's authorized Google credentials."""
    if not calendar_id.strip():
        raise InvalidInputError("Calendar ID must contain a non-whitespace character")
    try:
        client = build("calendar", "v3", credentials=credentials)
    except TRANSPORT_ERRORS:
        raise_transport_failure(
            "build_calendar_client",
            "Google Calendar client setup failed",
            retryable=True,
        )
    return GoogleCalendarService(client, calendar_id=calendar_id)
