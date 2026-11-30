"""Credential-free approval state-machine and restart regression tests."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.approvals import ApprovalRejected, ApprovalStore, ExactAction


@pytest.fixture
def store(tmp_path):
    return ApprovalStore(tmp_path / "state.sqlite3")


@pytest.fixture
def action():
    return ExactAction(
        tool="kickoff",
        method="POST",
        target="/workflows/project-kickoff",
        connection_id="connection-a",
        changes={"title": "Kickoff"},
    )


def pending(store, action):
    return store.propose("alice", "run-1", action, now=10, expires=20)


def approved(store, action):
    proposal_id = pending(store, action)
    store.approve("alice", proposal_id, action.digest(), now=11)
    return proposal_id


def test_unapproved_write_is_not_claimed(store, action):
    proposal_id = pending(store, action)
    with pytest.raises(ApprovalRejected):
        store.claim("alice", proposal_id, action, now=12)
    assert store.inspect("alice", proposal_id)["state"] == "pending"


@pytest.mark.parametrize(
    "field,value",
    [
        ("tool", "delete_all"),
        ("method", "DELETE"),
        ("target", "/other"),
        ("connection_id", "connection-b"),
        ("changes", {"title": "Injected"}),
    ],
)
def test_every_changed_action_field_requires_new_approval(store, action, field, value):
    proposal_id = approved(store, action)
    changed = ExactAction.model_validate({**action.model_dump(), field: value})
    with pytest.raises(ApprovalRejected):
        store.claim("alice", proposal_id, changed, now=12)
    assert store.inspect("alice", proposal_id)["state"] == "approved"


def test_superseding_proposal_invalidates_old_approval(store, action):
    old = approved(store, action)
    new = store.propose("alice", "run-1", action, now=12, expires=30)
    with pytest.raises(ApprovalRejected):
        store.claim("alice", old, action, now=13)
    assert store.inspect("alice", old)["state"] == "superseded"
    assert store.inspect("alice", new)["state"] == "pending"


@pytest.mark.parametrize("operation", ["inspect", "approve", "claim", "finish"])
def test_cross_user_access_rejected(store, action, operation):
    proposal_id = approved(store, action)
    with pytest.raises(ApprovalRejected):
        if operation == "inspect":
            store.inspect("bob", proposal_id)
        elif operation == "approve":
            store.approve("bob", proposal_id, action.digest(), now=12)
        elif operation == "claim":
            store.claim("bob", proposal_id, action, now=12)
        else:
            store.finish("bob", proposal_id, state="succeeded", outcome={})


@pytest.mark.parametrize("now", [20, 21, float("nan"), float("inf")])
def test_expired_or_invalid_dispatch_time_rejected(store, action, now):
    proposal_id = approved(store, action)
    with pytest.raises(ApprovalRejected):
        store.claim("alice", proposal_id, action, now=now)


def test_restarted_pending_approval_does_not_execute(store, action):
    proposal_id = approved(store, action)
    restarted = ApprovalStore(store.path)
    assert restarted.inspect("alice", proposal_id)["state"] == "approved"
    restarted.claim("alice", proposal_id, action, now=12)
    assert restarted.inspect("alice", proposal_id)["state"] == "uncertain"


@pytest.mark.parametrize("finish", [False, True])
def test_interrupted_and_completed_claims_cannot_replay_after_restart(
    store, action, finish
):
    proposal_id = approved(store, action)
    store.claim("alice", proposal_id, action, now=12)
    if finish:
        store.finish(
            "alice", proposal_id, state="succeeded", outcome={"event_id": "e1"}
        )
    restarted = ApprovalStore(store.path)
    with pytest.raises(ApprovalRejected):
        restarted.claim("alice", proposal_id, action, now=13)
    with pytest.raises(ApprovalRejected):
        restarted.propose("alice", "run-1", action, now=13, expires=30)
    if finish:
        assert restarted.inspect("alice", proposal_id)["outcome"] == {"event_id": "e1"}


def test_two_workers_cannot_both_claim_one_approval(store, action):
    proposal_id = approved(store, action)

    def claim():
        try:
            ApprovalStore(store.path).claim("alice", proposal_id, action, now=12)
        except ApprovalRejected:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(lambda _: claim(), range(2))) == [False, True]


def test_cancelled_run_cannot_claim_or_replace_proposal(store, action):
    proposal_id = approved(store, action)
    store.cancel("bob", "run-1")
    assert store.inspect("alice", proposal_id)["state"] == "approved"
    store.cancel("alice", "run-1")
    with pytest.raises(ApprovalRejected):
        store.claim("alice", proposal_id, action, now=12)
    with pytest.raises(ApprovalRejected):
        pending(store, action)


def test_cancellation_does_not_erase_confirmed_provider_outcome(store, action):
    proposal_id = approved(store, action)
    store.claim("alice", proposal_id, action, now=12)
    store.cancel("alice", "run-1")
    store.finish("alice", proposal_id, state="succeeded", outcome={"path": "/agenda"})
    assert store.inspect("alice", proposal_id)["outcome"] == {"path": "/agenda"}


def test_approval_and_outcome_cannot_be_recorded_twice(store, action):
    proposal_id = approved(store, action)
    with pytest.raises(ApprovalRejected):
        store.approve("alice", proposal_id, action.digest(), now=12)
    store.claim("alice", proposal_id, action, now=12)
    store.finish("alice", proposal_id, state="uncertain", outcome={"path": "/agenda"})
    with pytest.raises(ApprovalRejected):
        store.finish("alice", proposal_id, state="succeeded", outcome={})
