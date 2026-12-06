"""Prove delivery failure gates and disposable smoke cleanup without credentials."""

import json
from pathlib import Path
import re
from unittest.mock import Mock

import httpx
import pytest

from scripts.deploy_render import deploy_image, main
from scripts.smoke_calendar import smoke_calendar

IMAGE = "ghcr.io/airbus-a330/ospsd-team-2@sha256:" + "a" * 64


def calendar_transport(calls: list[str], *, failure: str = "") -> httpx.MockTransport:
    """Model an external Calendar API and bounded failures at the HTTP boundary."""
    stored: dict[str, str] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        operation = request.method + " " + request.url.path
        calls.append(operation)
        if request.url.path == "/readyz":
            return httpx.Response(200)
        if request.method == "POST":
            stored.update(json.loads(request.content))
            stored["id"] = "owned-event"
            if failure == "lost_create":
                raise httpx.ReadTimeout("synthetic lost write response")
            payload = {**stored, "title": None} if failure == "bad_create" else stored
            return httpx.Response(201, json=payload)
        if request.method == "PUT":
            if failure == "replace":
                return httpx.Response(503)
            stored.update(json.loads(request.content))
        if request.method == "DELETE":
            if failure == "cleanup":
                return httpx.Response(503)
            if stored:
                stored.clear()
                return httpx.Response(204)
        if not stored:
            return httpx.Response(
                404, json={"error": {"code": "not_found", "retryable": False}}
            )
        return httpx.Response(200, json=stored)

    return httpx.MockTransport(handle)


def test_smoke_checks_full_shared_workflow_and_confirms_cleanup() -> None:
    calls: list[str] = []
    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://calendar.example", transport=calendar_transport(calls)
    ) as client:
        smoke_calendar(client, report)
    assert report == {"smoke": "passed", "cleanup": "confirmed"}
    assert calls == [
        "GET /readyz",
        "POST /events",
        "GET /events/owned-event",
        "PUT /events/owned-event",
        "GET /events/owned-event",
        "DELETE /events/owned-event",
        "GET /events/owned-event",
        "DELETE /events/owned-event",
        "DELETE /events/owned-event",
        "GET /events/owned-event",
    ]


@pytest.mark.parametrize("failure", ["bad_create", "replace"])
def test_smoke_cleans_up_returned_id_after_contract_failure(failure: str) -> None:
    calls: list[str] = []
    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://calendar.example",
        transport=calendar_transport(calls, failure=failure),
    ) as client:
        with pytest.raises((ValueError, RuntimeError)):
            smoke_calendar(client, report)
    assert report == {"cleanup": "confirmed"}
    assert calls[-2:] == ["DELETE /events/owned-event", "GET /events/owned-event"]
    assert calls.count("POST /events") == 1


def test_smoke_never_retries_an_uncertain_create() -> None:
    calls: list[str] = []
    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://calendar.example",
        transport=calendar_transport(calls, failure="lost_create"),
    ) as client:
        with pytest.raises(httpx.ReadTimeout):
            smoke_calendar(client, report)
    assert report == {"cleanup": "unknown_create_outcome"}
    assert calls == ["GET /readyz", "POST /events"]


def test_smoke_cleanup_failure_blocks_success() -> None:
    calls: list[str] = []
    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://calendar.example",
        transport=calendar_transport(calls, failure="cleanup"),
    ) as client:
        with pytest.raises(RuntimeError, match="Cleanup failed"):
            smoke_calendar(client, report)
    assert report == {"cleanup": "failed"}


