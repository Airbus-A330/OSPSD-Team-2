"""Usage statistics derived from authoritative run and approval state."""

from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from agent_service.contracts import AgentRequest, StoredRun
from agent_service.store import SQLiteRunStore
from app.approvals import ApprovalStore, ExactAction
from app.identity import IdentityStore
from app.main import create_app
from app.usage_stats import summarize, usage_summary

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=UTC).timestamp()
DAY = 86_400
ACTION = ExactAction(
    tool="project_kickoff",
    method="POST",
    target="/workflows/project-kickoff",
    connection_id="connection-set",
    changes={"document_content": "private agenda text"},
)


class Clock:
    def __init__(self, now: float = NOW) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def summary(**records: object) -> dict[str, object]:
    defaults: dict[str, object] = {
        "conversation_starts": [],
        "runs": [],
        "succeeded_runs": set(),
        "approvals": [],
    }
    defaults.update(records)
    return summarize(now=NOW, days=3, **defaults).model_dump(mode="json")  # type: ignore[arg-type]


def sessions(result: dict[str, object]) -> dict[str, int]:
    days = result["sessions_over_time"]
    assert isinstance(days, list)
    return {day["date"]: day["sessions"] for day in days}


# Session aggregation


def test_no_usage_reports_zero_sessions_for_every_date_and_no_rate() -> None:
    result = summary()
    assert sessions(result) == {"2026-12-01": 0, "2026-12-02": 0, "2026-12-03": 0}
    assert result["requests"] == 0
    assert result["approved_change_rate"] is None
    assert result["active_users_last_5_minutes"] == 0


def test_each_conversation_is_one_session_on_its_utc_start_date() -> None:
    result = summary(conversation_starts=[NOW - 60, NOW - 120, NOW - DAY - 1])
    assert sessions(result) == {"2026-12-01": 0, "2026-12-02": 1, "2026-12-03": 2}


def test_conversations_before_the_window_are_excluded() -> None:
    start = datetime(2026, 12, 1, tzinfo=UTC).timestamp()
    result = summary(conversation_starts=[start - 1, start])
    assert sessions(result)["2026-12-01"] == 1


def test_repeated_activity_in_one_conversation_is_one_session(tmp_path: Path) -> None:
    clock = Clock(NOW - 600)
    runs = SQLiteRunStore(tmp_path / "agent.db", clock=clock)
    request = StoredRun(request=AgentRequest(goal="kickoff"))
    assert runs.save_owned("run-1", request, "a", "conv", existing=False)
    clock.now = NOW - 300
    assert runs.save_owned("run-2", request, "a", "conv", existing=True)
    assert runs.save_owned("run-3", request, "a", "conv", existing=True)
    runs.load("run-1")
    assert runs.owns_run("run-1", "a")

    result = usage_summary(runs, ApprovalStore(tmp_path / "a.db"), now=NOW, days=1)

    assert [day.sessions for day in result.sessions_over_time] == [1]
    assert result.requests == 3


# Requests ending in an approved change


def _store_with_run_states(tmp_path: Path) -> tuple[SQLiteRunStore, ApprovalStore]:
    runs = SQLiteRunStore(tmp_path / "agent.db", clock=Clock(NOW - 3_600))
    approvals = ApprovalStore(tmp_path / "approvals.db")
    request = StoredRun(request=AgentRequest(goal="kickoff"))
    states = [
        "no_proposal",
        "pending",
        "rejected",
        "approved_only",
        "failed",
        "uncertain",
        "succeeded",
    ]
    t = NOW - 3_000
    for state in states:
        assert runs.save_owned(state, request, "a", f"c-{state}", existing=False)
        if state == "no_proposal":
            continue
        proposal = approvals.propose("a", state, ACTION, now=t, expires=t + 900)
        if state == "pending":
            continue
        if state == "rejected":
            approvals.cancel("a", state)
            continue
        approvals.approve("a", proposal, ACTION.digest(), now=t)
        if state == "approved_only":
            continue
        approvals.claim("a", proposal, ACTION, now=t)
        approvals.finish("a", proposal, state=state, outcome={"code": "x"})  # type: ignore[arg-type]
    return runs, approvals


def test_only_confirmed_approved_execution_counts_as_an_approved_change(
    tmp_path: Path,
) -> None:
    runs, approvals = _store_with_run_states(tmp_path)

    result = usage_summary(runs, approvals, now=NOW, days=1)

    assert result.requests == 7
    assert result.approved_changes == 1
    assert result.approved_change_rate == pytest.approx(1 / 7, abs=1e-4)


