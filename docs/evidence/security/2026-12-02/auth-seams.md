# Controlled #96/#97 authentication seam check

Date/time: see [timestamped output](auth-seams.txt)
Performed by: OpenAI coding assistant (automated)
Commit: `ec0897ac77b2b9c4dbb52d9173d9de5918874246` (#108), with isolated auth modules from `3347014f9a5c1435424a7b7423b5654122469dcf` (#109)
Release/tag: NOT APPLICABLE
Environment: local controlled composition
Deployment ID: NOT APPLICABLE
CI run: NOT APPLICABLE
Image: NOT APPLICABLE

## Purpose

Check that #109's session and connection resolution can supply #108's identity,
permission and workflow seams without weakening its approval enforcement.

## Procedure

Ran `PYTHONPATH=. .venv/bin/python /tmp/check-issue97-auth-seams.py` at the #108 checkout.
The [retained harness](auth-seams-runner.py.txt) expects the six `.py` modules
`identity`, `identity_http`, `provider_connections`, `provider_oauth`,
`user_providers`, and `user_workflow` extracted from `app/` at the cited #109
SHA into `/tmp/issue97-auth-seams/`. It loaded the session, identity HTTP, encrypted connection
store and resolver modules from #109. It mounted auth routes separately from the
legacy write guard, stubbed Google subject verification, and used actual
`HTTPAgentClient`, `AgentService`, approval HTTP routes and kickoff orchestration
with in-process HTTP transport and controlled providers.

## Expected

Two distinct sessions; Alice's exact proposal causes no calls before approval;
Bob cannot inspect or approve it. Alice can approve and execute once. Connection
rotation invalidates a second pending proposal, and logout revokes both agent
and API access.

## Observed

All assertions passed: Bob's requests received 404, a replay received 409,
the old connection-set approval received 403, and requests with the revoked
session received 401. The only calls were the three controlled writes for
Alice's explicitly approved proposal.

## Artifacts

[Timestamped test output](auth-seams.txt).

## Result

PASS (controlled seam check only).

## Limitations

The harness is not stock startup or a merge of either PR. No browser sign-in,
real Google identity verification, provider OAuth, live writes or human
walkthrough occurred. Identity/onboarding routes need explicit mounts outside
#108's legacy write guard; adding those routes behind the existing guard returns
403. The browser must still hand a verified, per-user session to the adapters.
