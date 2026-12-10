"""Test the Google provider boundary with a controlled SDK client."""

import json
import logging
import socket
from typing import Any
from unittest.mock import Mock

import pytest
from google.auth.exceptions import TransportError
from googleapiclient.errors import HttpError  # type: ignore[import-untyped]
from httplib2 import HttpLib2Error, Response  # type: ignore[import-untyped]

from app.errors import (
    NotFoundError,
    PermissionDeniedError,
    ProviderFailureError,
    ProviderUnavailableError,
    ServiceError,
)
from app.google_calendar import GoogleCalendarProvider
from app.models import CreateEventRequest, Event, EventReplacement


@pytest.mark.parametrize(
    ("calendar_id", "event_id"),
    [("primary", "event123"), ("team@group.calendar.google.com", "Review_Event-002")],
)
def test_provider_queries_configured_calendar_and_returns_domain_event(
    calendar_id: str, event_id: str
) -> None:
    """Use the supplied identifiers and return only the public event fields."""
    client = Mock()
    request = client.events.return_value.get.return_value
    request.execute.return_value = {
        "id": event_id,
        "summary": "Team review",
        "start": {"dateTime": "2026-10-14T09:00:00.123+05:30"},
        "end": {"dateTime": "2026-10-14T10:00:00.123+05:30"},
        "etag": '"provider-only"',
        "organizer": {"email": "organizer@example.com"},
    }

    provider = GoogleCalendarProvider(client, calendar_id=calendar_id)
    assert client.mock_calls == []

    result = provider.get_event(event_id)

    client.events.return_value.get.assert_called_once_with(
        calendarId=calendar_id, eventId=event_id
    )
    request.execute.assert_called_once_with()
    assert isinstance(result, Event)
    assert result.model_dump() == {
        "id": event_id,
        "title": "Team review",
        "start": "2026-10-14T09:00:00.123+05:30",
        "end": "2026-10-14T10:00:00.123+05:30",
    }


