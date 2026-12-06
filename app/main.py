"""FastAPI application entry point for the Calendar service."""

from calendar_contract import CalendarError
from app.database import configured_database, production_database
from dataclasses import replace
from app.ci_identity import router as ci_router
import base64
import os
import time
from collections.abc import Callable
from collections.abc import Iterator
from contextlib import AbstractContextManager

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api.routes import router
from app.connection_http import router as connection_router
from app.identity import IdentityStore
from app.identity_http import identity, identity_from_store, router as identity_router
from app.approval_api import create_approval_app
from app.approvals import ApprovalRejected, ApprovalStore
from app.kickoff_execution import KickoffActions
from app.provider_connections import (
    ProviderConnection,
    ProviderConnectionStore,
)
from app.oauth_state import OAuthStateStore
from app.workflow_composition import get_project_kickoff_workflow
from app.user_workflow import (
    UserWorkflowResolver,
    configured_resolver,
    resolve_connection,
)
from app.user_providers import user_calendar_provider, user_trello_issue_creator
from app.providers import EventProvider
from app.rate_limits import install_limits
from app.telemetry.http import CalendarTelemetryMiddleware
from app.telemetry.runtime import telemetry_lifespan
from app.composition import get_event_provider
from app.errors import (
    InvalidInputError,
    NotFoundError,
    PermissionDeniedError,
    ProviderFailureError,
    ProviderUnavailableError,
)
from app.http_errors import (
    http_error_response,
    request_validation_error_response,
    service_error_response,
    workflow_failure_response,
)
from app.usage_stats import RunActivity, UsageSummary, usage_summary
from app.workflows import IssueCreator, ProjectKickoffWorkflow, WorkflowFailure