@pytest.mark.parametrize(
    "status",
    [
        "live",
        "build_failed",
        "update_failed",
        "pre_deploy_failed",
        "canceled",
        "deactivated",
    ],
)
@pytest.mark.parametrize("acknowledgment", [201, 202])
def test_render_waits_for_the_requested_digest_deployment(
    status: str,
    acknowledgment: int,
) -> None:
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "POST":
            return httpx.Response(acknowledgment, json={"id": "dep-controlled"})
        return httpx.Response(200, json={"status": status})

    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://api.render.com", transport=httpx.MockTransport(handle)
    ) as client:
        if status == "live":
            deploy_image(client, "srv-controlled", IMAGE, report)
            assert report["platform"] == "live"
            assert "outcome" not in report  # Smoke is still required.
        else:
            with pytest.raises(RuntimeError, match="Render deployment failed"):
                deploy_image(client, "srv-controlled", IMAGE, report)
            assert report["platform"] == "accepted"
    assert report["deploy_status"] == status
    requested = json.loads(calls[0].content)["imageUrl"]
    assert re.fullmatch(
        "ghcr.io/airbus-a330/ospsd-team-2:delivery-[0-9a-f]{32}@sha256:" + "a" * 64,
        requested,
    )
    assert report["request_image"] == requested
    assert str(calls[1].url).endswith("/srv-controlled/deploys/dep-controlled")
    assert len(calls) == 2


def test_render_does_not_resubmit_an_uncertain_deployment() -> None:
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ReadTimeout("lost acknowledgement")

    with httpx.Client(
        base_url="https://api.render.com", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(httpx.ReadTimeout):
            deploy_image(client, "srv-controlled", IMAGE, {})
    assert len(calls) == 1


def test_render_retries_with_digest_when_tagged_digest_is_rejected() -> None:
    submitted: list[str] = []
    calls: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.method == "POST":
            submitted.append(json.loads(request.content)["imageUrl"])
            if len(submitted) == 1:
                return httpx.Response(400, json={"message": "invalid imageUrl"})
            return httpx.Response(201, json={"id": "dep-controlled"})
        return httpx.Response(200, json={"status": "live"})

    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://api.render.com", transport=httpx.MockTransport(handle)
    ) as client:
        deploy_image(client, "srv-controlled", IMAGE, report)
    assert len(submitted) == 2
    assert submitted[0].startswith("ghcr.io/airbus-a330/ospsd-team-2:delivery-")
    assert submitted[0].endswith("@" + IMAGE.split("@")[1])
    assert submitted[1] == IMAGE
    assert report["request_image"] == IMAGE
    assert str(calls[-1].url).endswith("/srv-controlled/deploys/dep-controlled")


@pytest.mark.parametrize("final_status", ["live", "update_failed"])
def test_empty_queued_response_resolves_exact_request_and_monitors_it(
    monkeypatch: pytest.MonkeyPatch,
    final_status: str,
) -> None:
    from scripts import deploy_render

    monkeypatch.setattr(deploy_render.time, "sleep", lambda _: None)
    submitted: list[str] = []
    polled: list[str] = []
    listings = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal listings
        if request.method == "POST":
            submitted.append(json.loads(request.content)["imageUrl"])
            return httpx.Response(202)  # Render may return no deployment object.
        if request.url.path.endswith("/deploys"):
            listings += 1
            # Neither an old live release nor a concurrent deployment of the
            # same digest is evidence that this request has become live.
            rows = [
                {
                    "deploy": {
                        "id": "dep-old",
                        "image": {"ref": IMAGE},
                        "status": "live",
                    }
                },
                {
                    "deploy": {
                        "id": "dep-other",
                        "image": {"ref": IMAGE.replace("@", ":other@")},
                        "status": "live",
                    }
                },
            ]
            if listings > 1:
                rows.append(
                    {
                        "deploy": {
                            "id": "dep-ours",
                            "image": {"ref": submitted[0]},
                            "status": "queued",
                        }
                    }
                )
            return httpx.Response(200, json=rows)
        polled.append(request.url.path)
        return httpx.Response(
            200, json={"status": "queued" if len(polled) == 1 else final_status}
        )

    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://api.render.com", transport=httpx.MockTransport(handle)
    ) as client:
        if final_status == "live":
            deploy_image(client, "srv-controlled", IMAGE, report)
        else:
            with pytest.raises(RuntimeError, match="Render deployment failed"):
                deploy_image(client, "srv-controlled", IMAGE, report)
    assert len(submitted) == 1
    assert submitted[0].startswith("ghcr.io/airbus-a330/ospsd-team-2:delivery-")
    assert submitted[0].endswith("@" + IMAGE.split("@")[1])
    assert listings == 2
    assert polled == ["/v1/services/srv-controlled/deploys/dep-ours"] * 2
    assert report["deploy_id"] == "dep-ours"
    assert report["platform"] == ("live" if final_status == "live" else "accepted")
    assert "outcome" not in report  # Full delivery must still smoke and clean up.


