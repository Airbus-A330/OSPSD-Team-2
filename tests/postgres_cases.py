"""Explicit PostgreSQL contract suite. Set TEST_POSTGRES_URL to a disposable DB."""

import base64
from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from fastapi.testclient import TestClient
import psycopg
from psycopg import sql
import pytest

from agent_service.contracts import (
    AgentRequest,
    AgentRunResult,
    ModelDecision,
    ModelUsage,
    StoredRun,
    ToolCall,
)
from agent_service.main import create_agent_app
from agent_service.model import ScriptedModel
from agent_service.service import AgentLimits, AgentService
from agent_service.store import SQLiteRunStore
from agent_service.tools import ToolRegistry
from app.approvals import ApprovalRejected, ApprovalStore, ExactAction
from app.database import Postgres, transaction
from app.hosting import create_hosted_app
from app.identity import IdentityStore
from app.main import create_app
from app.oauth_state import OAuthStateStore
from app.provider_connections import ProviderConnection, ProviderConnectionStore
from app.usage_stats import usage_summary
from tests.agent.conftest import ControlledApi
from tests.agent.test_tools import KICKOFF_ARGUMENTS


@pytest.fixture
def target(monkeypatch):
    base = os.environ["TEST_POSTGRES_URL"]
    schema = "ms2_test_" + uuid4().hex
    parsed = urlsplit(base)
    args = dict(parse_qsl(parsed.query))
    args["options"] = "-csearch_path=" + schema
    url = urlunsplit(parsed._replace(query=urlencode(args)))
    with psycopg.connect(base, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            monkeypatch.setenv("DATABASE_URL", url)
            yield Postgres(url)
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def test_concurrent_schema_startup(target):
    barrier = Barrier(2)

    def start():
        barrier.wait()
        independent = Postgres(target.url)
        IdentityStore(independent)
        SQLiteRunStore(independent)
        ApprovalStore(independent)
        ProviderConnectionStore(independent, bytes(32))
        OAuthStateStore(independent, bytes(32))
        with transaction(independent) as db:
            assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(start) for _ in range(2)]
        for future in futures:
            future.result()
    assert ApprovalStore(target).path == target


def test_encrypted_provider_state_and_revision(target):
    secret = os.urandom(32)
    key = os.urandom(32)
    store = ProviderConnectionStore(target, key)
    revision = store.connection_set("a")
    connection = ProviderConnection("board", "scope", None, secret)
    store.connect("a", "issue_tracker", connection)
    reopened = ProviderConnectionStore(target, key)
    assert reopened.get("a", "issue_tracker") == connection
    assert reopened.get("b", "issue_tracker") is None
    assert not reopened.permission("a", revision)
    with transaction(target) as db:
        row = db.execute("SELECT credential FROM provider_connections").fetchone()
        assert row and row[0] != secret
    reopened.refresh_credentials(
        "a",
        "issue_tracker",
        credential=b"refreshed",
        expires_at=200,
        expected=connection,
    )
    with pytest.raises(LookupError):
        store.mark_attention("a", "issue_tracker", expected=connection)


def test_oauth_consumed_once_even_with_two_process_connections(target):
    key = os.urandom(32)
    first = OAuthStateStore(target, key)
    state, verifier = first.create("owner", "calendar", now=5)
    second = OAuthStateStore(target, key)
    with pytest.raises(ValueError):
        second.consume(state, "storage", now=6)

    def consume(store):
        try:
            return store.consume(state, "calendar", now=6).verifier
        except ValueError:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(consume, [first, second]))
    assert results.count(verifier) == 1 and results.count(None) == 1


