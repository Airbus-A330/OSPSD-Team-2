"""Resolve workflow providers exclusively from an owner's encrypted connections."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from functools import partial
import json
import time

from app.provider_oauth import OAuthError, ProviderOAuth
from app.provider_connections import (
    ProviderConnection,
    ProviderConnectionStore,
    connection_needs_attention,
)
from app.user_providers import user_trello_issue_creator, user_workflow_builder
from app.workflows import IssueCreator, ProjectKickoffWorkflow


class UserWorkflowResolver:
    """Authorize connection sets and delegate per-user provider construction."""

    def __init__(
        self,
        store: ProviderConnectionStore,
        build: Callable[
            [Mapping[str, ProviderConnection]],
            AbstractContextManager[ProjectKickoffWorkflow],
        ],
    ) -> None:
        self._store = store
        self._build = build

    def permission(self, owner: str, connection_set_id: str) -> bool:
        """Return whether the owner may use this connection set."""
        return self._store.permission(owner, connection_set_id)

    @contextmanager
    def workflow(
        self, owner: str, connection_set_id: str
    ) -> Iterator[ProjectKickoffWorkflow]:
        """Resolve all three connections before creating any provider client."""
        if not self.permission(owner, connection_set_id):
            raise PermissionError("Connection set unavailable")
        connections = {}
        for provider in ("calendar", "storage", "issue_tracker"):
            connection = self._store.get(owner, provider)
            if (
                connection is not None
                and connection.status == "connected"
                and connection.account_id.strip()
                and connection.expires_at is not None
                and connection.expires_at <= int(time.time())
            ):
                expired_connection = connection
                try:
                    values = json.loads(connection.credential)
                    if provider != "issue_tracker" and not isinstance(values, dict):
                        connections[provider] = connection
                        continue
                    refresh_token = values.get("refresh_token")
                    if not isinstance(refresh_token, str) or not refresh_token:
                        raise OAuthError("Refresh unavailable")
                    refreshed, duration = ProviderOAuth(provider).refresh(refresh_token)
                    self._store.refresh_credentials(
                        owner,
                        provider,
                        credential=json.dumps(
                            refreshed, separators=(",", ":")
                        ).encode(),
                        expires_at=int(time.time()) + duration,
                        expected=connection,
                    )
                    connection = self._store.get(owner, provider)
                except (OAuthError, ValueError, AttributeError):
                    self._store.mark_attention(
                        owner, provider, expected=expired_connection
                    )
                    raise LookupError(
                        "Provider connection requires reconnect"
                    ) from None
            if connection is None or connection_needs_attention(provider, connection):
                raise LookupError("Provider connection unavailable")
            connections[provider] = connection
        with self._build(connections) as workflow:
            yield workflow


def configured_resolver(
    store: ProviderConnectionStore,
    *,
    dropbox_app_key: str,
    dropbox_app_secret: str,
    issue_builder: Callable[
        [ProviderConnection], AbstractContextManager[IssueCreator]
    ] = user_trello_issue_creator,
) -> UserWorkflowResolver:
    """Bind per-user Calendar and Dropbox construction to an issue adapter."""
    return UserWorkflowResolver(
        store,
        partial(
            user_workflow_builder,
            dropbox_app_key=dropbox_app_key,
            dropbox_app_secret=dropbox_app_secret,
            issue_builder=issue_builder,
        ),
    )
