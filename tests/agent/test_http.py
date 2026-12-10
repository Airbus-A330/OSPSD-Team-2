"""The standalone agent HTTP boundary accepts interface requests and exposes status."""

from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from agent_service.contracts import (
    AgentRequest,
    ConversationMessage,
    ModelDecision,
    ToolCall,
)
from agent_service.main import build_agent_service, create_agent_app
from agent_service.model import ModelClientError, ScriptedModel
from tests.agent.conftest import ControlledApi, build_service
from app.identity import IdentityStore


def test_agent_forwards_validated_session_without_persisting_it(tmp_path: Path) -> None:
    api = ControlledApi()
    service = build_service(
        tmp_path,
        ScriptedModel(
            [
                ModelDecision(
                    action="tool_call",
                    message="Read event",
                    tool_call=ToolCall(
                        call_id="1",
                        name="read_calendar_event",
                        arguments={"event_id": "event-1"},
                    ),
                ),
                ModelDecision(action="complete", message="Done"),
            ]
        ),
        api,
    )
    store = IdentityStore(tmp_path / "identity.sqlite")
    token = store.create_session("subject", expires_at=int(time.time()) + 60).token
    with TestClient(create_agent_app(service, store)) as client:
        result = client.post(
            "/agent/requests",
            headers={"Authorization": f"Bearer {token}"},
            json={"goal": "Read the event"},
        )
        assert result.status_code == 200
        assert api.session_tokens == [token]
        assert token not in result.text
    assert token.encode() not in (tmp_path / "agent.sqlite3").read_bytes()


def signed_client(tmp_path: Path, service=None) -> TestClient:
    store = IdentityStore(tmp_path / "identity.sqlite")
    token = store.create_session("test-subject", expires_at=int(time.time()) + 60).token
    return TestClient(
        create_agent_app(service, store), headers={"Authorization": f"Bearer {token}"}
    )


def test_interface_can_submit_natural_language_and_retrieve_run(tmp_path: Path) -> None:
    service = build_service(
        tmp_path,
        ScriptedModel(
            [
                ModelDecision(
                    action="clarification",
                    message="Which project should I prepare?",
                )
            ]
        ),
        ControlledApi(),
    )
    with signed_client(tmp_path, service) as client:
        response = client.post(
            "/agent/requests", json={"goal": "Prepare the project kickoff"}
        )
        stored = client.get(f"/agent/runs/{response.json()['run_id']}")

    assert response.status_code == 200
    assert response.json()["status"] == "needs_clarification"
    assert stored.status_code == 200
    assert stored.json()["request"] == AgentRequest(
        goal="Prepare the project kickoff"
    ).model_dump(mode="json")


def test_health_does_not_require_model_credentials() -> None:
    with TestClient(create_agent_app()) as client:
        response = client.get("/healthz")

    assert response.json() == {"status": "ok"}


def test_unknown_run_cancel_and_status_return_404(tmp_path: Path) -> None:
    service = build_service(tmp_path, ScriptedModel([]), ControlledApi())
    with signed_client(tmp_path, service) as client:
        assert client.get("/agent/runs/missing").status_code == 404
        assert client.post("/agent/runs/missing/cancel").status_code == 404


def test_incomplete_real_model_configuration_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "controlled-not-a-real-key")
    monkeypatch.delenv("AGENT_MODEL", raising=False)
    build_agent_service.cache_clear()
    try:
        with signed_client(tmp_path) as client:
            response = client.post("/agent/requests", json={"goal": "Read an event"})
    finally:
        build_agent_service.cache_clear()

    assert response.status_code == 503
    assert response.json() == {
        "detail": {
            "code": "agent_configuration_error",
            "message": "Agent service configuration is incomplete",
            "retryable": False,
        }
    }


def test_runs_and_conversations_are_scoped_to_authenticated_owner(
    tmp_path: Path,
) -> None:
    service = build_service(
        tmp_path,
        ScriptedModel(
            [ModelDecision(action="clarification", message="Which project?")]
        ),
        ControlledApi(),
    )
    store = IdentityStore(tmp_path / "identity.sqlite")
    expiry = int(time.time()) + 60
    token_a = store.create_session("subject-a", expires_at=expiry).token
    token_b = store.create_session("subject-b", expires_at=expiry).token
    with TestClient(create_agent_app(service, store)) as client:
        assert (
            client.post("/agent/requests", json={"goal": "prepare"}).status_code == 401
        )
        assert (
            client.get(
                "/agent/runs/unknown", headers={"Authorization": "Bearer invalid"}
            ).status_code
            == 401
        )
        a = {"Authorization": f"Bearer {token_a}"}
        b = {"Authorization": f"Bearer {token_b}"}
        result = client.post(
            "/agent/requests", headers=a, json={"goal": "prepare"}
        ).json()
        run_id = result["run_id"]
        conversation_id = result["conversation_id"]
        assert client.get(f"/agent/runs/{run_id}", headers=a).status_code == 200
        assert client.get(f"/agent/runs/{run_id}", headers=b).status_code == 404
        assert client.post(f"/agent/runs/{run_id}/cancel", headers=b).status_code == 404
        assert (
            client.post(
                "/agent/requests",
                headers=b,
                json={"goal": "prepare", "conversation_id": conversation_id},
            ).status_code
            == 404
        )
        restarted_service = build_service(tmp_path, ScriptedModel([]), ControlledApi())
        restarted = create_agent_app(
            restarted_service, IdentityStore(tmp_path / "identity.sqlite")
        )
        with TestClient(restarted) as restarted_client:
            assert (
                restarted_client.get(f"/agent/runs/{run_id}", headers=a).status_code
                == 200
            )
            assert (
                restarted_client.get(f"/agent/runs/{run_id}", headers=b).status_code
                == 404
            )
            store.revoke(token_a)
            assert client.get(f"/agent/runs/{run_id}", headers=a).status_code == 401
            assert (
                restarted_client.get(f"/agent/runs/{run_id}", headers=a).status_code
                == 401
            )