def test_approval_and_effects_survive_reopen_without_replay(target):
    store = ApprovalStore(target)
    action = ExactAction(
        tool="kickoff",
        method="POST",
        target="/kickoff",
        connection_id="rev",
        changes={"label": "review"},
    )
    proposal = store.propose("owner", "run", action, now=1, expires=100)
    with pytest.raises(ApprovalRejected):
        store.approve("other", proposal, action.digest(), now=2)
    with pytest.raises(ApprovalRejected):
        store.approve("owner", proposal, "different", now=2)
    store.approve("owner", proposal, action.digest(), now=2)
    reopened = ApprovalStore(target)
    reopened.claim("owner", proposal, action, now=3)
    reopened.checkpoint("owner", proposal, now=4)
    reopened.record_progress("owner", proposal, {"done": 1})
    reopened.finish("owner", proposal, state="succeeded", outcome={"confirmed": True})
    assert store.latest_for_run("owner", "run")["outcome"] == {"confirmed": True}
    with pytest.raises(ApprovalRejected):
        store.claim("owner", proposal, action, now=5)


def test_run_ownership_and_cancellation_survive_reopen(target):
    store = SQLiteRunStore(target)
    run = StoredRun(request=AgentRequest(goal="real persistence"))
    assert store.save_owned("run", run, "owner", "conversation", existing=False)
    assert not store.save_owned("another", run, "other", "conversation", existing=True)
    assert store.cancel("run")
    reopened = SQLiteRunStore(target)
    assert reopened.is_cancelled("run") and reopened.owns_run("run", "owner")
    assert not reopened.owns_run("run", "other")
    assert reopened.load("run").cancelled


def test_usage_timestamps_migrate_and_aggregate_on_postgres(target):
    with psycopg.connect(target.url, autocommit=True) as db:
        # Tables as created before usage timestamps existed.
        db.execute(
            "CREATE TABLE agent_run_owners (run_id TEXT PRIMARY KEY, owner TEXT NOT NULL)"
        )
        db.execute("INSERT INTO agent_run_owners VALUES ('legacy', 'owner')")
    now = 1_796_000_000.25
    runs = SQLiteRunStore(target, clock=lambda: now - 60)
    approvals = ApprovalStore(target)
    run = StoredRun(request=AgentRequest(goal="usage"))
    assert runs.save_owned("run", run, "owner", "conversation", existing=False)
    action = ExactAction(
        tool="kickoff",
        method="POST",
        target="/kickoff",
        connection_id="rev",
        changes={},
    )
    proposal = approvals.propose("owner", "run", action, now=now - 50, expires=now + 60)
    approvals.approve("owner", proposal, action.digest(), now=now - 40)
    approvals.claim("owner", proposal, action, now=now - 40)
    approvals.finish("owner", proposal, state="succeeded", outcome={})

    summary = usage_summary(
        SQLiteRunStore(target), ApprovalStore(target), now=now, days=1
    )

    assert runs.owns_run("legacy", "owner")
    assert runs.run_activity(0) == [("run", "owner", now - 60)]
    assert (summary.requests, summary.approved_changes) == (1, 1)
    assert summary.active_users_last_5_minutes == 1
    with psycopg.connect(target.url) as db:
        types = dict(
            db.execute(
                "SELECT table_name || '.' || column_name, data_type "
                "FROM information_schema.columns WHERE column_name IN "
                "('created_at', 'decided_at') AND table_schema = current_schema()"
            ).fetchall()
        )
    assert types == {
        "agent_conversations.created_at": "double precision",
        "agent_run_owners.created_at": "double precision",
        "exact_approvals.decided_at": "double precision",
    }


