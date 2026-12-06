"""Python-rendered web client. Sessions hold disposable presentation state only."""

import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from pydantic import ValidationError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import Response

from app.workflows import ProjectKickoffRequest
from interface.account_client import HTTPAccountClient
from interface.agent_client import HTTPAgentClient, session_agent_client
from interface.clients import (
    AccountClient,
    AccountView,
    AgentClient,
    AgentView,
    Decision,
    ExecutionView,
    HTTPWorkflowClient,
    STEP_LABELS,
    WorkflowClient,
    uncertain_result,
)

ROOT = Path(__file__).parent
FIELDS = (
    ("title", "Event title", "Project kickoff"),
    ("start", "Start time with UTC offset", "2030-01-15T10:00:00-05:00"),
    ("end", "End time with UTC offset", "2030-01-15T10:30:00-05:00"),
    ("document_path", "Document path", "/projects/your-project/kickoff.md"),
    ("issue_title", "Follow-up issue title", "Follow up on kickoff decisions"),
)


@dataclass
class BrowserSession:
    """Short-lived UI draft/results, never authoritative approval or identity."""

    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    touched: float = field(default_factory=time.monotonic)
    values: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    draft: ProjectKickoffRequest | None = None
    review_id: str = ""
    result: ExecutionView | None = None
    executing: bool = False
    notice: str = ""
    team6_notice: str = ""
    workflow: WorkflowClient | None = None
    agent: AgentClient | None = None
    agent_view: AgentView | None = None
    agent_pending: bool = False
    account: AccountClient | None = None
    account_view: AccountView | None = None


