"""Terminal interface for Kickoff Handoff.

A presentation layer over the same HTTP clients the web interface uses. It
holds no provider credentials, opens no database, and never treats agent text
or local state as approval: approval goes through the API's authoritative
proposal routes, and only for the exact digest the user reviewed.
"""

import argparse
import asyncio
import io
from collections.abc import Mapping, Sequence
import os
import re
import sys
import unicodedata

import httpx
from pydantic import ValidationError

from interface.account_client import HTTPAccountClient
from interface.agent_client import HTTPAgentClient, session_agent_client
from interface.clients import AgentView, ExecutionView

DEFAULT_API_URL = "http://127.0.0.1:8000"
DEFAULT_AGENT_URL = "http://127.0.0.1:8001"
RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
DIGEST = re.compile(r"[0-9a-f]{64}")
PROVIDER_NAMES = {
    "calendar": "Calendar",
    "storage": "Dropbox",
    "issue_tracker": "Trello",
}
CONNECTION_STATES = {
    "connected": "connected",
    "disconnected": "disconnected",
    "attention": "needs attention",
    "unavailable": "unavailable",
}
AUTH_REQUIRED = (
    "Authentication required. Set TEAM2_SESSION_TOKEN to a current Team 2 session."
)
STATUS_MESSAGES = {
    401: AUTH_REQUIRED,
    403: "Not authorized for this action. Check `status`; a provider may need "
    "to be reconnected before a new proposal is reviewed.",
    404: "Run not found. It may not exist or may belong to another user.",
    409: "The proposal changed or is no longer valid. Review the current "
    "proposal with `run` before deciding again.",
    429: "Too many requests. Wait a moment before trying again.",
    503: "A Team 2 service is unavailable. Try again later.",
}
STALE_PROPOSAL = (
    "The proposal changed; review the current proposal with "
    "`python -m interface.cli run {run_id}` before approving."
)
UNCERTAIN = (
    "The operation is uncertain; do not retry automatically. "
    "Inspect recorded outcomes with `python -m interface.cli run {run_id}`."
)


class CommandError(Exception):
    """A user-facing failure; its message is safe to print."""


def safe_text(value: object) -> str:
    """Neutralize terminal control and bidi characters in untrusted text.

    Proposal content comes from a model and providers. Escape sequences could
    otherwise rewrite the terminal and hide what is actually being approved.
    """
    return "".join(
        character
        if character in "\n\t" or not unicodedata.category(character).startswith("C")
        else f"\\u{ord(character):04x}"
        for character in str(value)
    )


def _indent(text: str, prefix: str) -> str:
    return "\n".join(prefix + line for line in safe_text(text).splitlines() or [""])


def _run_id(value: str) -> str:
    if not RUN_ID.fullmatch(value):
        raise argparse.ArgumentTypeError("malformed run ID")
    return value


def _digest(value: str) -> str:
    if not DIGEST.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "the digest must be the 64-character value shown by `run`"
        )
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m interface.cli",
        description="Kickoff Handoff terminal interface. Uses TEAM2_SESSION_TOKEN.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="Show sign-in and provider connection status")
    ask = commands.add_parser("ask", help="Send a request to the agent")
    ask.add_argument("message")
    ask.add_argument(
        "--continue",
        dest="continue_run",
        type=_run_id,
        metavar="RUN_ID",
        help="Reply in the same conversation as an earlier run",
    )
    run = commands.add_parser("run", help="Show a run, its proposal and outcomes")
    run.add_argument("run_id", type=_run_id)
    approve = commands.add_parser("approve", help="Approve the exact reviewed proposal")
    approve.add_argument("run_id", type=_run_id)
    approve.add_argument(
        "--digest",
        type=_digest,
        required=True,
        help="Proposal digest shown by `run`; approval fails if it changed",
    )
    reject = commands.add_parser("reject", help="Reject the current proposal")
    reject.add_argument("run_id", type=_run_id)
    commands.add_parser("usage", help="Show aggregate product usage counts")
    return parser


async def _status(account: HTTPAccountClient) -> list[str]:
    view = await account.status()
    if not view.signed_in:
        return [
            "Signed in: no",
            f"{view.label}. Set TEAM2_SESSION_TOKEN to a current Team 2 session.",
        ]
    lines = ["Signed in: yes", ""]
    for connection in view.connections:
        name = PROVIDER_NAMES.get(connection.provider, connection.provider)
        state = CONNECTION_STATES.get(connection.state, connection.state)
        line = f"{name}: {state}"
        if connection.state != "connected":
            line += f" ({connection.message})"
        lines.append(line)
    return lines


async def _usage(account: HTTPAccountClient) -> list[str]:
    view = await account.usage()
    if view is None:
        raise CommandError(AUTH_REQUIRED)
    if view.empty:
        return ["No product usage has been recorded yet."]
    rate = (
        "n/a"
        if view.approved_change_rate is None
        else f"{view.approved_change_rate:.0%}"
    )
    return [
        f"Window: {view.start} to {view.end}",
        f"Requests: {view.requests}",
        f"Approved changes: {view.approved_changes} / {view.requests} ({rate})",
        f"Active users (last 5 minutes): {view.active_users_last_5_minutes}",
        "",
        "Sessions over time (UTC):",
        *(f"  {day}  {count}" for day, count in view.sessions_over_time),
    ]


def _approval_line(view: AgentView) -> str:
    if view.result is not None:
        return f"Approval: approved; execution {view.result.state}"
    if view.state == "cancelled":
        return "Approval: rejected or cancelled"
    if view.proposal is None:
        return "Approval: none requested"
    if "approve" in view.available_decisions:
        return "Approval: pending your decision"
    return "Approval: unavailable (proposal is not registered for approval)"


