"""Exercise the standalone package against the Google SDK boundary."""

from datetime import datetime
from unittest.mock import Mock, patch

import pytest
from calendar_contract import CalendarError, ErrorCode, Event
from google.oauth2.credentials import Credentials
from googleapiclient.errors import HttpError  # type: ignore[import-untyped]
from httplib2 import Response  # type: ignore[import-untyped]
from team2_calendar import create_calendar_service


START = "2026-12-07T09:00:00-05:00"
END = "2026-12-11T17:00:00-05:00"


def test_factory_lists_timed_meetings_across_pages_and_closes_transport() -> None:
    sdk = Mock()
    credentials = Credentials(token="controlled")
    with patch("team2_calendar.google.build", return_value=sdk) as build:
        service = create_calendar_service(credentials, calendar_id="team-calendar")
    build.assert_called_once_with("calendar", "v3", credentials=credentials)

    events = [
        Event(
            id="first",
            title="First",
            start="2026-12-07T09:00:00-05:00",
            end="2026-12-07T10:00:00-05:00",
        ),
        Event(
            id="second",
            title="Second",
            start="2026-12-09T09:00:00-05:00",
            end="2026-12-09T10:00:00-05:00",
        ),
    ]

    def timed(item: Event) -> dict[str, object]:
        return {
            "id": item.id,
            "summary": item.title,
            "start": {"dateTime": item.start},
            "end": {"dateTime": item.end},
        }

    all_day = {
        "id": "holiday",
        "start": {"date": "2026-12-07"},
        "end": {"date": "2026-12-08"},
    }
    listing = sdk.events.return_value.list
    listing.return_value.execute.side_effect = [
        {"items": [all_day, timed(events[0])], "nextPageToken": "p2"},
        {"items": [], "nextPageToken": "p3"},
        {"items": [timed(events[1])]},
    ]

    assert (
        service.list_upcoming(
            datetime.fromisoformat(START), datetime.fromisoformat(END)
        )
        == events
    )
    params = dict(
        calendarId="team-calendar",
        timeMin=START,
        timeMax=END,
        singleEvents=True,
        orderBy="startTime",
    )
    assert [call.kwargs for call in listing.call_args_list] == [
        params,
        {**params, "pageToken": "p2"},
        {**params, "pageToken": "p3"},
    ]
    service.close()
    sdk.close.assert_called_once_with()


@pytest.mark.parametrize(
    "start, end", [(END, START), (START, START), ("2026-12-07", END)]
)
def test_invalid_window_rejected_before_read(start: str, end: str) -> None:
    sdk = Mock()
    with patch("team2_calendar.google.build", return_value=sdk):
        service = create_calendar_service(Credentials(token="controlled"))
    with pytest.raises(CalendarError) as failure:
        service.list_events_between(start, end)
    assert failure.value.code is ErrorCode.INVALID_INPUT
    sdk.events.assert_not_called()


@pytest.mark.parametrize(
    "second_page,code",
    [
        ({"items": "wrong shape"}, ErrorCode.PROVIDER_ERROR),
        ({"nextPageToken": "repeat"}, ErrorCode.PROVIDER_ERROR),
        (HttpError(Response({"status": "503"}), b"{}"), ErrorCode.PROVIDER_UNAVAILABLE),
    ],
)
def test_listing_failure_surfaces_shared_error(
    second_page: object, code: ErrorCode
) -> None:
    sdk = Mock()
    with patch("team2_calendar.google.build", return_value=sdk):
        service = create_calendar_service(Credentials(token="controlled"))
    listing = sdk.events.return_value.list
    listing.return_value.execute.side_effect = [
        {"nextPageToken": "repeat"},
        second_page,
    ]
    with pytest.raises(CalendarError) as failure:
        service.list_events_between(START, END)
    assert failure.value.code is code
    assert failure.value.retryable == (code is ErrorCode.PROVIDER_UNAVAILABLE)
    assert listing.call_args.kwargs["calendarId"] == "primary"
    assert listing.call_count == 2