def _google_http_error(status: str, reason: str | None) -> HttpError:
    """Build an HttpError with Google's structured error response shape."""
    detail: dict[str, Any] = {"code": int(status), "message": "provider-only detail"}
    if reason is not None:
        domain = (
            "usageLimits"
            if reason in {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded"}
            else "global"
        )
        detail["errors"] = [
            {"domain": domain, "reason": reason, "message": "provider-only detail"}
        ]
    return HttpError(
        Response({"status": status, "content-type": "application/json"}),
        json.dumps({"error": detail}).encode(),
    )


@pytest.mark.parametrize(
    ("status", "reason", "service_error"),
    [
        ("404", "notFound", NotFoundError),
        ("403", "forbidden", PermissionDeniedError),
        ("403", None, PermissionDeniedError),
        ("403", "rateLimitExceeded", ProviderUnavailableError),
        ("403", "userRateLimitExceeded", ProviderUnavailableError),
        ("403", "quotaExceeded", ProviderUnavailableError),
        ("429", "rateLimitExceeded", ProviderUnavailableError),
        ("400", None, ProviderFailureError),
        ("500", "backendError", ProviderUnavailableError),
    ],
)
def test_provider_translates_google_failure(
    status: str,
    reason: str | None,
    service_error: type[ServiceError],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Map Google HTTP failures to service errors at the provider boundary."""
    client = Mock()
    error = _google_http_error(status, reason)
    client.events.return_value.get.return_value.execute.side_effect = error
    provider = GoogleCalendarProvider(client, calendar_id="primary")

    with caplog.at_level(logging.WARNING), pytest.raises(service_error) as caught:
        provider.get_event("event123")

    assert isinstance(caught.value, ServiceError)
    assert not isinstance(caught.value, HttpError)
    assert "provider-only detail" not in str(caught.value)
    assert caught.value.__cause__ is None
    record = next(
        record for record in caplog.records if record.name == "team2_calendar.google"
    )
    assert record.__dict__["provider_operation"] == "get"
    assert record.__dict__["provider_status"] == int(status)
    assert "event123" not in record.getMessage()
    assert "provider-only detail" not in record.getMessage()


@pytest.mark.parametrize(
    "transport_error",
    [
        HttpLib2Error("provider-only detail"),
        TransportError("provider-only detail"),
        socket.timeout("provider-only detail"),
        ConnectionResetError("provider-only detail"),
    ],
    ids=["httplib2", "google_auth", "socket_timeout", "connection_reset"],
)
def test_provider_translates_transport_failure(
    transport_error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    """Map documented read transport failures to provider unavailability."""
    client = Mock()
    client.events.return_value.get.return_value.execute.side_effect = transport_error
    provider = GoogleCalendarProvider(client, calendar_id="primary")

    with (
        caplog.at_level(logging.WARNING),
        pytest.raises(ProviderUnavailableError) as caught,
    ):
        provider.get_event("event123")

    assert isinstance(caught.value, ServiceError)
    assert "provider-only detail" not in str(caught.value)
    assert caught.value.__cause__ is None
    record = next(
        record for record in caplog.records if record.name == "team2_calendar.google"
    )
    assert record.__dict__["provider_operation"] == "get"
    assert "event123" not in record.getMessage()
    assert "provider-only detail" not in record.getMessage()


def test_provider_does_not_return_untranslatable_google_data() -> None:
    """Translate unsupported all-day data into the shared provider failure."""
    client = Mock()
    client.events.return_value.get.return_value.execute.return_value = {
        "id": "all-day123",
        "summary": "All-day event",
        "start": {"date": "2026-10-14"},
        "end": {"date": "2026-10-15"},
    }
    provider = GoogleCalendarProvider(client, calendar_id="primary")

    with pytest.raises(ProviderFailureError) as caught:
        provider.get_event("all-day123")

    assert caught.value.__cause__ is None


def test_provider_creates_google_event_and_returns_domain_event() -> None:
    client = Mock()
    request = CreateEventRequest(
        title="Created review",
        start="2026-10-20T09:00:00-04:00",
        end="2026-10-20T10:00:00-04:00",
    )
    client.events.return_value.insert.return_value.execute.return_value = {
        "id": "created-123",
        "summary": request.title,
        "start": {"dateTime": request.start},
        "end": {"dateTime": request.end},
        "etag": '"provider-only"',
    }
    provider = GoogleCalendarProvider(client, calendar_id="team@example.com")

    result = provider.create_event(request)

    client.events.return_value.insert.assert_called_once_with(
        calendarId="team@example.com",
        body={
            "summary": request.title,
            "start": {"dateTime": request.start},
            "end": {"dateTime": request.end},
        },
    )
    client.events.return_value.insert.return_value.execute.assert_called_once_with()
    assert result == Event(id="created-123", **request.model_dump())


def test_provider_translates_malformed_create_response() -> None:
    client = Mock()
    client.events.return_value.insert.return_value.execute.return_value = {
        "id": "created-123"
    }
    provider = GoogleCalendarProvider(client, calendar_id="primary")
    event = CreateEventRequest(
        title="Created review",
        start="2026-10-20T09:00:00-04:00",
        end="2026-10-20T10:00:00-04:00",
    )

    with pytest.raises(ProviderFailureError) as caught:
        provider.create_event(event)

    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    ("status", "reason", "service_error"),
    [
        ("403", "forbidden", PermissionDeniedError),
        ("500", "backendError", ProviderFailureError),
    ],
)
def test_provider_translates_google_create_failure(
    status: str, reason: str, service_error: type[ServiceError]
) -> None:
    client = Mock()
    client.events.return_value.insert.return_value.execute.side_effect = (
        _google_http_error(status, reason)
    )
    provider = GoogleCalendarProvider(client, calendar_id="primary")
    event = CreateEventRequest(
        title="Created review",
        start="2026-10-20T09:00:00-04:00",
        end="2026-10-20T10:00:00-04:00",
    )

    with pytest.raises(service_error) as caught:
        provider.create_event(event)

    assert caught.value.__cause__ is None


@pytest.mark.parametrize(
    "transport_error",
    [
        HttpLib2Error("private detail"),
        TransportError("private detail"),
        socket.timeout("private detail"),
        ConnectionResetError("private detail"),
    ],
)
def test_provider_translates_create_transport_failure(
    transport_error: Exception,
) -> None:
    client = Mock()
    client.events.return_value.insert.return_value.execute.side_effect = transport_error
    event = CreateEventRequest(
        title="Created review",
        start="2026-10-20T09:00:00-04:00",
        end="2026-10-20T10:00:00-04:00",
    )

    with pytest.raises(ProviderFailureError) as caught:
        GoogleCalendarProvider(client, calendar_id="primary").create_event(event)

    assert "private detail" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_replace_uses_full_update_and_translates_result() -> None:
    client = Mock()
    client.events.return_value.get.return_value.execute.return_value = {
        "id": "opaque-id",
        "summary": "Original",
        "start": {"dateTime": "2026-10-20T09:00:00Z"},
        "end": {"dateTime": "2026-10-20T10:00:00Z"},
    }
    replacement = EventReplacement(
        title="New title", start="2026-10-20T10:00:00Z", end="2026-10-20T11:00:00Z"
    )
    request = client.events.return_value.update.return_value
    request.execute.return_value = {
        "id": "opaque-id",
        "summary": "New title",
        "start": {"dateTime": replacement.start},
        "end": {"dateTime": replacement.end},
        "etag": "hidden",
    }
    provider = GoogleCalendarProvider(client, calendar_id="team-calendar")
    assert provider.replace_event("opaque-id", replacement) == Event(
        id="opaque-id", **replacement.model_dump()
    )
    client.events.return_value.update.assert_called_once_with(
        calendarId="team-calendar",
        eventId="opaque-id",
        body={
            "summary": replacement.title,
            "start": {"dateTime": replacement.start},
            "end": {"dateTime": replacement.end},
        },
    )
    request.execute.assert_called_once_with()
    client.events.return_value.patch.assert_not_called()
    client.events.return_value.get.assert_called_once_with(
        calendarId="team-calendar", eventId="opaque-id"
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (_google_http_error("404", "notFound"), NotFoundError),
        (_google_http_error("403", "forbidden"), PermissionDeniedError),
        (_google_http_error("403", "rateLimitExceeded"), ProviderUnavailableError),
        (_google_http_error("500", "backendError"), ProviderFailureError),
        (TransportError("private detail"), ProviderFailureError),
        (HttpLib2Error("private detail"), ProviderFailureError),
        (socket.timeout("private detail"), ProviderFailureError),
        (ConnectionResetError("private detail"), ProviderFailureError),
    ],
)
def test_replace_translates_failures_without_retry(
    error: Exception,
    expected: type[ServiceError],
) -> None:
    client = Mock()
    client.events.return_value.get.return_value.execute.return_value = {
        "id": "event-id",
        "summary": "Original",
        "start": {"dateTime": "2026-10-20T09:00:00Z"},
        "end": {"dateTime": "2026-10-20T10:00:00Z"},
    }
    request = client.events.return_value.update.return_value
    request.execute.side_effect = error
    provider = GoogleCalendarProvider(client, calendar_id="primary")
    replacement = EventReplacement(
        title="New title", start="2026-10-20T10:00:00Z", end="2026-10-20T11:00:00Z"
    )
    with pytest.raises(expected) as caught:
        provider.replace_event("event-id", replacement)
    assert caught.value.__cause__ is None
    assert "private detail" not in str(caught.value)
    assert "provider-only detail" not in str(caught.value)
    request.execute.assert_called_once_with()


def test_replace_malformed_provider_result_is_provider_failure() -> None:
    client = Mock()
    client.events.return_value.get.return_value.execute.return_value = {
        "id": "event-id",
        "summary": "Original",
        "start": {"dateTime": "2026-10-20T09:00:00Z"},
        "end": {"dateTime": "2026-10-20T10:00:00Z"},
    }
    client.events.return_value.update.return_value.execute.return_value = {
        "id": "event-id"
    }
    provider = GoogleCalendarProvider(client, calendar_id="primary")
    replacement = EventReplacement(
        title="New title", start="2026-10-20T10:00:00Z", end="2026-10-20T11:00:00Z"
    )
    with pytest.raises(ProviderFailureError):
        provider.replace_event("event-id", replacement)
    client.events.return_value.update.return_value.execute.assert_called_once_with()