def test_api_session_and_agent_run_visible_across_service_boundaries(
    target, monkeypatch, tmp_path
):
    unused = tmp_path / "unused.sqlite"
    for name in (
        "IDENTITY_DATABASE",
        "AGENT_STATE_DATABASE",
        "APPROVAL_DATABASE",
        "PROVIDER_CONNECTION_DATABASE",
    ):
        monkeypatch.setenv(name, str(unused))
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "controlled")
    monkeypatch.setenv("DROPBOX_APP_KEY", "controlled")
    monkeypatch.setenv("DROPBOX_APP_SECRET", "controlled")
    monkeypatch.setenv(
        "PROVIDER_ENCRYPTION_KEY", base64.urlsafe_b64encode(os.urandom(32)).decode()
    )
    monkeypatch.setattr(
        "app.identity_http.verify_google_identity", lambda credential, _: credential
    )
    service = AgentService(
        model=ScriptedModel(
            [ModelDecision(action="clarification", message="Which project?")]
        ),
        tools=ToolRegistry(ControlledApi()),
        store=SQLiteRunStore(target),
        limits=AgentLimits(),
    )
    with (
        TestClient(create_app()) as api,
        TestClient(create_agent_app(service)) as agent,
    ):

        def sign_in(subject):
            result = api.post("/auth/google", json={"credential": subject})
            assert result.status_code == 200
            return {"Authorization": "Bearer " + result.json()["access_token"]}

        a, b = sign_in("subject-a"), sign_in("subject-b")
        response = agent.post(
            "/agent/requests", headers=a, json={"goal": "Plan our kickoff"}
        )
        assert response.status_code == 200
        run_id = response.json()["run_id"]
        path = f"/runs/{run_id}/calendar"
        assert api.get("/connections", headers=a).status_code == 200
        revision = api.get("/connections", headers=a).json()["connection_set_id"]
        action = {
            "tool": "project_kickoff",
            "method": "POST",
            "target": "/workflows/project-kickoff",
            "connection_id": revision,
            "changes": KICKOFF_ARGUMENTS,
        }
        proposal_body = {"run_id": run_id, "action": action}
        assert (
            api.post("/approved/proposals", json=proposal_body, headers=b).status_code
            == 404
        )
        proposed = api.post("/approved/proposals", json=proposal_body, headers=a)
        assert proposed.status_code == 201
        record = proposed.json()
        approve = f"/approved/proposals/{record['id']}/approve"
        assert (
            api.post(approve, json={"digest": record["digest"]}, headers=b).status_code
            == 404
        )
        assert (
            api.post(approve, json={"digest": record["digest"]}, headers=a).status_code
            == 200
        )
        # Rotating the connection set invalidates the earlier approval, even
        # for the same signed-in owner in a newly constructed API.
        key = base64.urlsafe_b64decode(os.environ["PROVIDER_ENCRYPTION_KEY"])
        connections = ProviderConnectionStore(target, key)
        connections.connect(
            record["owner"],
            "calendar",
            ProviderConnection("test-calendar", "", None, b"fixture"),
        )
        with TestClient(create_app()) as restarted:
            execute = f"/approved/proposals/{record['id']}/execute"
            assert restarted.post(execute, headers=a).status_code == 403
        assert agent.get(f"/agent/runs/{run_id}", headers=b).status_code == 404
        assert agent.get(f"/agent/runs/{run_id}", headers=a).status_code == 200
        assert api.post("/auth/logout", headers=a).status_code == 204
        assert agent.get(f"/agent/runs/{run_id}", headers=a).status_code == 401
        assert api.get(path, headers=a).status_code == 401
    assert not unused.exists()


def test_hosted_readiness_requires_reachable_database(target, monkeypatch):
    monkeypatch.setenv(
        "PROVIDER_ENCRYPTION_KEY", base64.urlsafe_b64encode(os.urandom(32)).decode()
    )
    monkeypatch.setenv("PROVIDER_OAUTH_RETURN_URL", "https://ui.example/")
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "controlled")
    for prefix in ("GOOGLE_CALENDAR", "DROPBOX", "TRELLO_OAUTH"):
        for suffix in (
            ("_APP_KEY", "_APP_SECRET")
            if prefix == "DROPBOX"
            else ("_CLIENT_ID", "_CLIENT_SECRET")
        ):
            monkeypatch.setenv(prefix + suffix, "fixture")
        monkeypatch.setenv(prefix + "_REDIRECT_URI", "https://api.example/callback")

    def unavailable(*args, **kwargs):
        raise psycopg.OperationalError("Controlled cold start")

    with monkeypatch.context() as startup:
        startup.setattr("app.database.psycopg.connect", unavailable)
        application = create_hosted_app()
        with TestClient(application) as cold:
            assert cold.get("/healthz").status_code == 200
            assert cold.get("/readyz").status_code == 503
    with TestClient(application) as api:
        assert api.get("/healthz").status_code == 200
        assert api.get("/readyz").status_code == 200
        with transaction(target) as db:
            db.execute("ALTER TABLE agent_run_owners RENAME TO inaccessible_owners")
        assert api.get("/readyz").status_code == 503


