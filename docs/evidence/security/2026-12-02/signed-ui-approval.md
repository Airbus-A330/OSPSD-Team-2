# Signed-in browser approval with controlled providers

- Date/time: 2026-12-02T15:58:00-05:00 to shortly after 15:59:46-05:00 (retained screenshots through refresh; exact logout time not retained)
- Performed by: Maksym Yemelianenko (manual Chrome sign-in and exact approval); coding assistant (local composition and ledger verification)
- Commit: integration candidate `f977b52b5e5fed8963a40af9fe98143c9eac9106`, with auth modules from #109 `3347014f9a5c1435424a7b7423b5654122469dcf`
- Release/tag: NOT APPLICABLE
- Environment: localhost, actual Team 2 browser UI, real Google identity, SQLite, ScriptedModel and controlled providers
- Deployment ID: NOT APPLICABLE
- CI run: NOT APPLICABLE
- Image: NOT APPLICABLE

## Purpose

Verify the gap left by the isolated sign-in probe: an actual signed-in browser
can obtain and explicitly approve exactly one server-issued proposal and read
back the recorded outcome without executing again.

## Procedure

Served the real UI at `http://localhost:18209/` using the [local composition](signed-ui-runner.py.txt).
It uses the #109 auth modules staged as described in the [auth seam record](auth-seams.md).
The browser posts the Google credential to the UI; the UI exchanges it using
#109's real `/auth/google` route. Only the UI session cookie goes back to the
browser. The server-side UI adapter uses the application bearer for agent and
approval HTTP calls, and the agent delegates the current request's bearer to
approval registration. The local composition uses in-process HTTP relay and
controlled pre-configured connection sets instead of live provider onboarding.

To reproduce, stage the six #109 modules as above, then from the integration
worktree run the retained script with the team's approved OAuth web client ID
set in `GOOGLE_SIGNIN_CLIENT_ID` and the locked virtual environment installed:

```bash
PYTHONPATH=. .venv/bin/python docs/evidence/security/2026-12-02/signed-ui-runner.py.txt
```

Signed in in Chrome, sent `Prepare a controlled kickoff`, reviewed the exact
proposal, clicked **Approve this exact version** once and then **Refresh run
status**. The running local version preceded only formatting and a signed-out
assistant error-status adjustment in the candidate; sign-in and approval logic
were unchanged. The candidate additionally passed `make check` (1,315 passed,
3 live skipped), `make conformance` (54 passed), and offline `make container-build`
and `make container-check` (default API/agent/UI startup and assets only).

## Expected and observed

- The signed-in UI showed a proposal ID, digest, exact targets and changes. The
  before-approval SQLite query matched the displayed ID/digest, `pending`,
  and zero progress rows.
- Explicit approval succeeded and returned `synthetic-document`,
  `synthetic-issue`, and `synthetic-event`; SQLite recorded all three steps
  as succeeded under one proposal.
- Refresh showed the same references. An independent read-only hash over
  approvals, budgets, progress and cancellation rows was unchanged.
- After sign-out, the SQLite session table held zero active application sessions.
- In a separate controlled TestClient run with two synthetic Google subjects,
  the other browser could not approve the proposal or see the owner's result;
  a second approval submission was denied and logout cleared UI access.

## Artifacts

[Exact proposal](signed-ui-proposal.png), [approved result](signed-ui-result.png),
[read-back after refresh](signed-ui-refresh.png), [local composition](signed-ui-runner.py.txt).

## Result

PASS — live browser identity to approval and read-back with controlled writes.

## Limitations

Not a deployed or merged build. Providers were simulated, the model was
scripted, and the live browser test used one account. Two-user isolation was
checked with synthetic subjects. This was a guided test, not an uncoached
external walkthrough. Durable service state is authoritative, but local browser
presentation sessions are process-local; this composition is not public hosting
or evidence of provider onboarding.