def test_repeated_clarifications_survive_restart_and_stay_in_their_conversation(
    tmp_path: Path,
) -> None:
    first = ScriptedModel(
        [ModelDecision(action="clarification", message="Which date?")]
    )
    with signed_client(
        tmp_path, build_service(tmp_path, first, ControlledApi())
    ) as client:
        conversation = client.post(
            "/agent/requests", json={"goal": "Plan Atlas"}
        ).json()["conversation_id"]
    followups = ScriptedModel(
        [
            ModelDecision(action="clarification", message="What time?"),
            ModelDecision(action="complete", message="Thanks"),
            ModelDecision(action="complete", message="Done"),
        ]
    )
    with signed_client(
        tmp_path, build_service(tmp_path, followups, ControlledApi())
    ) as client:
        for answer in ("December 15", "3 PM"):
            client.post(
                "/agent/requests",
                json={"conversation_id": conversation, "goal": answer},
            ).raise_for_status()
        client.post(
            "/agent/requests", json={"goal": "A separate project"}
        ).raise_for_status()
    assert followups.contexts[1].conversation == [
        ConversationMessage(role="user", content="Plan Atlas"),
        ConversationMessage(role="assistant", content="Which date?"),
        ConversationMessage(role="user", content="December 15"),
        ConversationMessage(role="assistant", content="What time?"),
    ]
    assert followups.contexts[2].conversation == []


def test_text_reply_after_year_answer_keeps_the_pending_kickoff(tmp_path: Path) -> None:
    goal = "Plan Year Check on December 10 at 3 PM New York time for 30 minutes. Save /year-check.md."
    question = "Which year should I use?"
    reply = "I have 2026. Which year should I use?"
    model = ScriptedModel(
        [
            ModelDecision(action="clarification", message=question),
            ModelDecision(action="complete", message=reply),
            ModelDecision(
                action="clarification", message="Which card title should I use?"
            ),
        ]
    )
    with signed_client(
        tmp_path, build_service(tmp_path, model, ControlledApi())
    ) as client:
        first = client.post("/agent/requests", json={"goal": goal}).json()
        for answer in ("2026", "Use the year I already gave you."):
            client.post(
                "/agent/requests",
                json={"goal": answer, "conversation_id": first["conversation_id"]},
            ).raise_for_status()

    assert model.contexts[-1].conversation == [
        ConversationMessage(role="user", content=goal),
        ConversationMessage(role="assistant", content=question),
        ConversationMessage(role="user", content="2026"),
        ConversationMessage(role="assistant", content=reply),
    ]


@pytest.mark.parametrize(
    ("error_code", "retryable"),
    [("invalid_model_response", False), ("model_timeout", True)],
)
def test_failed_clarification_preserves_kickoff_details_after_restart(
    tmp_path: Path, error_code: str, retryable: bool
) -> None:
    goal = (
        "Prepare a kickoff for our demo day practice this Friday, December 11, "
        "at 3pm for 30 minutes. Agenda: run through the 3 minute demo, assign "
        "who answers questions, and check the live sign-in works."
    )
    question = "What should I name the document? You can use /kickoff.md."
    model = ScriptedModel(
        [
            ModelDecision(action="clarification", message=question),
            ModelClientError(error_code, retryable=retryable),
        ]
    )
    with signed_client(
        tmp_path, build_service(tmp_path, model, ControlledApi())
    ) as client:
        first = client.post("/agent/requests", json={"goal": goal}).json()
        failed = client.post(
            "/agent/requests",
            json={
                "conversation_id": first["conversation_id"],
                "goal": "Use the default.",
            },
        ).json()
    assert failed["status"] == "failed"
    assert failed["proposal"] is None

    # The interface sends only the answer and conversation ID, even after a
    # restart. The server must recover the full request across the failed turn.
    resumed = ScriptedModel(
        [ModelDecision(action="clarification", message="Which year and time zone?")]
    )
    with signed_client(
        tmp_path, build_service(tmp_path, resumed, ControlledApi())
    ) as client:
        response = client.post(
            "/agent/requests",
            json={
                "conversation_id": first["conversation_id"],
                "goal": "Name it /demo-day.md.",
            },
        )
    assert response.status_code == 200
    assert response.json()["status"] == "needs_clarification"
    assert response.json()["proposal"] is None
    assert resumed.contexts[0].goal == "Name it /demo-day.md."
    assert resumed.contexts[0].conversation == [
        ConversationMessage(role="user", content=goal),
        ConversationMessage(role="assistant", content=question),
        ConversationMessage(role="user", content="Use the default."),
        ConversationMessage(role="assistant", content=failed["message"]),
    ]
