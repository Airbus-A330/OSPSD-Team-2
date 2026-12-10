"""Obtain an in-memory Calendar-only session for the trusted Delivery job."""

import os
import re

import httpx

from app.ci_identity import AUDIENCE
from scripts.smoke_calendar import require


def _credential(value: object, pattern: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise RuntimeError("Malformed authentication response")
    if os.getenv("GITHUB_ACTIONS") == "true":
        print("::add-mask::" + value, flush=True)
    return value


def authenticate(calendar: httpx.Client, report: dict[str, object]) -> None:
    """Authenticate after readiness, retaining only status and stage in evidence."""
    url = httpx.URL(os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"])
    require(
        url.scheme == "https" and bool(url.host) and not url.userinfo,
        "Invalid runner OIDC endpoint",
    )
    with httpx.Client(timeout=15, trust_env=False) as github:
        response = github.get(
            url.copy_set_param("audience", AUDIENCE),
            headers={
                "Authorization": "Bearer "
                + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]
            },
        )
        report["http_status"] = response.status_code
        require(response.status_code == 200, "GitHub OIDC request failed")
        assertion = _credential(
            response.json()["value"], r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"
        )
    report["stage"] = "ci_session_exchange"
    report.pop("http_status", None)
    exchange = calendar.post(
        "/auth/ci/session", headers={"Authorization": "Bearer " + assertion}
    )
    report["http_status"] = exchange.status_code
    require(exchange.status_code == 200, "CI session exchange failed")
    token = _credential(exchange.json()["access_token"], r"ci\.[A-Za-z0-9_-]{43}")
    calendar.headers["Authorization"] = "Bearer " + token
