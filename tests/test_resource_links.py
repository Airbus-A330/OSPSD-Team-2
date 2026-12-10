"""Owner-scoped navigation metadata cannot change confirmed write outcomes."""

import json
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.provider_connections import ProviderConnection
from app.resource_links import ProviderResourceLinks, safe_resource_url
from app.workflows import ProjectKickoffRequest, WorkflowFailure
from app.errors import PermissionDeniedError
from interface.agent_client import approval_execution_view
from interface.clients import HTTPWorkflowClient
from interface.tests.support import FORM
from interface.tests.test_web import post, review
from interface.web import create_app
from tests.test_project_kickoff_workflow import configured_workflow

LINKS = {
    "calendar": "https://www.google.com/calendar/event?eid=exact_event_calendar",
    "issue_tracker": "https://trello.com/c/Abcd1234/kickoff",
    "storage": "https://www.dropbox.com/preview/agenda.md",
}


def request():
    return ProjectKickoffRequest.model_validate(
        {
            "event": {key: FORM[key] for key in ("title", "start", "end")},
            **{
                key: FORM[key]
                for key in ("document_path", "document_content", "issue_title")
            },
        }
    )


def connection(target, credential, scopes=""):
    return ProviderConnection(target, scopes, None, json.dumps(credential).encode())


@pytest.mark.parametrize("owner", ["owner-a", "owner-b"])
def test_provider_urls_use_only_the_execution_owners_snapshot(owner):
    seen = []
    connections = {
        "calendar": connection(owner + "@group.calendar.google.com", {"token": owner}),
        "storage": connection(owner, {"access_token": owner}),
        "issue_tracker": connection(
            owner + "-list", {"mode": "bearer", "access_token": owner}
        ),
    }

    def send(req):
        seen.append(req)
        assert req.headers["Authorization"] == "Bearer " + owner
        assert owner not in str(req.url.query)
        if req.url.host == "www.googleapis.com":
            assert owner + "@group.calendar.google.com" in req.url.path
            body = {"id": "event-id", "htmlLink": LINKS["calendar"]}
        elif req.url.host == "api.trello.com":
            body = {"id": "card-id", "url": LINKS["issue_tracker"]}
        else:
            assert json.loads(req.content) == {"path": "id:file-id"}
            body = {"id": "id:file-id", "preview_url": LINKS["storage"]}
        return httpx.Response(200, json=body)

    links = ProviderResourceLinks(connections, transport=httpx.MockTransport(send))
    for step, reference in (
        ("calendar", "event-id"),
        ("issue_tracker", "card-id"),
        ("storage", "id:file-id"),
    ):
        assert links(step, reference) == LINKS[step]
    assert len(seen) == 3


@pytest.mark.parametrize(
    "response",
    [
        {"id": "different", "url": LINKS["issue_tracker"]},
        {"id": "card", "url": "javascript:alert(1)"},
        {"id": "card"},
    ],
)
def test_mismatched_or_unavailable_url_has_no_link(response):
    links = ProviderResourceLinks(
        {
            "issue_tracker": connection(
                "list", {"mode": "key_token", "api_key": "key", "token": "private"}
            )
        },
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=response)),
    )
    assert links("issue_tracker", "card") is None


@pytest.mark.parametrize(
    "step,url",
    [
        (
            "calendar",
            "https://calendar.google.com/calendar/event?eid=event&access_token=secret",
        ),
        ("calendar", "https://evil.example/calendar/event?eid=event"),
        ("issue_tracker", "javascript:alert(1)"),
        ("issue_tracker", "https://trello.com.evil.example/c/abc"),
        ("issue_tracker", "https://secret@trello.com/c/abc"),
        ("issue_tracker", "https://trello.com:8443/c/abc"),
        ("issue_tracker", "https://trello.com/c/abc\n"),
        ("issue_tracker", "https://trello.com/c/abc?token=secret"),
        ("storage", "https://www.dropbox.com/preview/file?access_token=secret"),
    ],
)
def test_unsafe_urls_are_not_renderable(step, url):
    assert safe_resource_url(step, url) is None


