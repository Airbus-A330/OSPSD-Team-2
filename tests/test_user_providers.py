"""Per-user Calendar and Dropbox construction without provider network access."""

import json
from io import BytesIO
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

from app.provider_connections import ProviderConnection
from app.user_providers import user_trello_issue_creator, user_workflow_builder
import pytest
from unittest.mock import patch


def test_user_builder_passes_only_selected_connections_and_closes_clients(monkeypatch):
    observed = {}

    class GoogleClient:
        def close(self):
            observed["google_closed"] = True

    class DropboxClient:
        def __init__(self, **kwargs):
            observed["dropbox"] = kwargs

        def close(self):
            observed["dropbox_closed"] = True

    def google_build(name, version, *, credentials):
        observed["google_refresh"] = credentials.refresh_token
        return GoogleClient()

    @contextmanager
    def issues(connection):
        observed["issue"] = connection.credential
        yield object()

    monkeypatch.setattr("app.user_providers.build", google_build)
    monkeypatch.setattr("app.user_providers.dropbox.Dropbox", DropboxClient)
    connections = {
        "calendar": ProviderConnection(
            "calendar-a",
            "",
            None,
            json.dumps(
                {
                    "refresh_token": "google-a",
                    "client_id": "id",
                    "client_secret": "secret",
                }
            ).encode(),
        ),
        "storage": ProviderConnection(
            "dropbox-a", "", None, b'{"refresh_token":"dropbox-a"}'
        ),
        "issue_tracker": ProviderConnection("issue-a", "", None, b"issue-a"),
    }
    with user_workflow_builder(
        connections,
        dropbox_app_key="key",
        dropbox_app_secret="app-secret",
        issue_builder=issues,
    ) as workflow:
        assert workflow is not None
    assert observed["google_refresh"] == "google-a"
    assert observed["dropbox"]["oauth2_refresh_token"] == "dropbox-a"
    assert observed["dropbox"]["max_retries_on_error"] == 0
    assert observed["dropbox"]["max_retries_on_rate_limit"] == 0
    assert observed["issue"] == b"issue-a"
    assert observed["google_closed"] and observed["dropbox_closed"]


def test_trello_providers_use_only_the_selected_users_credentials(monkeypatch):
    for name in ("TRELLO_API_KEY", "TRELLO_TOKEN", "TRELLO_LIST_ID"):
        monkeypatch.setenv(name, "SHARED_BAD")
    user_a = ProviderConnection(
        "list-a", "", None, b'{"mode":"bearer","access_token":"user-a-token"}'
    )
    user_b = ProviderConnection(
        "list-b", "", None, b'{"mode":"bearer","access_token":"user-b-token"}'
    )
    with user_trello_issue_creator(user_a) as a, user_trello_issue_creator(user_b) as b:
        assert a.provider._headers()["Authorization"] == "Bearer user-a-token"
        assert b.provider._headers()["Authorization"] == "Bearer user-b-token"
        assert a.provider._target_list_id() == "list-a"
        assert b.provider._target_list_id() == "list-b"
        assert a.provider._headers()["Authorization"] == "Bearer user-a-token"


def test_trello_bearer_requests_do_not_use_shared_environment(monkeypatch):
    for name in ("TRELLO_API_KEY", "TRELLO_TOKEN", "TRELLO_LIST_ID"):
        monkeypatch.setenv(name, "SHARED_BAD")
    requests = []

    def send(request, timeout):
        requests.append(request)
        return BytesIO(b'{"id":"0123456789abcdef01234567","name":"Test"}')

    monkeypatch.setattr("team_4_issue_tracker_trello.provider.urlopen", send)
    a = ProviderConnection(
        "list-a", "", None, b'{"mode":"bearer","access_token":"a-token"}'
    )
    b = ProviderConnection(
        "list-b", "", None, b'{"mode":"bearer","access_token":"b-token"}'
    )
    with user_trello_issue_creator(a) as user_a, user_trello_issue_creator(b) as user_b:
        user_a.create_issue("Test")
        user_b.create_issue("Test")
        user_a.create_issue("Test")
    assert [request.get_header("Authorization") for request in requests] == [
        "Bearer a-token",
        "Bearer b-token",
        "Bearer a-token",
    ]
    assert [
        parse_qs(urlsplit(request.full_url).query)["idList"][0] for request in requests
    ] == ["list-a", "list-b", "list-a"]
    assert all("SHARED_BAD" not in request.full_url for request in requests)


@pytest.mark.parametrize(
    "payload",
    [
        b"{}",
        b'{"mode":"bearer","access_token":""}',
        b'{"mode":"key_token","token":"only-one"}',
        b'{"mode":"bearer","access_token":"x","api_key":"y"}',
    ],
)
def test_incomplete_trello_connection_never_constructs_provider(payload):
    with patch("app.user_providers.TrelloIssueProvider") as provider:
        with (
            pytest.raises(ValueError),
            user_trello_issue_creator(ProviderConnection("list", "", None, payload)),
        ):
            pass
    provider.assert_not_called()