def create_app(
    workflow: WorkflowClient | None = None,
    *,
    agent_factory: Callable[[], AgentClient] | None = None,
    account_factory: Callable[[], AccountClient] | None = None,
    session_factory: Callable[
        [str], tuple[WorkflowClient, AgentClient | None, AccountClient | None]
    ]
    | None = None,
    secure_cookie: bool = False,
    demo: bool = False,
    allowed_hosts: list[str] | None = None,
) -> FastAPI:
    """Build an independent UI, with optional per-session agent/account adapters.

    Default mode is a loopback-only, single-test-account manual client. The
    hosting owner must integrate verified per-user adapters before public use.
    """
    api = (
        workflow
        if workflow is not None
        else HTTPWorkflowClient(
            os.getenv("INTERFACE_API_URL", "http://127.0.0.1:8000"),
        )
    )
    application = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=allowed_hosts or ["localhost", "127.0.0.1", "testserver"],
    )
    application.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    templates = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        autoescape=select_autoescape(["html"]),
    )
    sessions: dict[str, BrowserSession] = {}

    def session_for(
        request: Request, *, create: bool = False
    ) -> tuple[str, BrowserSession]:
        now = time.monotonic()
        for key, value in list(sessions.items()):
            if (
                now - value.touched > 1800
                and not value.executing
                and not value.agent_pending
            ):
                del sessions[key]
        key = request.cookies.get("interface_session", "")
        if key not in sessions:
            if not create:
                raise HTTPException(
                    409,
                    "This preview expired. Open the start page. Do not replay a run whose outcome was unconfirmed.",
                )
            if len(sessions) >= 128:
                raise HTTPException(503, "The interface is busy. Please try later.")
            key = secrets.token_urlsafe(32)
            if session_factory:
                session_workflow, session_agent, session_account = session_factory(
                    request.cookies.get("team2_session", "")
                )
            else:
                session_workflow, session_agent, session_account = (
                    api,
                    agent_factory() if agent_factory else None,
                    account_factory() if account_factory else None,
                )
            sessions[key] = BrowserSession(
                workflow=session_workflow,
                agent=session_agent,
                account=session_account,
            )
        sessions[key].touched = now
        return key, sessions[key]

    @application.middleware("http")
    async def security_headers(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' https://accounts.google.com/gsi/client; "
            "frame-src https://accounts.google.com/gsi/; connect-src 'self' "
            "https://accounts.google.com/gsi/; "
            "style-src 'self' https://accounts.google.com/gsi/style; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @application.exception_handler(HTTPException)
    async def request_error(request: Request, error: HTTPException) -> HTMLResponse:
        return HTMLResponse(
            templates.get_template("error.html").render(message=error.detail),
            status_code=error.status_code,
        )

    @application.get("/", response_class=HTMLResponse)
    async def home(request: Request) -> HTMLResponse:
        key, session = session_for(request, create=True)
        response = HTMLResponse(
            templates.get_template("index.html").render(
                session=session,
                fields=FIELDS,
                step_labels=STEP_LABELS,
                demo=demo,
                google_client_id=os.getenv("GOOGLE_SIGNIN_CLIENT_ID", ""),
            )
        )
        response.set_cookie(
            "interface_session",
            key,
            httponly=True,
            samesite="strict",
            secure=secure_cookie,
            max_age=1800,
        )
        return response

    @application.get("/usage", response_class=HTMLResponse)
    async def usage(request: Request) -> HTMLResponse:
        """Render aggregate usage read through the signed-in session's API client."""
        view, message = None, ""
        try:
            _, session = session_for(request)
        except HTTPException:
            session = None
            message = "Open the start page and sign in to view usage."
        if session is not None and session.account is None:
            message = "Account sign-in is not connected in this environment."
        elif session is not None and session.account is not None:
            try:
                view = await session.account.usage()
            except httpx.HTTPError:
                message = "Usage statistics are unavailable right now. Try again later."
            else:
                if view is None:
                    message = "Sign in on the start page to view usage."
        return HTMLResponse(
            templates.get_template("usage.html").render(usage=view, message=message)
        )

    @application.post("/action")
    async def action(request: Request) -> Response:
        _, session = session_for(request)
        if (
            request.headers.get("content-type", "").split(";")[0]
            != "application/x-www-form-urlencoded"
        ):
            raise HTTPException(415, "Please use the interface form.")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 262144:
                raise HTTPException(
                    413,
                    "This interface accepts up to 256 KiB of form text. Shorten the document and review again.",
                )
        try:
            parsed = parse_qs(
                body.decode("utf-8"), keep_blank_values=True, max_num_fields=20
            )
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(
                400, "The form could not be read. Review your inputs."
            ) from None
        if any(len(values) != 1 for values in parsed.values()):
            raise HTTPException(400, "Duplicate form fields are not supported.")
        form = {name: values[0] for name, values in parsed.items()}
        if not secrets.compare_digest(
            form.get("csrf", "").encode(), session.csrf.encode()
        ):
            raise HTTPException(
                403,
                "This form is not valid for your browser session. Reopen the start page.",
            )
        kind = form.get("action", "")
        if session.executing or session.agent_pending:
            raise HTTPException(
                409,
                "A request is already in progress. Wait for its result; do not resend it.",
            )
        session.notice = ""
        session.team6_notice = ""

        if kind == "review":
            if session.result is not None:
                raise HTTPException(
                    409, "Keep the existing result before starting a different kickoff."
                )
            session.draft = None
            session.review_id = ""
            session.values = {
                name: form.get(name, "")
                for name in [*(f[0] for f in FIELDS), "document_content"]
            }
            try:
                session.draft = ProjectKickoffRequest.model_validate(
                    {
                        "event": {
                            key: session.values[key]
                            for key in ("title", "start", "end")
                        },
                        **{
                            key: session.values[key]
                            for key in (
                                "document_path",
                                "document_content",
                                "issue_title",
                            )
                        },
                    }
                )
                session.errors = []
                session.review_id = secrets.token_urlsafe(24)
            except ValidationError as error:
                session.errors = [
                    f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
                    for item in error.errors(include_input=False, include_url=False)
                ]
        elif kind in {"execute", "reject"}:
            if (
                not session.draft
                or not session.review_id
                or not secrets.compare_digest(
                    form.get("review_id", "").encode(), session.review_id.encode()
                )
            ):
                raise HTTPException(
                    409,
                    "This preview was replaced or already used. Review the current values before proceeding.",
                )
            session.review_id = ""
            if kind == "reject":
                session.draft = None
                session.notice = "Changes rejected. Nothing was sent to the API. You can edit the form."
            else:
                session.executing = True
                # Retain uncertainty even if this UI request is interrupted.
                session.result = uncertain_result()
                try:
                    if session.workflow is None:
                        raise HTTPException(503, "The API service is unavailable.")
                    session.result = await session.workflow.kickoff(session.draft)
                finally:
                    session.executing = False
        elif kind == "new":
            session.values, session.errors = {}, []
            session.draft, session.result, session.review_id = None, None, ""
        elif kind in {
            "agent_submit",
            "agent_refresh",
            "approve",
            "reject_proposal",
            "change",
        }:
            if session.agent is None:
                raise HTTPException(
                    503,
                    "The agent service is not connected yet. Use the manual scenario.",
                )
            session.agent_pending = True
            try:
                if kind == "agent_submit":
                    message = form.get("message", "")
                    if not message.strip():
                        raise HTTPException(
                            422, "Describe what you would like help with."
                        )
                    session.agent_view = await session.agent.submit(message)
                elif kind == "agent_refresh":
                    if session.agent_view is None:
                        raise HTTPException(409, "There is no agent run to refresh.")
                    session.agent_view = await session.agent.refresh(
                        session.agent_view.run_id
                    )
                else:
                    view = session.agent_view
                    if (
                        not view
                        or view.state != "awaiting approval"
                        or view.proposal is None
                    ):
                        raise HTTPException(
                            409, "There is no current proposal awaiting a decision."
                        )
                    proposal = view.proposal
                    if (
                        form.get("proposal_id") != proposal.proposal_id
                        or form.get("digest") != proposal.digest
                    ):
                        raise HTTPException(
                            409,
                            "The proposal changed. Review the latest version before deciding.",
                        )
                    decision: Decision = (
                        "reject"
                        if kind == "reject_proposal"
                        else "change"
                        if kind == "change"
                        else "approve"
                    )
                    if decision not in view.available_decisions:
                        raise HTTPException(
                            409,
                            "This decision is not available for the current proposal.",
                        )
                    # Disable local replay before awaiting a possibly uncertain response.
                    session.agent_view = AgentView(
                        view.run_id,
                        "executing",
                        "Waiting for the service to confirm your decision.",
                    )
                    session.agent_view = await session.agent.decide(
                        view.run_id,
                        proposal.proposal_id,
                        proposal.digest,
                        decision,
                        form.get("clarification", ""),
                    )
            except ValueError:
                if session.agent_view:
                    session.agent_view = AgentView(
                        session.agent_view.run_id,
                        "uncertain",
                        "The proposal or session is no longer current. Refresh status before deciding again.",
                    )
                session.notice = "Could not confirm the current proposal or session."
            except httpx.HTTPError:
                if session.agent_view:
                    session.agent_view = AgentView(
                        session.agent_view.run_id,
                        "uncertain",
                        "The agent response was lost. Refresh status; do not approve again.",
                    )
                session.notice = "The agent could not confirm the request. Refresh its status before taking another action."
            finally:
                session.agent_pending = False
        elif kind in {
            "account_status",
            "select_storage",
            "connect_team6",
            "disconnect_team6",
            "sign_in",
            "reconnect",
            "disconnect",
            "target",
            "logout",
        }:
            if session.account is None:
                raise HTTPException(
                    503,
                    "Account sign-in and connection management are not integrated yet.",
                )
            try:
                if kind == "account_status":
                    session.account_view = await session.account.status()
                elif kind in {"connect_team6", "disconnect_team6"}:
                    if not session.account_view or not session.account_view.signed_in:
                        raise HTTPException(
                            409, "Sign in before connecting Google Cloud."
                        )
                    if kind == "disconnect_team6":
                        session.account_view = await session.account.disconnect_bucket()
                    else:
                        try:
                            authorization_url = await session.account.authorize_bucket(
                                form.get("bucket", "").strip()
                            )
                        except httpx.HTTPStatusError as exc:
                            if exc.response.status_code in {400, 422}:
                                session.team6_notice = "Enter an existing bucket name without gs:// or a file path."
                            else:
                                raise
                        else:
                            return HTMLResponse(
                                templates.get_template("connect.html").render(
                                    authorization_url=authorization_url,
                                    provider_label="Google Cloud Storage",
                                )
                            )
                elif kind == "select_storage":
                    if (
                        session.account_view is None
                        or not session.account_view.signed_in
                    ):
                        raise HTTPException(
                            409, "Sign in before selecting document storage."
                        )
                    choice = form.get("implementation", "")
                    if choice not in {"dropbox", "team6"}:
                        raise HTTPException(
                            422, "Select a supported document storage provider."
                        )
                    previous = session.account_view.storage_implementation
                    session.account_view = await session.account.select_storage(choice)
                    if choice == "team6" and not session.account_view.team6_bucket:
                        session.notice = "Team 6 selected. Connect your Google Cloud bucket before starting a kickoff."
                    elif choice != previous:
                        session.notice = "Document storage changed. Request a new proposal before approving a kickoff."
                elif kind == "sign_in":
                    credential = form.get("credential", "")
                    if not credential:
                        raise HTTPException(
                            422, "Google sign-in did not return a credential."
                        )
                    session.account_view = await session.account.sign_in(credential)
                elif kind == "logout":
                    session.account_view = await session.account.logout()
                else:
                    if (
                        session.account_view is None
                        or not session.account_view.signed_in
                        or form.get("provider")
                        not in {
                            item.provider for item in session.account_view.connections
                        }
                    ):
                        raise HTTPException(
                            409,
                            "Refresh your account status before changing a connection.",
                        )
                    provider = form.get("provider", "")
                    if kind == "reconnect":
                        authorization_url = await session.account.authorize(provider)
                        return HTMLResponse(
                            templates.get_template("connect.html").render(
                                authorization_url=authorization_url,
                                provider_label={
                                    "calendar": "Calendar",
                                    "issue_tracker": "Trello",
                                    "storage": "Dropbox",
                                }.get(provider.lower(), provider),
                            )
                        )
                    if kind == "target":
                        target = form.get("target", "")
                        if not target:
                            raise HTTPException(422, "Enter the provider destination.")
                        session.account_view = await session.account.update_target(
                            provider, target
                        )
                    else:
                        session.account_view = await session.account.disconnect(
                            provider
                        )
            except (httpx.HTTPError, ValueError):
                session.account_view = None
                session.notice = "Account status is unavailable. Refresh status before changing a connection."
        else:
            raise HTTPException(400, "Unknown interface action.")
        response = RedirectResponse(
            "/#account"
            if kind in {"select_storage", "connect_team6", "disconnect_team6"}
            else "/",
            status_code=303,
        )
        if kind in {"sign_in", "logout"}:
            session.agent_view = None
            if isinstance(session.agent, HTTPAgentClient):
                session.agent.reset()
        if kind == "sign_in" and session.account is not None:
            response.set_cookie(
                "team2_session",
                session.account.session_token(),
                httponly=True,
                samesite="strict",
                secure=secure_cookie,
                max_age=3600,
            )
        elif kind == "logout":
            response.delete_cookie(
                "team2_session",
                httponly=True,
                samesite="strict",
                secure=secure_cookie,
            )
        return response

    return application


def create_environment_app() -> FastAPI:
    """Compose the UI from environment settings without inventing service APIs."""
    api_url = os.getenv("INTERFACE_API_URL", "http://127.0.0.1:8000")
    agent_url = os.getenv("INTERFACE_AGENT_URL", "").strip()
    configured_hosts = os.getenv("INTERFACE_ALLOWED_HOSTS", "").strip()
    allowed_hosts = (
        [host.strip() for host in configured_hosts.split(",") if host.strip()]
        if configured_hosts
        else None
    )
    if allowed_hosts and any(
        not re.fullmatch(r"[A-Za-z0-9.-]+", host) for host in allowed_hosts
    ):
        raise ValueError("INTERFACE_ALLOWED_HOSTS must contain hostnames only")

    def configured_session(
        token: str,
    ) -> tuple[WorkflowClient, AgentClient | None, AccountClient | None]:
        account = HTTPAccountClient(api_url, token=token)
        workflow = HTTPWorkflowClient(api_url, account.session_token)
        agent = session_agent_client(agent_url, api_url, account) if agent_url else None
        return workflow, agent, account

    return create_app(
        session_factory=configured_session,
        secure_cookie=os.getenv("INTERFACE_SECURE_COOKIE") == "1",
        allowed_hosts=allowed_hosts,
    )


app = create_environment_app()