def _render_result(result: ExecutionView) -> list[str]:
    lines = ["Outcomes:"]
    for step in result.steps:
        lines.append(f"  - {step.name}: {step.state}")
        lines.extend(
            f"      {key}: {safe_text(value)}" for key, value in step.details.items()
        )
    lines.append(f"Next step: {safe_text(result.guidance)}")
    return lines


def _render_view(view: AgentView) -> list[str]:
    lines = [
        f"Run: {view.run_id}",
        f"Status: {view.state}",
        f"Message: {safe_text(view.message)}",
        _approval_line(view),
    ]
    proposal = view.proposal
    if proposal is not None and view.result is None:
        lines += [
            "",
            f"Proposal: {safe_text(proposal.proposal_id)}",
            f"Digest: {proposal.digest}",
            "Exact changes:",
        ]
        for change in proposal.changes:
            lines.append(
                f"  - {change.operation} | {safe_text(change.provider)} | "
                f"{safe_text(change.target)}"
            )
            for key, value in change.after.items():
                if "\n" in value:
                    lines.append(f"      {safe_text(key)}:")
                    lines.append(_indent(value, "        | "))
                else:
                    lines.append(f"      {safe_text(key)}: {safe_text(value)}")
        if proposal.effects:
            lines.append("Effects:")
            lines.extend(f"  - {safe_text(effect)}" for effect in proposal.effects)
        if "approve" in view.available_decisions:
            lines += [
                "",
                "To approve exactly these changes:",
                f"  python -m interface.cli approve {view.run_id} "
                f"--digest {proposal.digest}",
                f"To reject: python -m interface.cli reject {view.run_id}",
            ]
    if view.result is not None:
        lines += ["", *_render_result(view.result)]
    return lines


async def _decide(
    agent: HTTPAgentClient, run_id: str, approve_digest: str | None
) -> list[str]:
    """Re-read the authoritative proposal, then decide only if it is unchanged."""
    view = await agent.refresh(run_id)
    proposal = view.proposal
    if view.state != "awaiting approval" or proposal is None or view.result:
        raise CommandError(
            f"No proposal is awaiting a decision for this run (status: {view.state})."
        )
    decision = "approve" if approve_digest is not None else "reject"
    if decision not in view.available_decisions:
        raise CommandError(
            "This proposal cannot be approved because the approval service did "
            "not register it. Ask the agent again after checking `status`."
        )
    if approve_digest is not None and approve_digest != proposal.digest:
        raise CommandError(STALE_PROPOSAL.format(run_id=run_id))
    try:
        result = await agent.decide(
            run_id, proposal.proposal_id, proposal.digest, decision, ""
        )
    except ValueError:
        raise CommandError(STALE_PROPOSAL.format(run_id=run_id)) from None
    except httpx.HTTPStatusError as error:
        if error.response.status_code < 500:
            raise
        raise CommandError(UNCERTAIN.format(run_id=run_id)) from None
    except httpx.HTTPError:
        # Once a decision is sent, a lost or unreadable response proves nothing.
        raise CommandError(UNCERTAIN.format(run_id=run_id)) from None
    return _render_view(result)


async def _execute(
    args: argparse.Namespace, account: HTTPAccountClient, agent: HTTPAgentClient
) -> list[str]:
    if args.command == "status":
        return await _status(account)
    if not account.session_token():
        raise CommandError(AUTH_REQUIRED)
    if args.command == "ask":
        if args.continue_run:
            await agent.refresh(args.continue_run)
        return _render_view(await agent.submit(args.message))
    if args.command == "usage":
        return await _usage(account)
    if args.command == "run":
        return _render_view(await agent.refresh(args.run_id))
    return await _decide(
        agent, args.run_id, args.digest if args.command == "approve" else None
    )


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """Run one command and return its process exit status."""
    args = _parser().parse_args(argv)
    settings = os.environ if environ is None else environ
    api_url = settings.get("INTERFACE_API_URL", DEFAULT_API_URL)
    try:
        account = HTTPAccountClient(
            api_url,
            token=settings.get("TEAM2_SESSION_TOKEN", "").strip(),
            transport=transport,
        )
        agent = session_agent_client(
            settings.get("INTERFACE_AGENT_URL", DEFAULT_AGENT_URL),
            api_url,
            account,
            transport=transport,
        )
    except ValueError as error:
        # validate_service_url names the setting but never echoes the URL.
        print(str(error), file=sys.stderr)
        return 2
    try:
        lines = asyncio.run(_execute(args, account, agent))
    except CommandError as error:
        print(str(error), file=sys.stderr)
        return 1
    except httpx.HTTPStatusError as error:
        print(
            STATUS_MESSAGES.get(
                error.response.status_code,
                "The Team 2 service rejected the request.",
            ),
            file=sys.stderr,
        )
        return 1
    except ValidationError:
        print("A Team 2 service returned an unexpected response.", file=sys.stderr)
        return 1
    except ValueError:
        # The agent client raises this when the authoritative proposal no
        # longer matches the run; that is never approvable.
        print(
            "The proposal or session is no longer current. Review the run "
            "again with `run` before deciding.",
            file=sys.stderr,
        )
        return 1
    except httpx.HTTPError:
        print(
            "Could not reach or understand a Team 2 service. Nothing is "
            "confirmed; check `run` before retrying.",
            file=sys.stderr,
        )
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        # Redirected Windows output may not encode every character in a proposal.
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")
    sys.exit(main())
