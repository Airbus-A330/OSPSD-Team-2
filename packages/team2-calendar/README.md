# Team 2 Google Calendar

Use an existing Google Calendar grant in a Python 3.12, 3.13 or 3.14 project.
For draft evaluation, install the implementation branch. For a reproducible
deployment, replace the branch name with the reviewed commit or release tag.

```sh
uv add "team2-calendar @ git+https://github.com/Airbus-A330/OSPSD-Team-2@codex/123-calendar-package#subdirectory=packages/team2-calendar"
```

The factory accepts the user's Google OAuth credentials. The access token in
this example needs the `https://www.googleapis.com/auth/calendar.events` scope.
For long-lived use, pass credentials configured to refresh by your application.

```python
import os
from contextlib import closing
from datetime import UTC, datetime, timedelta

from google.oauth2.credentials import Credentials
from team2_calendar import create_calendar_service

credentials = Credentials(token=os.environ["GOOGLE_ACCESS_TOKEN"])
with closing(create_calendar_service(credentials)) as calendar:
    now = datetime.now(UTC)
    meetings = calendar.list_upcoming(now, now + timedelta(days=7))
    for meeting in meetings:
        print(meeting.start, meeting.title)
```

The default calendar is `primary`. Pass `calendar_id="..."` for another calendar
the user can access. The service implements the shared `create`, `get`,
`replace` and `delete` methods. All operations use `calendar_contract.Event`
and the shared `CalendarError` codes.

`list_upcoming(start, end)` accepts timezone-aware datetimes and returns timed
events overlapping the window (event end after `start`, event start before
`end`). Call `list_events_between(start, end)` for RFC 3339 strings. Results include recurring instances and span
all response pages in ascending start order. Date-only events are omitted.
