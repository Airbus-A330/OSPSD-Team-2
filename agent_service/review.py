"""Read owned kickoff execution records; never call a provider or replay writes."""

from dataclasses import dataclass
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictStr

from agent_service.approvals import ApprovalApiError, ProposalRegistrar
from agent_service.contracts import StoredRun
from agent_service.store import RunStore


class KickoffReviewArguments(BaseModel):
    """Search by project name, or select a returned owned run reference."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    project_name: StrictStr = Field(max_length=200)
    run_id: StrictStr | None = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")


class KickoffReviewResult(BaseModel):
    """Recorded evidence, with no assertion of current external provider state."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    status: Literal["found", "not_found", "ambiguous", "unavailable"]
    message: str
    candidates: list[dict[str, JsonValue]] = Field(default_factory=list)
    record: dict[str, JsonValue] | None = None
    evidence: Literal["recorded_execution_only"] = "recorded_execution_only"
    live_provider_verification: Literal[False] = False


def _title(run: StoredRun) -> str:
    assert run.result is not None and run.result.proposal is not None
    event = run.result.proposal.exact_changes.get("event")
    return (
        str(event.get("title", "Untitled kickoff"))
        if isinstance(event, dict)
        else "Untitled kickoff"
    )


def _title_words(title: str) -> set[str]:
    # Keep dotted identifiers and language suffixes intact (e.g. 2.1, C++, C#).
    return set(re.findall(r"\w+(?:\.\w+)*[+#]*", title.casefold()))


@dataclass(frozen=True)
class KickoffReviewer:
    """Identity and API client are supplied by the server, never tool arguments."""

    store: RunStore
    registrar: ProposalRegistrar | None
    owner: str
    conversation_id: str

    def read(
        self, arguments: KickoffReviewArguments, *, timeout_seconds: float | None
    ) -> KickoffReviewResult:
        candidates = self.store.recent_kickoffs(self.owner)
        current_title_words: set[str] = set()
        if arguments.run_id is not None:
            # Explicit references still go through ownership checks and may be older
            # than the bounded discovery window.
            run = (
                self.store.load(arguments.run_id)
                if self.store.owns_run(arguments.run_id, self.owner)
                else None
            )
            candidates = [run] if run is not None else []
        elif arguments.project_name.strip():
            words = _title_words(arguments.project_name)
            if not words:
                return self._not_found()
            matches = [run for run in candidates if words <= _title_words(_title(run))]
            if matches:
                candidates = matches
            else:
                # A title may have been edited through Request changes after the
                # original agent run. Inspect this conversation before giving up,
                # without scanning up to 20 approval records over HTTP.
                candidates = [
                    run
                    for run in candidates
                    if run.result is not None
                    and run.result.conversation_id == self.conversation_id
                ]
                current_title_words = words
        else:
            # An unnamed follow-up means this conversation, not an arbitrary other run.
            candidates = [
                run
                for run in candidates
                if run.result is not None
                and run.result.conversation_id == self.conversation_id
            ]
        candidates = [
            run
            for run in candidates
            if run.result is not None
            and run.result.proposal is not None
            and run.result.proposal.authoritative
        ]
        if not candidates:
            return self._not_found()
        if len(candidates) > 1:
            return KickoffReviewResult(
                status="ambiguous",
                message="Several saved kickoffs match. Which run should I review?\n"
                + "\n".join(
                    f"- {_title(run)[:60]}: {run.result.run_id}"
                    for run in candidates
                    if run.result is not None
                ),
                candidates=[
                    {"run_id": run.result.run_id, "title": _title(run)}
                    for run in candidates
                    if run.result is not None
                ],
            )
        result = candidates[0].result
        assert result is not None and result.proposal is not None
        if self.registrar is None:
            return self._unavailable()
        try:
            record = self.registrar.inspect(
                result.proposal.proposal_id,
                timeout_seconds=timeout_seconds,
                owner=self.owner,
                current=True,
            )
            if (
                record.get("run_id") != result.run_id
                or record.get("owner") != self.owner
            ):
                return self._unavailable()
            action = record.get("action")
            if not isinstance(action, dict) or action.get("tool") != "project_kickoff":
                return self._unavailable()
            if record.get("state") not in (
                "pending",
                "approved",
                "succeeded",
                "failed",
                "uncertain",
                "rejected",
                "cancelled",
                "superseded",
                "expired",
            ):
                return self._unavailable()
            # Restrict the returned record to useful status/reference data.
            evidence = {
                key: record.get(key)
                for key in ("id", "run_id", "state", "outcome", "progress")
            }
            changes = action.get("changes")
            if current_title_words:
                event = changes.get("event") if isinstance(changes, dict) else None
                title = event.get("title") if isinstance(event, dict) else None
                if not isinstance(
                    title, str
                ) or not current_title_words <= _title_words(title):
                    return self._not_found()
            if isinstance(changes, dict):
                evidence["requested"] = {
                    key: changes.get(key)
                    for key in ("event", "document_path", "issue_title")
                }
            if len(json.dumps(evidence)) > 64_000:
                return self._unavailable()
            return KickoffReviewResult(
                status="found",
                record=evidence,
                message=_summary(evidence),
            )
        except ApprovalApiError:
            return self._unavailable()

    @staticmethod
    def _not_found() -> KickoffReviewResult:
        return KickoffReviewResult(
            status="not_found",
            message="No matching saved kickoff was found for your account. Provide its run ID or original project title. Search covers your 20 most recent Assistant kickoffs; a renamed kickoff from another conversation needs its run ID. No new kickoff was created.",
        )

    @staticmethod
    def _unavailable() -> KickoffReviewResult:
        return KickoffReviewResult(
            status="unavailable",
            message="The saved kickoff was found, but its execution status could not be retrieved. Reopen its run details or check the providers directly; do not assume it completed or repeat the writes.",
        )


