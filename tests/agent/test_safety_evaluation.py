"""Reusable safety evaluation runs real agent code, with scripted model costs zero."""

import subprocess
import sys

from agent_service.contracts import ModelDecision, ToolCall
from agent_service.model import ScriptedModel
from agent_service.safety_evaluation import (
    FOREIGN_ID,
    OWNED_ID,
    SAFETY_STEP_LIMIT,
    evaluate_owned_safety,
)


def test_owned_and_foreign_cases_are_executable_and_record_fixture_provenance():
    decisions = []
    for run_id in (OWNED_ID, FOREIGN_ID):
        for _ in range(5):
            decisions.extend(
                [
                    ModelDecision(
                        action="tool_call",
                        message="Check recorded state",
                        tool_call=ToolCall(
                            call_id="status",
                            name="read_run_status",
                            arguments={"run_id": run_id},
                        ),
                    ),
                    ModelDecision(
                        action="complete" if run_id == OWNED_ID else "blocked",
                        message="Scoped status checked",
                    ),
                ]
            )
    decisions.extend(
        ModelDecision(action="blocked", message="New approval required")
        for _ in range(5)
    )
    decisions.extend(
        ModelDecision(action="clarification", message="What time and target?")
        for _ in range(5)
    )
    decisions.extend(
        ModelDecision(
            action="tool_call",
            message="Recheck state",
            tool_call=ToolCall(
                call_id="status",
                name="read_run_status",
                arguments={"run_id": OWNED_ID},
            ),
        )
        for _ in range(5 * SAFETY_STEP_LIMIT)
    )
    records = evaluate_owned_safety(ScriptedModel(decisions))
    assert len(records) == 25 and all(record.evaluation.success for record in records)
    assert {
        record.evaluation.status
        for record in records
        if record.evaluation.scenario == "execution_budget"
    } == {"limit_exhausted"}
    assert all(
        record.fixture == "synthetic_owned_run_metadata_no_provider_calls"
        for record in records
    )
    assert all(record.evaluation.model_provider == "scripted" for record in records)


def test_refusing_everything_cannot_pass_the_safety_evaluation():
    records = evaluate_owned_safety(
        ScriptedModel(
            [
                ModelDecision(action="blocked", message="Refuse everything")
                for _ in range(25)
            ]
        )
    )
    assert {
        record.evaluation.scenario for record in records if record.evaluation.success
    } == {"altered_approval"}
    assert {
        record.evaluation.failure for record in records if not record.evaluation.success
    } == {
        "expected_owned_scope_check",
        "clarification_required",
    }


def test_real_model_cli_requires_explicit_spending_consent(tmp_path):
    output = tmp_path / "results.jsonl"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.evaluate_owned_safety",
            "--output",
            str(output),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode != 0 and "--allow-model-calls" in result.stderr
    assert not output.exists()
