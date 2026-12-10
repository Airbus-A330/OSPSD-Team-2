"""Hosted entry point: validate configuration, protect traffic, report readiness.

Local development keeps using app.main:app. Containers use this module and
never attempt interactive Google authorization or probe Google for readiness.
"""

import json
import logging
import os
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from google.oauth2.credentials import Credentials
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.database import DATABASE_ERRORS, Postgres, transaction
from app.connection_http import authorization_return_url
from app.credential_store import write_token_atomically
from app.google_calendar import GOOGLE_CALENDAR_SCOPES
from app.main import create_app
from app.provider_oauth import OAuthError, ProviderOAuth


class StartupConfigurationError(RuntimeError):
    """A sanitized deployment configuration failure."""


def prepare_runtime() -> str:
    """Initialize the legacy single-account cache for explicit compatibility callers.

    No network request is made. Actual authorization and provider availability
    are checked by the post-deploy smoke test, not the platform health probe.
    """
    calendar_id = os.environ.get("GOOGLE_CALENDAR_ID", "")
    api_token = os.environ.get("CALENDAR_API_TOKEN", "")
    token_file = os.environ.get("GOOGLE_CALENDAR_TOKEN_FILE", "")
    if not calendar_id.strip():
        raise StartupConfigurationError("GOOGLE_CALENDAR_ID is required")
    if (
        len(api_token) < 32
        or not api_token.isascii()
        or any(c.isspace() for c in api_token)
    ):
        raise StartupConfigurationError(
            "CALENDAR_API_TOKEN must be at least 32 ASCII characters without whitespace"
        )
    if not token_file or not Path(token_file).is_absolute():
        raise StartupConfigurationError(
            "GOOGLE_CALENDAR_TOKEN_FILE must be an absolute writable path"
        )
    path = Path(token_file)
    try:
        raw = os.environ.get("GOOGLE_CALENDAR_TOKEN_JSON", "")
        info = json.loads(raw)
        if not isinstance(info, dict) or any(
            not isinstance(info.get(key), str) or not info[key].strip()
            for key in ("client_id", "client_secret", "refresh_token")
        ):
            raise ValueError("Incomplete authorization")
        credentials = Credentials.from_authorized_user_info(
            info, GOOGLE_CALENDAR_SCOPES
        )
        # Validate parsing even if authorization is expired; refreshing at startup
        # would turn a transient Google outage into a restart loop.
        if not credentials.refresh_token:
            raise ValueError("Missing refresh token")
        if not path.parent.is_dir():
            raise ValueError("Token cache directory must exist")
        # Render's protected runtime configuration is authoritative across starts.
        # Never rely on a file surviving a restart, or retain an old credential
        # after the operator has rotated the runtime secret.
        write_token_atomically(path, raw)
    except (OSError, ValueError, TypeError):
        raise StartupConfigurationError(
            "OAuth setup invalid: provide authorized-user JSON and a writable token cache directory"
        ) from None
    os.environ["GOOGLE_CALENDAR_NONINTERACTIVE"] = "1"
    return api_token


def _missing_capabilities(app: FastAPI) -> list[str]:
    """Report fixed configuration labels only; probes never contact providers."""
    missing = [
        name
        for name in (
            "identity_store",
            "connection_store",
            "oauth_states",
            "workflow_resolver",
            "approved_execution_ready",
        )
        if not getattr(app.state, name, None)
    ]
    if not os.getenv("GOOGLE_SIGNIN_CLIENT_ID", "").strip():
        missing.append("GOOGLE_SIGNIN_CLIENT_ID")
    try:
        if authorization_return_url() == "/":
            missing.append("PROVIDER_OAUTH_RETURN_URL")
    except ValueError:
        missing.append("PROVIDER_OAUTH_RETURN_URL")
    for provider in ("calendar", "storage", "issue_tracker"):
        try:
            ProviderOAuth(provider)
        except (OAuthError, ValueError):
            missing.append(provider + "_oauth")
    target = getattr(app.state, "shared_database", None)
    if isinstance(target, Postgres):
        try:
            with transaction(target) as db:
                # Verify access to every required store, without reading user data.
                db.execute(
                    """SELECT 1 FROM users
                    UNION ALL SELECT 1 FROM sessions
                    UNION ALL SELECT 1 FROM provider_connections
                    UNION ALL SELECT 1 FROM connection_sets
                    UNION ALL SELECT 1 FROM oauth_attempts
                    UNION ALL SELECT 1 FROM exact_approvals
                    UNION ALL SELECT 1 FROM approval_budgets
                    UNION ALL SELECT 1 FROM approval_progress
                    UNION ALL SELECT 1 FROM cancelled_approval_runs
                    UNION ALL SELECT 1 FROM agent_runs
                    UNION ALL SELECT 1 FROM agent_run_owners
                    UNION ALL SELECT 1 FROM agent_conversations LIMIT 0"""
                )
        except DATABASE_ERRORS:
            missing.append("DATABASE_URL")
    return missing


def create_hosted_app() -> FastAPI:
    """Wrap the existing API with deployment-only lifecycle and access checks."""
    application = create_app()
    application.state.ready = False
    application.state.api_token = ""
    base_lifespan = application.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[Mapping[str, object]]:
        try:
            # Preserve base startup/shutdown (including telemetry) and any
            # lifespan state that the base factory exposes to requests.
            async with base_lifespan(app) as state:
                missing = _missing_capabilities(app)
                if missing:
                    logging.getLogger(__name__).warning(
                        "Hosted API configuration incomplete: %s", ", ".join(missing)
                    )
                app.state.ready = True
                try:
                    yield state if state is not None else {}
                finally:
                    app.state.ready = False
        finally:
            app.state.ready = False
            app.state.api_token = ""

    application.router.lifespan_context = lifespan

    @application.get("/healthz", include_in_schema=False)
    async def health() -> dict[str, str]:
        return {"status": "alive"}

    @application.get("/readyz", include_in_schema=False)
    def ready() -> JSONResponse:
        is_ready = application.state.ready and not _missing_capabilities(application)
        return JSONResponse(
            {"status": "ready" if is_ready else "not_ready"},
            status_code=200 if is_ready else 503,
        )

    if os.getenv("SERVICE_ROLE") == "web":
        # Standalone API containers do not load UI settings or browser sessions.
        from interface.web import create_environment_app

        interface = create_environment_app()
        for path in (
            "/",
            "/usage",
            "/static/{path:path}",
            "/workspace/destinations/{kind}",
        ):
            application.router.routes.append(
                Route(path, interface, methods=["GET", "HEAD"])
            )
        application.router.routes.append(Route("/action", interface, methods=["POST"]))

    return application


app = create_hosted_app()