def test_storage_selection_and_approval_revision_survive_independent_connections(
    target,
):
    key = os.urandom(32)
    a = ProviderConnectionStore(target, key)
    other_process = ProviderConnectionStore(Postgres(target.url), key)
    old = a.connection_set("owner")
    other = a.connection_set("other")
    a.connect(
        "owner", "storage_team6", ProviderConnection("test-bucket", "", None, b"test")
    )
    a.select_storage("owner", team6=True)
    revision = other_process.connection_set("owner")
    assert (
        other_process.storage_destination("owner", revision) == "Team 6 · test-bucket"
    )
    assert not other_process.permission("other", revision)
    assert not other_process.permission("owner", old)
    assert other_process.owner_for_revision(revision) == "owner"
    with transaction(target) as db:
        assert (
            db.execute(
                "SELECT owner FROM connection_sets WHERE set_id=$1", (revision,)
            ).fetchone()
            is None
        )
    other_process.select_storage("owner", team6=False)
    assert not a.permission("owner", revision)
    with pytest.raises(PermissionError):
        a.storage_destination("owner", revision)
    assert a.permission("other", other)


def test_ci_assertion_single_use_across_processes(target):
    import time

    store = IdentityStore(target)
    expiry = int(time.time()) + 300
    login = store.create_session("smoke-account", expires_at=expiry)
    owner = store.authenticate(login.token)

    def exchange():
        return IdentityStore(Postgres(target.url)).create_ci_session(
            owner, "test-calendar", "jti", expiry, "12", "1", "f" * 40
        )

    with ThreadPoolExecutor(2) as pool:
        issued = [s for s in pool.map(lambda _: exchange(), range(2)) if s]
    assert len(issued) == 1
    assert store.valid_ci_session(issued[0].token, owner, "test-calendar")
    store.revoke_ci_session(issued[0].token)
    assert not store.valid_ci_session(issued[0].token, owner, "test-calendar")
    assert exchange() is None


def test_recent_kickoff_discovery_is_owned_authoritative_and_bounded(target):
    store = SQLiteRunStore(target)
    request = AgentRequest(goal="Prepare the kickoff")
    proposal = (
        ToolRegistry(ControlledApi())
        .execute(
            ToolCall(
                call_id="test",
                name="propose_project_kickoff",
                arguments=KICKOFF_ARGUMENTS,
            )
        )
        .proposal
    )
    assert proposal is not None
    for number in range(24):
        run_id = f"run-{number:02d}"
        conversation = f"conversation-{number:02d}"
        owner = "bob" if number == 23 else "alice"
        assert (
            store.save_owned(
                run_id, StoredRun(request=request), owner, conversation, existing=False
            )
            is not None
        )
        result = AgentRunResult(
            run_id=run_id,
            conversation_id=conversation,
            status="approval_required",
            message="Review exact changes",
            model_provider="controlled",
            model_version="v1",
            prompt_version="fixture",
            trace=[],
            usage=ModelUsage(),
            proposal=proposal.model_copy(update={"authoritative": number != 22}),
        )
        assert store.finish(run_id, StoredRun(request=request, result=result))
    restarted = SQLiteRunStore(Postgres(target.url))
    alice = restarted.recent_kickoffs("alice")
    assert len(alice) == 20
    assert all(
        run.result is not None and run.result.proposal.authoritative for run in alice
    )
    assert {run.result.run_id for run in alice}.isdisjoint({"run-22", "run-23"})
    assert [run.result.run_id for run in restarted.recent_kickoffs("bob")] == ["run-23"]
    assert restarted.recent_kickoffs("other") == []
