# Extra Credit — Second Interface (terminal client)

Date/time: 2026-12-02 (local implementation verification)
Performed by: implementation pass on branch `hw3-ms2-extra-credits`
Commit: base `ba66a0c886d8bef6eb658b88ebca81ea872ce8dc`; implementation commit PENDING (record the SHA after the change is committed)
Release/tag: NOT APPLICABLE
Environment: local (Windows 11, Python 3.12 via `uv`) and controlled pytest stacks
Deployment ID: NOT APPLICABLE
CI run: NOT RETAINED (record the exact-commit CI run after push)
Image: NOT APPLICABLE

## Purpose

The assignment asks for a second interface, such as a terminal client alongside
the web application, that uses the same API without changes to the API service.

## What was built

- `interface/cli.py` provides `status`, `ask` (with `--continue RUN_ID`), `run`,
  `approve RUN_ID --digest DIGEST`, `reject`, and `usage` (the EC3 page's
  terminal equivalent).
- It reuses `HTTPAccountClient` and `HTTPAgentClient`. The only shared change
  is `session_agent_client()` in `interface/agent_client.py`. The web interface
  and the CLI both use it to bind the agent client to a session's approval API
  and connection set. The web composition behaves exactly as before.
- Authentication reuses an already-issued Team 2 session (`TEAM2_SESSION_TOKEN`);
  there is no second login system.
- **No API-service change was needed for EC1.** The CLI uses
  `/connections`, `/agent/requests`, `/agent/runs/{id}`, `/agent/runs/{id}/cancel`
  and `/approved/proposals/{id}[/approve|/execute]`, all of which already existed.
  `usage` calls `/usage/summary`, which was added for EC3, not for the CLI.

## Procedure

```bash
uv run --locked python -m pytest -q interface/tests/test_cli.py
uv run --locked python -m pytest -q interface/tests
```

Real-process smoke check: the actual API (`uvicorn app.main:app`) ran on
loopback port 18000 with temporary SQLite databases and no provider credentials.
A session was issued directly through `IdentityStore` for a synthetic subject.
The agent service was intentionally not running.

## Expected

The CLI reaches the same backend contracts as the web interface. Identity
comes only from the bearer session. Approval is bound to the reviewed digest
and the API's authoritative proposal. Stale or cross-user operations fail closed
before provider calls. No secrets or raw responses are printed.

## Observed

`interface/tests/test_cli.py`: **24 passed**. These tests drive `cli.main()`
through the real `HTTPAccountClient`/`HTTPAgentClient`. Behind them run the
actual identity store, agent service app, proposal registrar, approval API and
per-user connection store; only the provider workflow is controlled. They cover:

| Case | Result |
| --- | --- |
| `status` with no session contacts no service | PASS |
| `status` reports connected / disconnected / needs attention without credentials | PASS |
| Forged/revoked session → signed out (status) or "Authentication required" (ask/run/usage) | PASS |
| `ask` prints exact changes and digest; no provider call before approval | PASS |
| `approve` with the reviewed digest executes storage → issue → calendar once | PASS |
| Replayed `approve` is refused; provider calls stay at one execution | PASS |
| Altered digest fails closed; no `/approve` request is sent | PASS |
| Connection set changed after review → approval refused, zero provider calls | PASS |
| `reject` cancels; later `approve` refused | PASS |
| User B cannot `run`, `approve`, `reject` or `--continue` user A's run | PASS |
| `--continue` sends only the conversation ID, never `user_id`/`owner` | PASS |
| Malformed run IDs/digests rejected before any request (exit 2) | PASS |
| Lost `/execute` response reported as uncertain; later `run` shows the recorded outcome | PASS |
| 500 response with secret-bearing body is not echoed; token never printed | PASS |
| Invalid service URL rejected without echoing it | PASS |
| ANSI escape and bidi-override characters in proposal text are escaped | PASS |
| CLI imports only stdlib, `httpx`, `pydantic` and existing `interface` clients | PASS |
| `usage` reflects real CLI activity without identifiers | PASS |

The existing boundary test
`test_client_import_boundary_has_no_provider_database_or_workflow_execution`
also covers `interface/cli.py` (no Google/Dropbox/Trello SDK, `sqlite3`, or
workflow composition imports).

Real-process transcript (2026-12-02, token values redacted, exit codes shown):

```text
$ python -m interface.cli status            # no session
Signed in: no
Signed out. Set TEAM2_SESSION_TOKEN to a current Team 2 session.      exit=0
$ python -m interface.cli usage             # no session
Authentication required. Set TEAM2_SESSION_TOKEN to a current Team 2 session.   exit=1
$ TEAM2_SESSION_TOKEN=<issued> python -m interface.cli status
Signed in: yes

Calendar: disconnected (Connect Calendar.)
Dropbox: disconnected (Connect Cloud Storage.)
Trello: disconnected (Connect Issue Tracker.)                         exit=0
$ TEAM2_SESSION_TOKEN=<issued> python -m interface.cli usage
No product usage has been recorded yet.                               exit=0
$ TEAM2_SESSION_TOKEN=<forged> python -m interface.cli status
Signed in: no
Session expired. Set TEAM2_SESSION_TOKEN to a current Team 2 session. exit=0
$ TEAM2_SESSION_TOKEN=<issued> python -m interface.cli run run-0123   # agent not running
Could not reach or understand a Team 2 service. Nothing is confirmed; check `run` before retrying.   exit=1
$ python -m interface.cli run ../x
python -m interface.cli run: error: argument run_id: malformed run ID   exit=2
```

The session token did not appear in the API process log. This transcript was captured on the
previous base `7195166` (SQLite stores), before upstream `ba66a0c` added shared
PostgreSQL state. The CLI code is unaffected by that change, and the 24 CLI tests
were rerun and passed on `ba66a0c`.

## Result

PASS for the implemented interface and its automated and local-process checks.

## Limitations

- No live `ask`/`approve` against the deployed agent, model and real providers
  was performed in this pass. That path is proven with the actual services plus
  a scripted model and controlled workflow. Record a live CLI run (for example
  during the EC2 demonstration) before calling it live-verified.
- The CLI reuses a web-issued session; it cannot sign in or connect providers.
- Each `ask` is a new conversation unless `--continue` is used, and no message
  history is sent (same as the web client).
- No screenshots were produced; the transcript above is the retained output.
