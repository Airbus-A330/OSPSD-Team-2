"""Aggregate-only product usage derived from authoritative persisted state.

Definitions (documented in docs/evidence/extra-credit/usage-statistics.md):

* A session is one owned agent conversation, counted on its UTC start date.
* A request is one accepted, owned agent run in the reporting window.
* An approved change is a request whose API-issued proposal was explicitly
  approved and whose execution the API recorded as ``succeeded``.
* Active users are distinct internal owners with an accepted request or an
  explicit approval in the previous five minutes. Status reads never count.

Only counts leave this module: no owner, run, prompt or provider data.
"""

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

ACTIVE_WINDOW_SECONDS = 300


class RunActivity(Protocol):
    """Owned conversation and run times recorded by the agent run store."""

    def conversation_starts(self, since: float) -> list[float]: ...

    def run_activity(self, since: float) -> list[tuple[str, str, float]]: ...


class ApprovalActivity(Protocol):
    """Authoritative approval and execution outcomes from the approval store."""

    def succeeded_runs(self) -> set[tuple[str, str]]: ...

    def approval_activity(self, since: float) -> list[tuple[str, float]]: ...


class UsageWindow(BaseModel):
    """Inclusive UTC reporting window."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    start: datetime
    end: datetime


class DailySessions(BaseModel):
    """Conversations started on one UTC date."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    date: str
    sessions: int = Field(ge=0)


class UsageSummary(BaseModel):
    """Public aggregate response; contains no identities or content."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    window: UsageWindow
    sessions_over_time: list[DailySessions]
    requests: int = Field(ge=0)
    approved_changes: int = Field(ge=0)
    approved_change_rate: float | None = Field(ge=0, le=1)
    active_users_last_5_minutes: int = Field(ge=0)


def window_start(now: float, days: int) -> datetime:
    """Return UTC midnight at the start of the ``days``-date window ending at ``now``.

    Raises:
        ValueError: If ``days`` is not positive.
    """
    if days < 1:
        raise ValueError("days must be positive")
    first_day = datetime.fromtimestamp(now, UTC).date() - timedelta(days=days - 1)
    return datetime(first_day.year, first_day.month, first_day.day, tzinfo=UTC)


def summarize(
    *,
    now: float,
    days: int,
    conversation_starts: Iterable[float],
    runs: Iterable[tuple[str, str, float]],
    succeeded_runs: set[tuple[str, str]],
    approvals: Iterable[tuple[str, float]],
) -> UsageSummary:
    """Compute the usage summary for the ``days`` UTC dates ending at ``now``.

    No upper time bound is applied: the agent and API may run on different
    hosts, and a few milliseconds of clock skew must not drop real activity.
    """
    start = window_start(now, days)
    since = start.timestamp()
    active_since = now - ACTIVE_WINDOW_SECONDS

    sessions = {
        (start.date() + timedelta(days=offset)).isoformat(): 0 for offset in range(days)
    }
    for started in conversation_starts:
        day = datetime.fromtimestamp(started, UTC).date().isoformat()
        if started >= since and day in sessions:
            sessions[day] += 1

    requests = approved = 0
    active: set[str] = set()
    for run_id, owner, created in runs:
        if created >= since:
            requests += 1
            approved += (owner, run_id) in succeeded_runs
        if created > active_since:
            active.add(owner)
    active.update(owner for owner, decided in approvals if decided > active_since)

    return UsageSummary(
        window=UsageWindow(start=start, end=datetime.fromtimestamp(now, UTC)),
        sessions_over_time=[
            DailySessions(date=day, sessions=count) for day, count in sessions.items()
        ],
        requests=requests,
        approved_changes=approved,
        approved_change_rate=round(approved / requests, 4) if requests else None,
        active_users_last_5_minutes=len(active),
    )


def usage_summary(
    runs: RunActivity, approvals: ApprovalActivity, *, now: float, days: int
) -> UsageSummary:
    """Read only the rows the summary needs from both stores and aggregate them."""
    since = min(window_start(now, days).timestamp(), now - ACTIVE_WINDOW_SECONDS)
    return summarize(
        now=now,
        days=days,
        conversation_starts=runs.conversation_starts(since),
        runs=runs.run_activity(since),
        succeeded_runs=approvals.succeeded_runs(),
        approvals=approvals.approval_activity(now - ACTIVE_WINDOW_SECONDS),
    )