@pytest.mark.parametrize("ambiguous", [False, True])
def test_queued_discovery_checks_all_pages_before_selecting_a_match(
    ambiguous: bool,
) -> None:
    submitted: list[str] = []
    queries: list[dict[str, str]] = []
    polled: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            submitted.append(json.loads(request.content)["imageUrl"])
            return httpx.Response(202)
        if request.url.path.endswith("/deploys"):
            cursor = request.url.params.get("cursor")
            queries.append(dict(request.url.params))
            if not cursor:
                rows: list[dict[str, object]] = [
                    {"deploy": {"id": f"dep-old{i}"}, "cursor": f"cursor{i}"}
                    for i in range(100)
                ]
                rows[0]["deploy"] = {"id": "dep-ours", "image": {"ref": submitted[0]}}
                return httpx.Response(200, json=rows)
            return httpx.Response(
                200,
                json=[
                    {"deploy": {"id": "dep-duplicate", "image": {"ref": submitted[0]}}}
                ]
                if ambiguous
                else [],
            )
        polled.append(request.url.path)
        return httpx.Response(200, json={"status": "live"})

    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://api.render.com", transport=httpx.MockTransport(handle)
    ) as client:
        if ambiguous:
            with pytest.raises(
                RuntimeError, match="Ambiguous queued deployment identity"
            ):
                deploy_image(client, "srv-controlled", IMAGE, report)
            assert report["candidate_deploy_ids"] == ["dep-duplicate", "dep-ours"]
            assert "deploy_id" not in report
            assert not polled
        else:
            deploy_image(client, "srv-controlled", IMAGE, report)
            assert report["deploy_id"] == "dep-ours"
            assert polled == ["/v1/services/srv-controlled/deploys/dep-ours"]
    assert queries == [
        {"limit": "100"},
        {"limit": "100", "cursor": "cursor99"},
    ]
    assert len(submitted) == 1