def create_app(
    *,
    connections: ProviderConnectionStore | None = None,
    issue_builder: Callable[[ProviderConnection], AbstractContextManager[IssueCreator]]
    | None = None,
    dropbox_app_key: str = "",
    dropbox_app_secret: str = "",
    approval_store: ApprovalStore | None = None,
    owns_run: Callable[[str, str], bool] | None = None,
    allow_test_credential_registration: bool = False,
    oauth_states: OAuthStateStore | None = None,
    usage_runs: RunActivity | None = None,
    usage_clock: Callable[[], float] = time.time,
) -> FastAPI:
    """Create the HTTP application and register routes and error handlers."""
    application = FastAPI(lifespan=telemetry_lifespan)
    application.state.approved_execution_ready = False
    application.state.allow_test_credential_registration = (
        allow_test_credential_registration
    )
    shared = production_database()
    application.state.shared_database = shared
    database = configured_database("IDENTITY_DATABASE", shared)
    application.state.identity_store = IdentityStore(database) if database else None
    connection_database = configured_database("PROVIDER_CONNECTION_DATABASE", shared)
    encoded_key = os.getenv("PROVIDER_ENCRYPTION_KEY")
    if connections is None and connection_database and encoded_key:
        key = base64.b64decode(encoded_key, altchars=b"-_", validate=True)
        if len(key) != 32:
            raise ValueError("PROVIDER_ENCRYPTION_KEY must encode 32 bytes")
        connections = ProviderConnectionStore(connection_database, key)
    application.state.connection_store = connections
    if oauth_states is None and connection_database and encoded_key:
        oauth_states = OAuthStateStore(
            connection_database,
            base64.b64decode(encoded_key, altchars=b"-_", validate=True),
        )
    application.state.oauth_states = oauth_states
    dropbox_app_key = dropbox_app_key or os.getenv("DROPBOX_APP_KEY", "")
    dropbox_app_secret = dropbox_app_secret or os.getenv("DROPBOX_APP_SECRET", "")
    if connections is not None:
        application.state.workflow_resolver = configured_resolver(
            connections,
            dropbox_app_key=dropbox_app_key,
            dropbox_app_secret=dropbox_app_secret,
            issue_builder=issue_builder or user_trello_issue_creator,
        )

    approval_path = configured_database("APPROVAL_DATABASE", shared)
    if approval_store is None and approval_path:
        approval_store = ApprovalStore(approval_path)
    run_database = configured_database("AGENT_STATE_DATABASE", shared)
    if (owns_run is None or usage_runs is None) and run_database:
        from agent_service.store import SQLiteRunStore

        run_store = SQLiteRunStore(run_database)

        def persisted_run_owner(owner: str, run_id: str) -> bool:
            return run_store.owns_run(run_id, owner)

        owns_run = owns_run or persisted_run_owner
        usage_runs = usage_runs or run_store

    @application.get("/usage/summary")
    def read_usage_summary(
        days: int = Query(default=14, ge=1, le=90), owner: str = Depends(identity)
    ) -> UsageSummary:
        """Return aggregate-only usage; any signed-in user may read the counts."""
        del owner
        if usage_runs is None or approval_store is None:
            raise HTTPException(status_code=503, detail="Usage statistics unavailable")
        return usage_summary(usage_runs, approval_store, now=usage_clock(), days=days)

    @application.get("/runs/{run_id}/calendar")
    def verify_run_calendar(
        run_id: str, owner: str = Depends(identity)
    ) -> dict[str, object]:
        """Verify only a Calendar reference recorded by an owned kickoff."""
        if approval_store is None or owns_run is None:
            raise HTTPException(status_code=503, detail="Run verification unavailable")
        if not owns_run(owner, run_id):
            raise HTTPException(status_code=404, detail="Run unavailable")
        try:
            record = approval_store.latest_for_run(owner, run_id)
        except ApprovalRejected:
            raise HTTPException(status_code=404, detail="Run unavailable") from None
        outcome = record.get("outcome")
        calendar = outcome.get("calendar") if isinstance(outcome, dict) else None
        event = calendar.get("event") if isinstance(calendar, dict) else None
        event_id = event.get("id") if isinstance(event, dict) else None
        if not isinstance(event_id, str) or not event_id:
            raise HTTPException(
                status_code=409, detail="No confirmed Calendar reference"
            )
        store = application.state.connection_store
        try:
            if not isinstance(store, ProviderConnectionStore):
                raise LookupError("Connection store unavailable")
            connection = resolve_connection(store, owner, "calendar")
        except LookupError:
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable; reconnect"
            ) from None
        with user_calendar_provider(connection) as provider:
            return {
                "run_id": run_id,
                "calendar": provider.get_event(event_id).model_dump(mode="json"),
                "state": record["state"],
            }

    resolver = getattr(application.state, "workflow_resolver", None)
    if (
        isinstance(resolver, UserWorkflowResolver)
        and approval_store is not None
        and owns_run is not None
    ):

        def permission(owner: str, connection_set_id: str) -> None:
            if not resolver.permission(owner, connection_set_id):
                raise PermissionError("Connection set unavailable")

        def approval_identity(request: Request) -> str:
            return identity_from_store(request, application.state.identity_store)

        approved = create_approval_app(
            approval_store,
            approval_identity,
            KickoffActions(permission, resolver.workflow),
            owns_run=owns_run,
            storage_destination=connections.storage_destination
            if connections
            else None,
        )
        application.mount("/approved", approved)
        application.state.approved_execution_ready = True

    def user_provider(
        request: Request, owner: str = Depends(identity)
    ) -> Iterator[EventProvider]:
        store = getattr(request.app.state, "connection_store", None)
        if not isinstance(store, ProviderConnectionStore):
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable"
            )
        selected_set = request.headers.get("X-Connection-Set")
        if selected_set is not None and not store.permission(owner, selected_set):
            raise HTTPException(status_code=404, detail="Connection unavailable")
        try:
            connection = resolve_connection(store, owner, "calendar")
        except LookupError:
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable; reconnect"
            ) from None
        if calendar_id := getattr(request.state, "ci_calendar_id", None):
            connection = replace(connection, account_id=calendar_id)
        try:
            with user_calendar_provider(connection) as provider:
                yield provider
        except ValueError:
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable; reconnect"
            ) from None

    def user_workflow(
        request: Request,
        connection_set_id: str = Header(alias="X-Connection-Set"),
        owner: str = Depends(identity),
    ) -> ProjectKickoffWorkflow:
        resolver = getattr(request.app.state, "workflow_resolver", None)
        if not isinstance(resolver, UserWorkflowResolver):
            raise HTTPException(status_code=503, detail="Per-user workflow unavailable")
        if not resolver.permission(owner, connection_set_id):
            raise HTTPException(status_code=404)
        # Only the approved execution API may dispatch the kickoff workflow.
        raise HTTPException(status_code=503, detail="Approval execution unavailable")

    application.dependency_overrides[get_event_provider] = user_provider
    application.dependency_overrides[get_project_kickoff_workflow] = user_workflow
    application.add_middleware(CalendarTelemetryMiddleware)
    install_limits(application)
    application.add_exception_handler(HTTPException, http_error_response)
    application.add_exception_handler(
        RequestValidationError, request_validation_error_response
    )
    application.add_exception_handler(CalendarError, service_error_response)
    application.add_exception_handler(WorkflowFailure, workflow_failure_response)
    for error_type in (
        InvalidInputError,
        NotFoundError,
        PermissionDeniedError,
        ProviderFailureError,
        ProviderUnavailableError,
    ):
        application.add_exception_handler(error_type, service_error_response)
    application.include_router(identity_router)
    application.include_router(ci_router)
    application.include_router(connection_router)
    application.include_router(router, dependencies=[Depends(identity)])
    return application


app = create_app()

__all__ = ["app", "create_app", "get_event_provider"]
