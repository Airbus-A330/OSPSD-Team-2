"""Check deterministic artifact selection for the Render IaC template."""

import pytest

from scripts.render_blueprint import render_blueprint


@pytest.mark.parametrize(
    "image",
    [
        "ghcr.io/team/calendar:latest",
        "ghcr.io/team/calendar:commit123",
        "https://user:password@registry/image",
        "ghcr.io/team/calendar@sha256:short",
        "ghcr.io/team/calendar@sha256:" + "0" * 64,
        "ghcr.io/team/calendar@sha256:" + "a" * 64 + "\nservices: []",
    ],
)
def test_rejects_mutable_or_invalid_image_reference(image):
    with pytest.raises(ValueError):
        render_blueprint(image)


def test_same_digest_produces_identical_configuration():
    image = "ghcr.io/airbus-a330/ospsd-team-2@sha256:" + "a" * 64
    first = render_blueprint(image)
    assert first == render_blueprint(image)
    assert image in first
    assert "__IMAGE_DIGEST_REF__" not in first


def test_web_and_agent_share_one_managed_database():
    rendered = render_blueprint("ghcr.io/team/calendar@sha256:" + "a" * 64)
    # Schema validation is separate; guard the cost/storage choice here.
    assert "    plan: free\n" in rendered
    assert "disk:" not in rendered
    assert rendered.count("property: connectionString") == 2
    assert rendered.count("type: web") == 2
    assert rendered.count("plan: free") == 3
    assert "value: web" in rendered
    assert "INTERFACE_SECURE_COOKIE" in rendered.split("name: ospsd-team-2-agent")[0]
    assert "IDENTITY_DATABASE" not in rendered
    assert rendered.count("ghcr.io/team/calendar@sha256:") == 2
    assert "    healthCheckPath: /readyz\n" in rendered


def test_blueprint_provisions_per_user_api_configuration():
    rendered = render_blueprint("ghcr.io/team/calendar@sha256:" + "a" * 64)
    required = """PROVIDER_ENCRYPTION_KEY GOOGLE_SIGNIN_CLIENT_ID GOOGLE_CALENDAR_CLIENT_ID GOOGLE_CALENDAR_CLIENT_SECRET GOOGLE_CALENDAR_REDIRECT_URI DROPBOX_APP_KEY DROPBOX_APP_SECRET DROPBOX_REDIRECT_URI TRELLO_OAUTH_CLIENT_ID TRELLO_OAUTH_CLIENT_SECRET TRELLO_OAUTH_REDIRECT_URI PROVIDER_OAUTH_RETURN_URL""".split()
    for name in required:
        assert f"- key: {name}\n        sync: false" in rendered
    assert "GOOGLE_CALENDAR_TOKEN_JSON" not in rendered
    assert "offline_access" in rendered
