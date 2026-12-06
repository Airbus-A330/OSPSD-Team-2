"""Exercise browser manual approval against the real authenticated API routes."""

import httpx
from fastapi.testclient import TestClient

from app.storage import StorageWriteUncertainError
from interface.account_client import HTTPAccountClient
from interface.manual_client import HTTPManualKickoffClient
from interface.tests.support import Inputs
from interface.tests.test_cli import API_URL, decisions as decisions, stack as stack
from interface.web import create_app
from tests.test_project_kickoff_workflow import ControlledStorage


FIELDS = {
    "title": "Planning kickoff",
    "start": "2030-01-07T15:00:00Z",
    "end": "2030-01-07T16:00:00Z",
    "document_path": "/planning/kickoff.md",
    "document_content": "Review the delivery plan",
    "issue_title": "Follow up on scope",
}


def workspace(stack) -> TestClient:
    def session_factory(token):
        transport = stack.transport()
        account = HTTPAccountClient(API_URL, token=token, transport=transport)
        return (
            HTTPManualKickoffClient(
                API_URL, account.session_token, account.connection_set, transport
            ),
            None,
            account,
        )

    return TestClient(create_app(session_factory=session_factory))


def test_hosted_landing_hides_workflow_forms(stack, monkeypatch):
    monkeypatch.setenv("GOOGLE_SIGNIN_CLIENT_ID", "test-client")
    with workspace(stack) as browser:
        page = browser.get("/")
        assert 'class="g_id_signin"' in page.text
        assert 'id="manual"' not in page.text and 'id="assistant"' not in page.text
        csrf = Inputs(page.text).values["csrf"]
        assert (
            browser.post(
                "/action", data={"csrf": csrf, "action": "review", **FIELDS}
            ).status_code
            == 401
        )
    assert stack.provider_calls == []


def test_hosted_landing_explains_missing_sign_in_configuration(stack, monkeypatch):
    monkeypatch.delenv("GOOGLE_SIGNIN_CLIENT_ID", raising=False)
    with workspace(stack) as browser:
        page = browser.get("/")
        assert "Ask the operator to configure the web client ID" in page.text
        assert 'id="manual"' not in page.text


def test_invalid_returning_session_shows_landing(stack):
    with workspace(stack) as browser:
        browser.cookies.set("team2_session", "invalid-session")
        page = browser.get("/")
        assert 'id="welcome"' in page.text
        assert 'id="assistant"' not in page.text


def test_manual_kickoff_uses_server_approval_without_agent(stack):
    owner = stack.owners["a"]
    with httpx.Client(
        base_url=API_URL,
        transport=stack.transport(),
        headers={"Authorization": f"Bearer {stack.tokens['a']}"},
    ) as api:
        payload = {
            "event": {k: FIELDS[k] for k in ("title", "start", "end")},
            **{
                k: FIELDS[k]
                for k in ("document_path", "document_content", "issue_title")
            },
        }
        direct = api.post(
            "/workflows/project-kickoff",
            json=payload,
            headers={"X-Connection-Set": stack.connections.connection_set(owner)},
        )
        assert direct.status_code == 503
        assert stack.provider_calls == []
    with workspace(stack) as browser:
        browser.cookies.set("team2_session", stack.tokens["a"])
        page = browser.get("/")
        assert "Connections ready for kickoff" in page.text
        csrf = Inputs(page.text).values["csrf"]
        review = browser.post(
            "/action", data={"csrf": csrf, "action": "review", **FIELDS}
        )
        assert "Review your exact changes" in review.text
        assert "Dropbox ·" in review.text and FIELDS["document_content"] in review.text
        assert stack.provider_calls == []
        form = {
            "csrf": csrf,
            "review_id": Inputs(review.text).values["review_id"],
            "action": "execute",
        }
        result = browser.post("/action", data=form)
        assert "Your kickoff is ready" in result.text
        assert browser.post("/action", data=form).status_code == 409
        refreshed = browser.post(
            "/action", data={"csrf": csrf, "action": "manual_refresh"}
        )
        assert "Your kickoff is ready" in refreshed.text
    assert stack.provider_calls == ["storage", "issue_tracker", "calendar"]
    assert all("/agent/" not in request for request in stack.requests)


def test_manual_rejection_keeps_fields_and_sends_no_writes(stack):
    with workspace(stack) as browser:
        browser.cookies.set("team2_session", stack.tokens["a"])
        csrf = Inputs(browser.get("/").text).values["csrf"]
        review = browser.post(
            "/action", data={"csrf": csrf, "action": "review", **FIELDS}
        )
        rejected = browser.post(
            "/action",
            data={
                "csrf": csrf,
                "action": "reject",
                "review_id": Inputs(review.text).values["review_id"],
            },
        )
        assert "Changes rejected" in rejected.text
        assert FIELDS["document_content"] in rejected.text
    assert any(
        "/manual-proposals/" in request and request.endswith("/reject")
        for request in stack.requests
    )
    assert stack.provider_calls == []


def test_manual_approval_refuses_a_stale_connection_revision(stack):
    with workspace(stack) as browser:
        browser.cookies.set("team2_session", stack.tokens["a"])
        csrf = Inputs(browser.get("/").text).values["csrf"]
        review = browser.post(
            "/action", data={"csrf": csrf, "action": "review", **FIELDS}
        )
        review_id = Inputs(review.text).values["review_id"]
        assert stack.connections.change_target(
            stack.owners["a"], "issue_tracker", "new-list"
        )
        outcome = browser.post(
            "/action", data={"csrf": csrf, "action": "execute", "review_id": review_id}
        )
        assert "The service refused this approval" in outcome.text
    assert stack.provider_calls == []


def test_changing_the_authenticated_owner_clears_manual_drafts(stack):
    with workspace(stack) as browser:
        browser.cookies.set("team2_session", stack.tokens["a"])
        csrf = Inputs(browser.get("/").text).values["csrf"]
        review = browser.post(
            "/action", data={"csrf": csrf, "action": "review", **FIELDS}
        )
        assert FIELDS["document_content"] in review.text
        browser.cookies.set("team2_session", stack.tokens["b"])
        page = browser.get("/")
        assert "Signed in" in page.text
        assert FIELDS["document_content"] not in page.text
        assert (
            browser.post(
                "/action",
                data={
                    "csrf": csrf,
                    "action": "execute",
                    "review_id": Inputs(review.text).values["review_id"],
                },
            ).status_code
            == 403
        )
    assert stack.provider_calls == []


def test_manual_uncertain_storage_result_stops_later_steps(stack, monkeypatch):
    def create(_storage, _path, _content):
        raise StorageWriteUncertainError("The provider did not confirm the write")

    monkeypatch.setattr(ControlledStorage, "create", create)
    with workspace(stack) as browser:
        browser.cookies.set("team2_session", stack.tokens["a"])
        csrf = Inputs(browser.get("/").text).values["csrf"]
        review = browser.post(
            "/action", data={"csrf": csrf, "action": "review", **FIELDS}
        )
        result = browser.post(
            "/action",
            data={
                "csrf": csrf,
                "action": "execute",
                "review_id": Inputs(review.text).values["review_id"],
            },
        )
        assert "Outcome uncertain; do not replay" in result.text
        assert result.text.count("Not attempted") == 2
    assert not {"issue_tracker", "calendar"}.intersection(stack.provider_calls)