@pytest.mark.parametrize("body", [b"", b"Queued", b"{}", b"null"])
def test_unresolved_queued_request_times_out_without_resubmission_or_wrong_smoke(
    body: bytes,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts import deploy_render

    ticks = iter([0, 1, 2, 901])
    monkeypatch.setattr(deploy_render.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(deploy_render.time, "sleep", lambda _: None)
    methods: list[str] = []

    def handle(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        if request.method == "POST":
            return httpx.Response(202, content=body)
        # A normalized reference or an earlier live deployment of the digest
        # cannot prove which request was queued; retain reconciliation evidence.
        return httpx.Response(
            200,
            json=[
                {"deploy": {"id": "dep-old", "image": {"ref": IMAGE}, "status": "live"}}
            ],
        )

    report: dict[str, object] = {}
    with httpx.Client(
        base_url="https://api.render.com", transport=httpx.MockTransport(handle)
    ) as client:
        with pytest.raises(RuntimeError, match="Queued deployment discovery timed out"):
            deploy_image(client, "srv-controlled", IMAGE, report)
    assert methods == ["POST", "GET"]
    assert report["reconciliation_required"] is True
    assert report["deployment_tracking"] == "awaiting_id"
    assert str(report["request_image"]).endswith("@" + IMAGE.split("@")[1])
    assert "deploy_id" not in report
    assert report["platform"] == "accepted"


@pytest.mark.parametrize(
    "failure", ["", "replace", "cleanup", "wrong_service", "bad_token"]
)
@pytest.mark.parametrize("acknowledgment", [201, 202])
def test_delivery_records_success_only_after_smoke_and_cleanup(
    failure: str,
    acknowledgment: int,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from scripts import deploy_render

    evidence = tmp_path / "delivery.json"
    monkeypatch.setattr(
        "sys.argv", ["deploy", "--image", IMAGE, "--evidence", str(evidence)]
    )
    for name, value in {
        "RENDER_SERVICE_ID": "srv-controlled",
        "RENDER_API_KEY": "secret-render-token",
        "CALENDAR_API_TOKEN": "secret-calendar-token" * 2,
        "CALENDAR_BASE_URL": "https://calendar.example",
    }.items():
        monkeypatch.setenv(name, value)
    if failure == "bad_token":
        monkeypatch.setenv("CALENDAR_API_TOKEN", "short")
    original_client = httpx.Client
    calls: list[str] = []
    render_calls: list[str] = []
    submitted: list[str] = []

    def render_handler(request: httpx.Request) -> httpx.Response:
        render_calls.append(request.method)
        if request.url.path == "/v1/services/srv-controlled":
            return httpx.Response(
                200,
                json={
                    "serviceDetails": {
                        "url": "https://different.example"
                        if failure == "wrong_service"
                        else "https://calendar.example"
                    }
                },
            )
        if request.method == "POST":
            submitted.append(json.loads(request.content)["imageUrl"])
            if acknowledgment == 202:
                return httpx.Response(202)
            return httpx.Response(201, json={"id": "dep-controlled"})
        if request.url.path.endswith("/deploys"):
            return httpx.Response(
                200,
                json=[
                    {"deploy": {"id": "dep-controlled", "image": {"ref": submitted[0]}}}
                ],
            )
        return httpx.Response(200, json={"status": "live"})

    def client_factory(**kwargs: object) -> httpx.Client:
        if kwargs["base_url"] == "https://api.render.com":
            return original_client(
                base_url="https://api.render.com",
                transport=httpx.MockTransport(render_handler),
            )
        return original_client(
            base_url="https://calendar.example",
            transport=calendar_transport(calls, failure=failure),
        )

    monkeypatch.setattr(deploy_render.httpx, "Client", client_factory)
    if failure:
        with pytest.raises(SystemExit, match="Delivery failed"):
            main()
    else:
        main()
    result = json.loads(evidence.read_text())
    assert result["outcome"] == ("failed" if failure else "successful")
    assert result["image"] == IMAGE
    assert result.get("reconciliation_required", False) is bool(
        failure in ("replace", "cleanup")
    )
    if failure in ("wrong_service", "bad_token"):
        assert "deploy_id" not in result
        assert "POST" not in render_calls
        assert not calls
        assert result["cleanup"] == "not_started"
    else:
        assert result["deploy_id"] == "dep-controlled"
        assert result["cleanup"] == ("failed" if failure == "cleanup" else "confirmed")
    retained = evidence.read_text() + evidence.with_suffix(".yaml").read_text()
    captured = capsys.readouterr()
    for private in (
        "secret-render-token",
        "secret-calendar-token",
        "owned-event",
        "OSPSD delivery smoke",
    ):
        assert private not in retained + captured.out + captured.err


def test_agent_delivery_uses_same_digest_and_requires_health(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import deploy_render

    evidence = tmp_path / "agent-delivery.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "deploy",
            "--image",
            IMAGE,
            "--health-path",
            "/healthz",
            "--evidence",
            str(evidence),
        ],
    )
    for name, value in {
        "RENDER_SERVICE_ID": "srv-agent",
        "RENDER_API_KEY": "private-render-token",
        "CALENDAR_BASE_URL": "https://agent.example",
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("CALENDAR_API_TOKEN", raising=False)
    original_client = httpx.Client
    submitted: list[str] = []

    def render_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/services/srv-agent":
            return httpx.Response(
                200, json={"serviceDetails": {"url": "https://agent.example"}}
            )
        if request.method == "POST":
            submitted.append(json.loads(request.content)["imageUrl"])
            return httpx.Response(201, json={"id": "dep-agent"})
        return httpx.Response(200, json={"status": "live"})

    def client_factory(**kwargs: object) -> httpx.Client:
        base_url = str(kwargs["base_url"])
        transport = (
            httpx.MockTransport(render_handler)
            if base_url == "https://api.render.com"
            else httpx.MockTransport(
                lambda request: httpx.Response(
                    200 if request.url.path == "/healthz" else 404
                )
            )
        )
        return original_client(base_url=base_url, transport=transport)

    monkeypatch.setattr(deploy_render.httpx, "Client", client_factory)
    main()
    result = json.loads(evidence.read_text())
    assert submitted and submitted[0].endswith("@" + IMAGE.split("@")[1])
    assert result["image"] == IMAGE
    assert result["deploy_id"] == "dep-agent"
    assert result["deploy_status"] == "live"
    assert result["health"] == "passed"
    assert result["smoke"] == result["cleanup"] == "not_applicable"
    assert result["outcome"] == "successful"


@pytest.mark.parametrize(
    "failure", ["denied", "fallback", "timeout", "terminal", "unknown", "poll_deadline"]
)
def test_delivery_failure_diagnostics_are_sanitized(
    failure: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import deploy_render

    evidence = tmp_path / "delivery.json"
    monkeypatch.setattr(
        "sys.argv", ["deploy", "--image", IMAGE, "--evidence", str(evidence)]
    )
    private = "sensitive-response-and-credential"
    for name, value in {
        "RENDER_SERVICE_ID": "srv-controlled",
        "RENDER_API_KEY": private,
        "CALENDAR_API_TOKEN": private * 2,
        "CALENDAR_BASE_URL": "https://calendar.example",
    }.items():
        monkeypatch.setenv(name, value)
    original_client = httpx.Client
    posts = 0
    if failure == "poll_deadline":
        clock = iter((0.0, 901.0))
        monkeypatch.setattr(deploy_render, "time", Mock(monotonic=lambda: next(clock)))

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal posts
        if request.url.path.endswith("/dep-controlled"):
            if failure == "poll_deadline":
                return httpx.Response(200, json={"status": "update_in_progress"})
            return httpx.Response(
                200,
                json={
                    "status": "update_failed" if failure == "terminal" else private,
                    "message": private,
                },
            )
        if request.method == "GET":
            return httpx.Response(
                200, json={"serviceDetails": {"url": "https://calendar.example"}}
            )
        posts += 1
        if failure in ("terminal", "unknown", "poll_deadline"):
            return httpx.Response(201, json={"id": "dep-controlled"})
        if failure == "timeout":
            raise httpx.ReadTimeout(private, request=request)
        status = 422 if failure == "fallback" and posts == 1 else 403
        return httpx.Response(status, text=private, headers={"X-Secret": private})

    def factory(**kwargs: object) -> httpx.Client:
        return original_client(
            base_url="https://api.render.com", transport=httpx.MockTransport(handler)
        )

    monkeypatch.setattr(deploy_render.httpx, "Client", factory)
    with pytest.raises(SystemExit) as caught:
        main()
    result = json.loads(evidence.read_text())
    if failure in ("terminal", "unknown", "poll_deadline"):
        assert result["failure_stage"] == "deploy_poll"
        assert result["http_status"] == 200
        assert result["deploy_id"] == "dep-controlled"
        assert result["image"] == IMAGE
        assert result["outcome"] == "failed"
        assert result["smoke"] == "not_passed"
        if failure == "terminal":
            assert result["deploy_status"] == "update_failed"
            assert result["error_category"] == "render_deploy_failed"
        elif failure == "poll_deadline":
            assert result["deploy_status"] == "update_in_progress"
            assert result["error_category"] == "timeout"
        else:
            assert "deploy_status" not in result
        assert private not in evidence.read_text() + str(caught.value)
        return
    expected_stage = (
        "deploy_request_fallback" if failure == "fallback" else "deploy_request"
    )
    assert result["failure_stage"] == expected_stage
    assert f"stage={expected_stage}" in str(caught.value)
    assert result["error_category"] == (
        "timeout" if failure == "timeout" else "validation_failed"
    )
    if failure == "timeout":
        assert "http_status" not in result  # Not the preceding GET's 200.
        assert "http_status=none" in str(caught.value)
    else:
        assert result["http_status"] == 403
        assert "http_status=403" in str(caught.value)
    if failure == "fallback":
        assert result["initial_deploy_http_status"] == 422
    assert posts == (2 if failure == "fallback" else 1)
    assert private not in evidence.read_text() + str(caught.value)


@pytest.mark.parametrize("failure", ["", "exchange", "replace", "revoke"])
def test_oidc_delivery_waits_for_health_and_requires_cleanup_and_revocation(
    failure, monkeypatch, tmp_path, capsys
):
    from scripts import deploy_render

    evidence = tmp_path / "delivery.json"
    monkeypatch.setattr(
        "sys.argv", ["deploy", "--image", IMAGE, "--evidence", str(evidence)]
    )
    for key, value in {
        "SMOKE_AUTH_MODE": "oidc",
        "RENDER_SERVICE_ID": "srv-controlled",
        "RENDER_API_KEY": "test-render",
        "CALENDAR_BASE_URL": "https://calendar.example",
        "ACTIONS_ID_TOKEN_REQUEST_URL": "https://runner.example/token?api-version=2",
        "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "runner-test-token",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("CALENDAR_API_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assertion = "header.test.signature"
    session = "ci." + "A" * 43
    order = []
    crud = calendar_transport([], failure=failure)

    def handle(request):
        path = request.url.path
        order.append((request.method, path))
        if request.url.host == "api.render.com":
            if path.endswith("srv-controlled"):
                return httpx.Response(
                    200, json={"serviceDetails": {"url": "https://calendar.example"}}
                )
            if request.method == "POST":
                return httpx.Response(201, json={"id": "dep-test"})
            return httpx.Response(200, json={"status": "live"})
        if path == "/readyz":
            assert "authorization" not in request.headers
            return httpx.Response(200)
        if request.url.host == "runner.example":
            assert request.url.params["api-version"] == "2"
            assert (
                request.url.params["audience"] == "ospsd-team-2:ms2:delivery:production"
            )
            assert request.headers["authorization"] == "Bearer runner-test-token"
            return httpx.Response(200, json={"value": assertion})
        if path == "/auth/ci/session" and request.method == "POST":
            assert request.headers["authorization"] == "Bearer " + assertion
            return httpx.Response(
                401 if failure == "exchange" else 200, json={"access_token": session}
            )
        assert request.headers["authorization"] == "Bearer " + session
        if path == "/auth/ci/session":
            return httpx.Response(503 if failure == "revoke" else 204)
        return crud.handle_request(request)

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: real_client(**kwargs, transport=httpx.MockTransport(handle)),
    )
    if failure:
        with pytest.raises(SystemExit):
            deploy_render.main()
    else:
        deploy_render.main()
    report = json.loads(evidence.read_text())
    assert report["outcome"] == ("failed" if failure else "successful")
    assert (
        order.index(("GET", "/readyz"))
        < order.index(("GET", "/token"))
        < order.index(("POST", "/auth/ci/session"))
    )
    if failure == "exchange":
        assert report["failure_stage"] == "ci_session_exchange"
        assert report["http_status"] == 401
        assert "session_revocation" not in report and report["cleanup"] == "not_started"
        assert ("POST", "/events") not in order
    else:
        assert order[-1] == ("DELETE", "/auth/ci/session")
        assert report["cleanup"] == "confirmed"
        assert report["session_revocation"] == (
            "unconfirmed" if failure == "revoke" else "confirmed"
        )
    captured = capsys.readouterr()
    for value in (assertion, session, "runner-test-token", "test-render"):
        assert value not in evidence.read_text() + captured.out + captured.err