def test_gcs_link_preserves_bucket_and_escaped_object_without_exposing_credentials():
    links = ProviderResourceLinks(
        {
            "storage_team6": connection(
                "test-bucket",
                {"token": "private"},
                "https://www.googleapis.com/auth/devstorage.read_write",
            )
        }
    )
    assert (
        links("storage", "/agenda/notes #1.md")
        == "https://console.cloud.google.com/storage/browser/_details/test-bucket/agenda%2Fnotes%20%231.md"
    )
    unsupported = ProviderResourceLinks(
        {"storage_team6": connection("bucket", {"key": "private"})}
    )
    assert unsupported("storage", "/agenda.md") is None


def test_confirmations_are_persisted_before_optional_link_reads():
    workflow, calls, *_ = configured_workflow()
    saved = []

    def link(step, reference):
        assert saved[-1][step]["outcome"] == "succeeded"
        assert "url" not in saved[-1][step]
        return LINKS[step]

    result = replace(workflow, resource_link=link).run(
        request(), record_progress=lambda progress: saved.append(progress.model_dump())
    )
    assert calls == ["storage", "issue_tracker", "calendar"]
    assert all(result.model_dump()[step]["url"] == url for step, url in LINKS.items())
    # Refresh reads persisted references; neither old nor new results replay writes.
    view = approval_execution_view(
        "run",
        {
            "run_id": "run",
            "state": "succeeded",
            "outcome": result.model_dump(mode="json"),
        },
    )
    assert view and view.result
    assert {step.url for step in view.result.steps} == set(LINKS.values())


def test_failed_link_reads_do_not_fail_or_repeat_successful_writes():
    workflow, calls, *_ = configured_workflow()
    elapsed = 28

    def checkpoint():
        assert elapsed < 30, "Optional metadata exhausted the write deadline"

    def unavailable(step, reference):
        nonlocal elapsed
        elapsed += 3
        raise httpx.ReadTimeout("private provider details")

    result = replace(workflow, resource_link=unavailable).run(
        request(), before_step=checkpoint
    )
    assert calls == ["storage", "issue_tracker", "calendar"]
    assert all("url" not in step for step in result.model_dump().values())


def test_partial_result_keeps_earlier_links(monkeypatch):
    workflow, calls, calendar, *_ = configured_workflow()
    monkeypatch.setattr(
        calendar,
        "create",
        lambda _: (_ for _ in ()).throw(PermissionDeniedError("denied")),
    )
    with pytest.raises(WorkflowFailure) as caught:
        replace(workflow, resource_link=lambda step, _: LINKS[step]).run(request())
    progress = caught.value.result().steps.model_dump()
    assert progress["storage"]["url"] == LINKS["storage"]
    assert progress["issue_tracker"]["url"] == LINKS["issue_tracker"]
    assert "url" not in progress["calendar"]


def test_browser_result_links_and_old_result_fallback():
    workflow, calls, *_ = configured_workflow()
    result = replace(workflow, resource_link=lambda step, _: LINKS[step]).run(request())
    transport = httpx.MockTransport(
        lambda _: httpx.Response(201, json=result.model_dump(mode="json"))
    )
    browser = TestClient(
        create_app(HTTPWorkflowClient("http://127.0.0.1:8000", transport=transport))
    )
    response = post(browser, "execute", review_id=review(browser))
    assert all(f'href="{url}"' in response.text for url in LINKS.values())
    assert response.text.count('rel="noopener noreferrer"') == 3
    assert all(
        f"Open created {name}" in response.text
        for name in ("document", "card", "event")
    )
    from interface.tests.test_web import client_for

    old, _ = client_for()
    assert (
        "A direct link is unavailable"
        in post(old, "execute", review_id=review(old)).text
    )
