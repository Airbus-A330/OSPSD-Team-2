"""FastAPI application entry point for the Calendar service."""

from calendar_contract import CalendarError
from fastapi import FastAPI, Request
from fastapi.routing import APIRoute
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from app.api.routes import router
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
from app.workflows import WorkflowFailure


def _create_calendar_app() -> FastAPI:
    """Build domain routes; production composition must add write protection."""
    application = FastAPI(lifespan=telemetry_lifespan)
    application.add_middleware(CalendarTelemetryMiddleware)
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
    application.include_router(router)
    return application


def create_app(approved_execution: FastAPI | None = None) -> FastAPI:
    """Fail closed for legacy writes; optionally mount the verified approval API.

    The supplied application must be composed with real credential verification
    and per-user workflow resolution. There is no shared-account fallback.
    """
    application = _create_calendar_app()
    application.state.has_approval_api = approved_execution is not None
    if approved_execution is not None:
        # Per-user composition must not inherit shared-account Calendar reads either.
        application.router.routes = [
            route for route in application.routes if not isinstance(route, APIRoute)
        ]
    for route in application.routes:
        if isinstance(route, APIRoute) and route.methods & {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            route.include_in_schema = False

    @application.middleware("http")
    async def protect_writes(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.method not in {"GET", "HEAD", "OPTIONS"} and not (
            approved_execution is not None and request.url.path.startswith("/approved/")
        ):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "access_denied",
                        "message": "Use the authenticated approval API",
                        "retryable": False,
                    }
                },
            )
        return await call_next(request)

    # Keep telemetry outside the new guard, including denied write requests.
    application.user_middleware.insert(0, application.user_middleware.pop())
    if approved_execution is not None:
        application.mount("/approved", approved_execution)
    return application


app = create_app()

__all__ = ["app", "create_app", "get_event_provider"]