def test_cancelled_agent_run_without_proposal_counts_only_as_a_request(
    tmp_path: Path,
) -> None:
    runs = SQLiteRunStore(tmp_path / "agent.db", clock=Clock(NOW - 60))
    request = StoredRun(request=AgentRequest(goal="kickoff"))
    assert runs.save_owned("run", request, "a", "conv", existing=False)
    assert runs.cancel("run")

    result = usage_summary(runs, ApprovalStore(tmp_path / "a.db"), now=NOW, days=1)

    assert (result.requests, result.approved_changes) == (1, 0)


def test_success_is_matched_to_the_owning_user() -> None:
    result = summary(runs=[("run", "a", NOW - 60)], succeeded_runs={("b", "run")})
    assert result["approved_changes"] == 0


# Active users


def test_active_users_count_distinct_owners_in_the_last_five_minutes() -> None:
    result = summary(
        runs=[("r1", "a", NOW - 10), ("r2", "a", NOW - 20), ("r3", "b", NOW - 299)],
        approvals=[("a", NOW - 5), ("c", NOW - 1)],
    )
    assert result["active_users_last_5_minutes"] == 3


def test_activity_exactly_five_minutes_old_or_older_is_excluded() -> None:
    result = summary(
        runs=[("r1", "a", NOW - 300), ("r2", "b", NOW - 301)],
        approvals=[("c", NOW - 300)],
    )
    assert result["active_users_last_5_minutes"] == 0
    assert result["requests"] == 2


def test_approval_records_its_decision_time_for_activity(tmp_path: Path) -> None:
    runs = SQLiteRunStore(tmp_path / "agent.db", clock=Clock(NOW - 900))
    approvals = ApprovalStore(tmp_path / "approvals.db")
    assert runs.save_owned(
        "run", StoredRun(request=AgentRequest(goal="g")), "a", "c", existing=False
    )
    proposal = approvals.propose("a", "run", ACTION, now=NOW - 800, expires=NOW + 60)
    assert (
        usage_summary(runs, approvals, now=NOW, days=1).active_users_last_5_minutes == 0
    )

    approvals.approve("a", proposal, ACTION.digest(), now=NOW - 30)

    assert (
        usage_summary(runs, approvals, now=NOW, days=1).active_users_last_5_minutes == 1
    )


def test_days_must_be_positive() -> None:
    with pytest.raises(ValueError):
        summarize(
            now=NOW,
            days=0,
            conversation_starts=[],
            runs=[],
            succeeded_runs=set(),
            approvals=[],
        )


# Persistence and migration


def test_usage_survives_store_reopen(tmp_path: Path) -> None:
    runs = SQLiteRunStore(tmp_path / "agent.db", clock=Clock(NOW - 60))
    approvals = ApprovalStore(tmp_path / "approvals.db")
    assert runs.save_owned(
        "run", StoredRun(request=AgentRequest(goal="g")), "a", "c", existing=False
    )
    proposal = approvals.propose("a", "run", ACTION, now=NOW - 50, expires=NOW + 60)
    approvals.approve("a", proposal, ACTION.digest(), now=NOW - 40)
    approvals.claim("a", proposal, ACTION, now=NOW - 40)
    approvals.finish("a", proposal, state="succeeded", outcome={})

    reopened = usage_summary(
        SQLiteRunStore(tmp_path / "agent.db"),
        ApprovalStore(tmp_path / "approvals.db"),
        now=NOW,
        days=1,
    )

    assert reopened.requests == reopened.approved_changes == 1
    assert reopened.active_users_last_5_minutes == 1
    assert [day.sessions for day in reopened.sessions_over_time] == [1]


def test_legacy_run_database_migrates_without_losing_ownership(tmp_path: Path) -> None:
    path = tmp_path / "agent.db"
    payload = StoredRun(request=AgentRequest(goal="g")).model_dump_json()
    with sqlite3.connect(path) as db:
        db.executescript(
            """
            CREATE TABLE agent_runs (run_id TEXT PRIMARY KEY, payload TEXT NOT NULL,
                cancelled INTEGER NOT NULL DEFAULT 0, finished INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE agent_conversations (conversation_id TEXT PRIMARY KEY, owner TEXT NOT NULL);
            CREATE TABLE agent_run_owners (run_id TEXT PRIMARY KEY, owner TEXT NOT NULL);
            """
        )
        db.execute("INSERT INTO agent_runs VALUES ('old', ?, 0, 0)", (payload,))
        db.execute("INSERT INTO agent_conversations VALUES ('conv', 'a')")
        db.execute("INSERT INTO agent_run_owners VALUES ('old', 'a')")

    runs = SQLiteRunStore(path, clock=Clock(NOW - 60))

    assert runs.owns_run("old", "a") and runs.load("old") is not None
    assert runs.save_owned(
        "new", StoredRun(request=AgentRequest(goal="g")), "a", "conv", existing=True
    )
    assert runs.run_activity(0) == [("new", "a", NOW - 60)]
    assert runs.conversation_starts(0) == []
    SQLiteRunStore(path)  # reopening an already migrated database is a no-op


