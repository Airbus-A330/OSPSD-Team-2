"""Native wall-clock entry keeps the reviewed API times explicit and unambiguous."""

import pytest

from interface.tests.support import FORM, Inputs
from interface.tests.test_web import client_for, post
from interface.time_inputs import TimeInputError, local_event_times


@pytest.mark.parametrize(
    "start,end,zone,expected_start,expected_end",
    [
        (
            "2030-01-15T10:00",
            "2030-01-15T11:00",
            "America/New_York",
            "2030-01-15T10:00:00-05:00",
            "2030-01-15T11:00:00-05:00",
        ),
        (
            "2030-07-15T10:00",
            "2030-07-15T11:00",
            "America/New_York",
            "2030-07-15T10:00:00-04:00",
            "2030-07-15T11:00:00-04:00",
        ),
        (
            "2030-03-10T01:30",
            "2030-03-10T03:30",
            "America/New_York",
            "2030-03-10T01:30:00-05:00",
            "2030-03-10T03:30:00-04:00",
        ),
        (
            "2030-01-15T23:30",
            "2030-01-16T00:30",
            "Asia/Kolkata",
            "2030-01-15T23:30:00+05:30",
            "2030-01-16T00:30:00+05:30",
        ),
    ],
)
def test_date_specific_offsets(start, end, zone, expected_start, expected_end):
    assert local_event_times(
        {"start_local": start, "end_local": end, "timezone": zone}
    ) == {"start": expected_start, "end": expected_end}


@pytest.mark.parametrize(
    "changes,message",
    [
        ({"start_local": "2030-03-10T02:30"}, "does not exist"),
        ({"start_local": "2030-11-03T01:30"}, "occurs twice"),
        ({"timezone": ""}, "valid time zone"),
        ({"timezone": "No/Such_Zone"}, "valid time zone"),
        ({"start_local": "2030-01-15"}, "valid start"),
        ({"start_local": "2030-01-15T10:00Z"}, "valid start"),
        (
            {"start_local": "0001-01-01T00:00", "timezone": "Asia/Shanghai"},
            "supported range",
        ),
        ({"end_local": "9999-12-31T23:59"}, "supported range"),
    ],
)
def test_invalid_or_ambiguous_wall_time_is_actionable(changes, message):
    values = {
        "start_local": "2030-01-15T10:00",
        "end_local": "2030-01-15T11:00",
        "timezone": "America/New_York",
        **changes,
    }
    with pytest.raises(TimeInputError, match=message):
        local_event_times(values)


def test_picker_review_and_reject_preserve_local_fields_without_javascript():
    client, calls = client_for()
    page = client.get("/").text
    assert page.count('type="datetime-local"') == 2
    assert 'name="timezone"' in page
    values = {
        **FORM,
        "time_input": "picker",
        "start_local": "2030-07-15T10:00",
        "end_local": "2030-07-15T11:00",
        "timezone": "America/New_York",
    }
    response = post(client, "review", **values)
    assert "2030-07-15T10:00:00-04:00" in response.text
    assert "2030-07-15T11:00:00-04:00" in response.text
    assert calls == []
    rejected = post(
        client, "reject", review_id=Inputs(response.text).values["review_id"]
    )
    inputs = Inputs(rejected.text).values
    for field in ("start_local", "end_local", "timezone"):
        assert inputs[field] == values[field]


@pytest.mark.parametrize(
    "end,message",
    [("2030-03-10T02:30", "does not exist"), ("2030-03-10T00:30", "after")],
)
def test_picker_validation_blocks_proposal_and_writes(end, message):
    client, calls = client_for()
    response = post(
        client,
        "review",
        **{
            **FORM,
            "time_input": "picker",
            "start_local": "2030-03-10T01:30",
            "end_local": end,
            "timezone": "America/New_York",
        },
    )
    assert "Check these fields" in response.text and message in response.text
    assert "Confirm and create all three" not in response.text
    assert calls == []


def test_explicit_iso_offset_can_disambiguate_repeated_hour():
    client, calls = client_for()
    response = post(
        client,
        "review",
        **{
            **FORM,
            "time_input": "iso",
            "start": "2030-11-03T01:30:00-04:00",
            "end": "2030-11-03T01:30:00-05:00",
        },
    )
    assert "Confirm and create all three" in response.text
    assert "2030-11-03T01:30:00-04:00" in response.text
    assert "2030-11-03T01:30:00-05:00" in response.text
    assert calls == []
