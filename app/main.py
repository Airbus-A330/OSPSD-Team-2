"""FastAPI application entry point for the Calendar service."""

from calendar_contract import CalendarError
import base64
import os
from collections.abc import Callable
from collections.abc import Iterator
from contextlib import AbstractContextManager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, Request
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
    connection_needs_attention,
)
from app.oauth_state import OAuthStateStore
from app.workflow_composition import get_project_kickoff_workflow
from app.user_workflow import UserWorkflowResolver, configured_resolver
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
) -> FastAPI:
    """Create the HTTP application and register routes and error handlers."""
    application = FastAPI(lifespan=telemetry_lifespan)
    application.state.allow_test_credential_registration = (
        allow_test_credential_registration
    )
    database = os.getenv("IDENTITY_DATABASE")
    application.state.identity_store = (
        IdentityStore(Path(database)) if database else None
    )
    connection_database = os.getenv("PROVIDER_CONNECTION_DATABASE")
    encoded_key = os.getenv("PROVIDER_ENCRYPTION_KEY")
    if connections is None and connection_database and encoded_key:
        key = base64.b64decode(encoded_key, altchars=b"-_", validate=True)
        if len(key) != 32:
            raise ValueError("PROVIDER_ENCRYPTION_KEY must encode 32 bytes")
        connections = ProviderConnectionStore(Path(connection_database), key)
    application.state.connection_store = connections
    if oauth_states is None and connection_database and encoded_key:
        oauth_states = OAuthStateStore(
            Path(connection_database),
            base64.b64decode(encoded_key, altchars=b"-_", validate=True),
        )
    application.state.oauth_states = oauth_states
    dropbox_app_key = dropbox_app_key or os.getenv("DROPBOX_APP_KEY", "")
    dropbox_app_secret = dropbox_app_secret or os.getenv("DROPBOX_APP_SECRET", "")
    if connections is not None and dropbox_app_key and dropbox_app_secret:
        application.state.workflow_resolver = configured_resolver(
            connections,
            dropbox_app_key=dropbox_app_key,
            dropbox_app_secret=dropbox_app_secret,
            issue_builder=issue_builder or user_trello_issue_creator,
        )

    approval_path = os.getenv("APPROVAL_DATABASE")
    if approval_store is None and approval_path:
        approval_store = ApprovalStore(Path(approval_path))
    if owns_run is None and os.getenv("AGENT_STATE_DATABASE"):
        from agent_service.store import SQLiteRunStore

        run_store = SQLiteRunStore(Path(os.environ["AGENT_STATE_DATABASE"]))

        def persisted_run_owner(owner: str, run_id: str) -> bool:
            return run_store.owns_run(run_id, owner)

        owns_run = persisted_run_owner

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
        connection = (
            store.get(owner, "calendar")
            if isinstance(store, ProviderConnectionStore)
            else None
        )
        if connection is None or connection_needs_attention("calendar", connection):
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable; reconnect"
            )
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
        )
        application.mount("/approved", approved)

    def user_provider(
        request: Request, owner: str = Depends(identity)
    ) -> Iterator[EventProvider]:
        if request.method != "GET":
            raise HTTPException(
                status_code=403, detail="Use approved execution for changes"
            )
        store = getattr(request.app.state, "connection_store", None)
        if not isinstance(store, ProviderConnectionStore):
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable"
            )
        selected_set = request.headers.get("X-Connection-Set")
        if selected_set is not None and not store.permission(owner, selected_set):
            raise HTTPException(status_code=404, detail="Connection unavailable")
        connection = store.get(owner, "calendar")
        if connection is None or connection_needs_attention("calendar", connection):
            raise HTTPException(
                status_code=503, detail="Calendar connection unavailable; reconnect"
            )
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
    application.include_router(connection_router)
    application.include_router(router, dependencies=[Depends(identity)])
    return application


app = create_app()

__all__ = ["app", "create_app", "get_event_provider"]