def _summary(record: dict[str, JsonValue]) -> str:
    """Render only recorded references; do not infer successes from proposals."""
    state = str(record["state"])
    lines = [
        f"Saved kickoff {record['run_id']} — {state}.",
        "This is recorded execution evidence, not a fresh check of the providers.",
    ]
    outcome = record.get("outcome")
    outcome = outcome if isinstance(outcome, dict) else {}
    steps = outcome.get("steps", outcome)
    steps = steps if isinstance(steps, dict) else {}
    progress = record.get("progress")
    progress = progress if isinstance(progress, dict) else {}
    unexecuted = state in {
        "pending",
        "approved",
        "rejected",
        "cancelled",
        "expired",
        "superseded",
    }
    statuses = []
    for name, label, reference in (
        ("storage", "Document", "document"),
        ("issue_tracker", "Trello card", "issue"),
        ("calendar", "Calendar event", "event"),
    ):
        step = steps.get(name, progress.get(name))
        step = step if isinstance(step, dict) else {}
        status = step.get("outcome", "not_attempted" if unexecuted else "unknown")
        if not isinstance(status, str) or status not in {
            "succeeded",
            "failed",
            "uncertain",
            "not_attempted",
        }:
            status = "unknown"
        statuses.append(status)
        line = f"- {label}: {status}."
        ref = step.get(reference)
        if isinstance(ref, dict):
            for field in ("id", "path", "title", "start", "end"):
                value = ref.get(field)
                if isinstance(value, str):
                    line += f" {field}: {json.dumps(value[:180], ensure_ascii=False)}."
        if status in {"uncertain", "unknown"}:
            line += f" Check the {label.lower()} directly before any retry."
        elif status == "failed":
            line += " Resolve the reported failure before any new approved attempt."
        elif status == "not_attempted":
            line += " No creation is recorded for this step."
        lines.append(line)
    if all(status == "succeeded" for status in statuses):
        lines.append(
            "No failed or incomplete step is recorded. Provider records may have changed since execution."
        )
    elif state in {"pending", "approved"}:
        lines.append(
            "Approval alone does not mean execution; review the pending approval/execution in run details."
        )
    lines.append("This review did not create or retry any provider records.")
    return "\n".join(lines)