def test_legacy_approval_database_migrates_and_pending_approval_still_works(
    tmp_path: Path,
) -> None:
    path = tmp_path / "approvals.db"
    with sqlite3.connect(path) as db:
        db.execute(
            """
            CREATE TABLE exact_approvals (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, run_id TEXT NOT NULL,
                snapshot TEXT NOT NULL, digest TEXT NOT NULL,
                expires REAL NOT NULL, state TEXT NOT NULL, outcome TEXT
            )
            """
        )
        db.execute(
            "INSERT INTO exact_approvals VALUES ('p1', 'a', 'run', ?, ?, ?, 'pending', NULL)",
            (ACTION.snapshot(), ACTION.digest(), NOW + 600),
        )

    approvals = ApprovalStore(path)
    approvals.approve("a", "p1", ACTION.digest(), now=NOW)

    record = approvals.inspect("a", "p1")
    assert record["state"] == "approved"
    assert "decided_at" not in record
    assert approvals.approval_activity(NOW - 1) == [("a", NOW)]
    ApprovalStore(path)


# HTTP endpoint


@pytest.fixture
def api(tmp_path: Path) -> tuple[TestClient, dict[str, str], Clock]:
    identities = IdentityStore(tmp_path / "identity.db")
    expires = int(time.time()) + 600
    tokens = {
        user: identities.create_session(
            f"google-subject-{user}", expires_at=expires
        ).token
        for user in ("a", "b")
    }
    owner_a = identities.authenticate(tokens["a"])
    owner_b = identities.authenticate(tokens["b"])
    assert owner_a and owner_b
    clock = Clock(NOW - 120)
    runs = SQLiteRunStore(tmp_path / "agent.db", clock=clock)
    approvals = ApprovalStore(tmp_path / "approvals.db")
    request = StoredRun(request=AgentRequest(goal="Private goal about Project X"))
    assert runs.save_owned("run-a", request, owner_a, "conv-a", existing=False)
    assert runs.save_owned("run-b", request, owner_b, "conv-b", existing=False)
    proposal = approvals.propose(
        owner_a, "run-a", ACTION, now=NOW - 100, expires=NOW + 600
    )
    approvals.approve(owner_a, proposal, ACTION.digest(), now=NOW - 90)
    approvals.claim(owner_a, proposal, ACTION, now=NOW - 90)
    approvals.finish(
        owner_a,
        proposal,
        state="succeeded",
        outcome={"calendar": {"event": {"id": "evt-private"}}},
    )
    clock.now = NOW
    app = create_app(approval_store=approvals, usage_runs=runs, usage_clock=clock)
    app.state.identity_store = identities
    return TestClient(app), {**tokens, "owner_a": owner_a, "owner_b": owner_b}, clock


def test_usage_endpoint_requires_authentication(
    api: tuple[TestClient, dict[str, str], Clock],
) -> None:
    client, _, _ = api
    assert client.get("/usage/summary").status_code == 401
    assert (
        client.get(
            "/usage/summary", headers={"Authorization": "Bearer forged"}
        ).status_code
        == 401
    )


def test_usage_endpoint_returns_only_aggregates(
    api: tuple[TestClient, dict[str, str], Clock],
) -> None:
    client, secrets, _ = api

    response = client.get(
        "/usage/summary?days=2&user_id=someone-else",
        headers={"Authorization": f"Bearer {secrets['b']}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "window": {"start": "2026-12-02T00:00:00Z", "end": "2026-12-03T12:00:00Z"},
        "sessions_over_time": [
            {"date": "2026-12-02", "sessions": 0},
            {"date": "2026-12-03", "sessions": 2},
        ],
        "requests": 2,
        "approved_changes": 1,
        "approved_change_rate": 0.5,
        "active_users_last_5_minutes": 2,
    }
    text = json.dumps(body)
    for private in (
        *secrets.values(),
        "google-subject",
        "Private goal",
        "Project X",
        "private agenda",
        "evt-private",
        "run-a",
        "conv-a",
        "connection-set",
    ):
        assert private not in text


def test_usage_endpoint_validates_window_and_reports_missing_stores(
    api: tuple[TestClient, dict[str, str], Clock], tmp_path: Path
) -> None:
    client, secrets, _ = api
    headers = {"Authorization": f"Bearer {secrets['a']}"}
    assert client.get("/usage/summary?days=0", headers=headers).status_code == 400
    assert client.get("/usage/summary?days=91", headers=headers).status_code == 400

    unconfigured = create_app()
    unconfigured.state.identity_store = client.app.state.identity_store  # type: ignore[attr-defined]
    response = TestClient(unconfigured).get("/usage/summary", headers=headers)
    assert response.status_code == 503
