"""Construct kickoff provider clients from one user's connections."""

import json
import os
from datetime import datetime, timezone
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, ExitStack, contextmanager

import dropbox  # type: ignore[import-untyped]
from cloud_storage_api import DocumentStorage
from dropbox_client_impl import DropboxClient, DropboxDocumentStorage
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build  # type: ignore[import-untyped]
from team_4_issue_tracker_trello import TrelloIssueProvider

from app.calendar_service import CalendarServiceAdapter
from app.gcs_kickoff import GCS_SCOPE, google_kickoff_creator, google_storage_client
from app.google_calendar import GOOGLE_CALENDAR_SCOPES, GoogleCalendarProvider
from app.provider_connections import ProviderConnection
from app.providers import EventProvider
from app.resource_links import ProviderResourceLinks
from app.storage_composition import team6_storage
from app.workflow_composition import IssueTrackerCreator, StorageCreator
from app.workflows import IssueCreator, ProjectKickoffWorkflow


def _credentials(connection: ProviderConnection) -> dict[str, str]:
    try:
        value = json.loads(connection.credential)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("Invalid provider connection") from None
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in value.items()
    ):
        raise ValueError("Invalid provider connection")
    return value


@contextmanager
def user_calendar_provider(connection: ProviderConnection) -> Iterator[EventProvider]:
    """Open the selected user's Calendar client without any shared credential path."""
    info = _credentials(connection)
    if "client_id" not in info:
        info["client_id"] = os.getenv("GOOGLE_CALENDAR_CLIENT_ID", "")
        info["client_secret"] = os.getenv("GOOGLE_CALENDAR_CLIENT_SECRET", "")
        info["token_uri"] = "https://oauth2.googleapis.com/token"
    credentials = Credentials.from_authorized_user_info(info, GOOGLE_CALENDAR_SCOPES)
    if connection.expires_at is not None:
        credentials.expiry = datetime.fromtimestamp(
            connection.expires_at, timezone.utc
        ).replace(tzinfo=None)
    if not credentials.refresh_token or not connection.account_id.strip():
        raise ValueError("Calendar connection is incomplete")
    client = build("calendar", "v3", credentials=credentials)
    try:
        yield GoogleCalendarProvider(client, calendar_id=connection.account_id)
    finally:
        client.close()


@contextmanager
def user_trello_issue_creator(connection: ProviderConnection) -> Iterator[IssueCreator]:
    """Construct Trello with explicit credentials and target, never environment defaults."""
    info = _credentials(connection)
    list_id = connection.account_id.strip()
    mode = info.get("mode", "")
    if not list_id:
        raise ValueError("Issue Tracker connection is incomplete")
    if (
        mode == "bearer"
        and info.get("access_token", "").strip()
        and not {"api_key", "token"} & info.keys()
    ):
        provider = TrelloIssueProvider(
            access_token=info["access_token"], list_id=list_id
        )
    elif (
        mode == "key_token"
        and info.get("api_key", "").strip()
        and info.get("token", "").strip()
        and "access_token" not in info
    ):
        provider = TrelloIssueProvider(
            api_key=info["api_key"], token=info["token"], list_id=list_id
        )
    else:
        raise ValueError("Issue Tracker connection is incomplete")
    try:
        yield IssueTrackerCreator(provider)
    finally:
        provider.close()


@contextmanager
def _user_dropbox_storage(
    connection: ProviderConnection, dropbox_app_key: str, dropbox_app_secret: str
) -> Iterator[DocumentStorage]:
    dropbox_info = _credentials(connection)
    refresh_token = dropbox_info.get("refresh_token", "")
    if not refresh_token or not dropbox_app_key or not dropbox_app_secret:
        raise ValueError("Storage connection is incomplete")
    access_token = dropbox_info.get("access_token")
    expiration = (
        datetime.fromtimestamp(connection.expires_at, timezone.utc).replace(tzinfo=None)
        if connection.expires_at is not None
        else None
    )
    sdk = dropbox.Dropbox(
        oauth2_access_token=access_token,
        oauth2_access_token_expiration=expiration,
        oauth2_refresh_token=refresh_token,
        app_key=dropbox_app_key,
        app_secret=dropbox_app_secret,
        max_retries_on_error=0,
        max_retries_on_rate_limit=0,
    )
    try:
        yield DropboxDocumentStorage(DropboxClient(dbx=sdk))
    finally:
        sdk.close()


@contextmanager
def user_workflow_builder(
    connections: Mapping[str, ProviderConnection],
    *,
    dropbox_app_key: str,
    dropbox_app_secret: str,
    issue_builder: Callable[
        [ProviderConnection], AbstractContextManager[IssueCreator]
    ] = user_trello_issue_creator,
) -> Iterator[ProjectKickoffWorkflow]:
    """Build a workflow using explicit per-user credentials and a supplied issue adapter.

    The application OAuth client settings are distinct from user tokens. The issue
    adapter must accept the selected user's connection; no environment fallback
    is used. Provider SDKs own refresh of short-lived access tokens.
    """
    with ExitStack() as stack:
        issue_creator = stack.enter_context(issue_builder(connections["issue_tracker"]))
        calendar = CalendarServiceAdapter(
            stack.enter_context(user_calendar_provider(connections["calendar"]))
        )
        if "storage_team6" in connections:
            grant = connections["storage_team6"]
            credentials = _credentials(grant)
            if GCS_SCOPE in grant.scopes.split():
                client = stack.enter_context(
                    google_storage_client(credentials.get("token", ""))
                )
                storage = google_kickoff_creator(client, grant.account_id)
            else:
                storage = StorageCreator(team6_storage(credentials))
        else:
            storage = StorageCreator(
                stack.enter_context(
                    _user_dropbox_storage(
                        connections["storage"], dropbox_app_key, dropbox_app_secret
                    )
                )
            )
        yield ProjectKickoffWorkflow(
            calendar, storage, issue_creator, ProviderResourceLinks(connections)
        )
