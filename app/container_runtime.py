"""Select one process from the shared image; API remains the delivery default."""

import os
from urllib.parse import urlsplit

import uvicorn


def runtime_settings() -> tuple[str, int, str]:
    """Validate role and preview opt-in without loading service credentials."""
    role = os.getenv("SERVICE_ROLE", "api")
    targets = {
        "api": ("app.hosting:app", "/readyz"),
        "web": ("app.hosting:app", "/readyz"),
        "agent": ("agent_service.main:app", "/healthz"),
        "ui": ("interface.web:app", "/"),
    }
    if role not in targets:
        raise ValueError("SERVICE_ROLE must be api, web, agent or ui")
    if role != "api" and os.getenv("MS2_LOCAL_PREVIEW") != "1":
        required = (
            ("DATABASE_URL", "AGENT_API_BASE_URL", "OPENAI_API_KEY", "AGENT_MODEL")
            if role == "agent"
            else (
                "INTERFACE_API_URL",
                "INTERFACE_AGENT_URL",
                "INTERFACE_ALLOWED_HOSTS",
                "GOOGLE_SIGNIN_CLIENT_ID",
            )
        )
        if any(not os.getenv(key, "").strip() for key in required):
            raise ValueError(
                "Configure the deployed service or use MS2_LOCAL_PREVIEW for local development"
            )
        urls = (
            ("AGENT_API_BASE_URL",)
            if role == "agent"
            else ("INTERFACE_API_URL", "INTERFACE_AGENT_URL")
        )
        if any(urlsplit(os.environ[key]).scheme != "https" for key in urls):
            raise ValueError("Deployed service URLs must use HTTPS")
        if role in {"ui", "web"} and os.getenv("INTERFACE_SECURE_COOKIE") != "1":
            raise ValueError("The deployed UI requires secure cookies")
    try:
        port = int(os.getenv("PORT", "10000"))
    except ValueError:
        raise ValueError("PORT must be an integer between 1 and 65535") from None
    if not 1 <= port <= 65535:
        raise ValueError("PORT must be an integer between 1 and 65535")
    target, health_path = targets[role]
    return target, port, health_path


def main() -> None:
    """Run exactly one service; the orchestrator owns its lifecycle."""
    target, port, _ = runtime_settings()
    uvicorn.run(target, host="0.0.0.0", port=port, workers=1, access_log=False)


if __name__ == "__main__":
    main()
