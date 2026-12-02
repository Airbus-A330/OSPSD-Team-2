"""Select one process from the shared image; API remains the delivery default."""

import os

import uvicorn


def runtime_settings() -> tuple[str, int, str]:
    """Validate role and preview opt-in without loading service credentials."""
    role = os.getenv("SERVICE_ROLE", "api")
    targets = {
        "api": ("app.hosting:app", "/readyz"),
        "agent": ("agent_service.main:app", "/healthz"),
        "ui": ("interface.web:app", "/"),
    }
    if role not in targets:
        raise ValueError("SERVICE_ROLE must be api, agent or ui")
    if role != "api" and os.getenv("MS2_LOCAL_PREVIEW") != "1":
        raise ValueError(
            "Agent/UI require MS2_LOCAL_PREVIEW=1 until identity/approval integration"
        )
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
