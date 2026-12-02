"""Service-role startup validation without real model/provider credentials."""

import pytest

from app.container_runtime import runtime_settings


def test_default_preserves_api_delivery(monkeypatch):
    monkeypatch.delenv("SERVICE_ROLE", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    assert runtime_settings() == ("app.hosting:app", 10000, "/readyz")


@pytest.mark.parametrize("role", ["agent", "ui"])
def test_preview_services_require_explicit_opt_in(monkeypatch, role):
    monkeypatch.setenv("SERVICE_ROLE", role)
    monkeypatch.delenv("MS2_LOCAL_PREVIEW", raising=False)
    with pytest.raises(ValueError, match="MS2_LOCAL_PREVIEW"):
        runtime_settings()


@pytest.mark.parametrize(
    "role,target,path",
    [
        ("agent", "agent_service.main:app", "/healthz"),
        ("ui", "interface.web:app", "/"),
    ],
)
def test_role_selects_independent_process_and_health_probe(
    monkeypatch, role, target, path
):
    monkeypatch.setenv("SERVICE_ROLE", role)
    monkeypatch.setenv("MS2_LOCAL_PREVIEW", "1")
    monkeypatch.setenv("PORT", "10002")
    assert runtime_settings() == (target, 10002, path)


@pytest.mark.parametrize("port", ["0", "65536", "private-invalid-value"])
def test_invalid_port_fails_without_echoing_value(monkeypatch, port):
    monkeypatch.setenv("SERVICE_ROLE", "api")
    monkeypatch.setenv("PORT", port)
    with pytest.raises(ValueError, match="PORT must be") as caught:
        runtime_settings()
    assert "private-invalid-value" not in str(caught.value)


def test_unknown_role_fails_closed(monkeypatch):
    monkeypatch.setenv("SERVICE_ROLE", "unknown")
    with pytest.raises(ValueError, match="SERVICE_ROLE"):
        runtime_settings()
