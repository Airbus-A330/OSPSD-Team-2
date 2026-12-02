# Team 2 Personal Agent — Design

This document explains the current system and the Milestone 2 target from a new
reader's perspective. It describes design and responsibility boundaries; it is
not an execution log. Historical milestone notes are preserved in
[DESIGN_HISTORY.md](DESIGN_HISTORY.md), and verification status is tracked in
[READINESS.md](READINESS.md).

## 1. Purpose and product context

Team 2 is building **Kickoff Handoff**, a personal agent for leads of small
student software teams. A lead describes a project kickoff once, reviews the
exact proposed changes, and—after authenticated approval—creates a Dropbox
document, a Trello issue, and a Google Calendar event. The same user can later
ask what happened and see confirmed, failed, uncertain, and unattempted steps.

The product is intentionally narrower than a general assistant. The canonical
scenario definitions, launch measures, and non-goals are in the
[product brief](HW3_MS2_PRODUCT_BRIEF.md).

## 2. Users and key scenarios

The pilot user is a student software-team lead who controls the three provider
destinations.

- **S1 — Set up a kickoff:** collect complete inputs, show an exact proposal,
  require approval, then execute document → issue → calendar once.
- **S2 — Check a previous kickoff:** return durable per-step outcomes and known
  references without performing provider writes.

The existing manual interface demonstrates S1 against the composed API. Real
multi-user identity, durable approval, durable status, and launch evidence are
integration gates, not capabilities that the current branch claims complete.

## 3. System architecture

```text
Browser
  |
  v
Python web interface (client only)
  |                         |
  | manual workflow         | natural-language request/status
  v                         v
Team 2 API service       Agent service
  |                         |
  |                         +-- model adapter (bounded structured decision)
  |                         +-- tool client (Team 2 API only)
  v
ProjectKickoffWorkflow
  +-- shared Cloud Storage contract -> Team 3 Dropbox or Team 6 S3 package
  +-- shared Issue Tracker contract -> Team 4 Trello package
  +-- shared Calendar contract      -> Team 2 Google provider
```

The browser never receives provider credentials and never calls providers or a
database directly. The interface calls Team 2 services; the agent's tools call
the Team 2 API. Provider SDKs remain behind their shared contract adapters.

The agent is a separate tracked FastAPI service. Its model and tool boundaries
call the Team 2 API rather than provider packages. The interface treats the
agent and account clients as explicit integration boundaries and fails closed
when either required service is unavailable.

## 4. Component responsibilities

| Component | Responsibility | Must not do |
| --- | --- | --- |
| `interface/` | Render the scenario, exact proposal, progress, and actionable results; call backend services | Call providers, store credentials, or treat browser state as identity/approval |
| Agent service | Bound model turns/time/tools, persist run status, propose exact actions, and call approved tools | Let model output bypass policy, identity, or approval enforcement |
| `app/api/` | Parse HTTP input, authenticate at the service boundary, and serialize contract responses | Contain provider-specific behavior |
| `ProjectKickoffWorkflow` | Execute the fixed three-step sequence and preserve per-step outcomes | Select provider implementations or retry uncertain writes |
| Composition modules | Select and construct configured vertical implementations | Put selection conditionals inside workflow behavior |
| Provider adapters | Translate shared requests/results/errors and own provider clients | Expose SDK objects or raw provider failures |
| Durable state/approval layer | Own users, runs, immutable proposals, approval claims, and recovery | Trust a browser session ID or model assertion as user identity |

## 5. Request and agent execution trace

For manual S1, the interface receives user input, shows the exact values for
review, and submits one request to `POST /workflows/project-kickoff`. The API
constructs configured verticals before any write. The workflow creates the
document, then issue, then event, and returns one combined result.

For an agent-driven S1 request, the target flow is:

1. derive the user from verified credentials;
2. ask the model for a bounded, schema-validated decision;
3. clarify missing values or persist an exact proposal;
4. show provider, target, before/after values, and effects;
5. bind approval to the current proposal digest and authenticated user;
6. atomically claim the approved run for execution;
7. invoke the same Team 2 workflow API once;
8. persist each result and return it to the interface.

The model may propose or request a tool. Deterministic code validates identity,
ownership, approval, time/tool budgets, arguments, and policy before dispatch.

### Implemented agent boundary

`agent_service/` contains a small explicit model/tool loop behind a stable
`ModelClient`. `OpenAIResponsesModel` supplies the real structured-output
adapter, while `ScriptedModel` drives credential-free tests. The registered
tools can retrieve a known event through the Team 2 API or construct an exact,
digest-bound kickoff proposal. The write path deliberately stops at
`approval_required`; model output cannot directly execute provider mutations.

The service enforces step, elapsed-time, token, available-cost, cancellation,
and tool-output limits in deterministic code. Unknown tools and malformed
arguments never reach the API. SQLite implements the development `RunStore` and
persists stopped runs, proposals, sanitized traces, and cancellation across
process restarts. Deployment uses the same store operations against shared PostgreSQL.
Configuration, operation details, and evidence limits are documented in
[AGENT.md](AGENT.md).

## 6. Identity and trust boundaries

### Identity and provider-connection migration (#96)

The existing single-account endpoints are not a multi-user security boundary.
The target request seams are `identity(Request) -> stable user ID`,
`permission(owner, connection_set_id)`, and a context-managed
`workflow(owner, connection_set_id)`. Every service must validate the user's
credential; neither a supplied owner nor a service-only header proves identity.
Runs, conversations, proposals, approvals and provider connections must be
queried by owner, including cancellation and execution paths. Existing unowned
records cannot be attributed to a user automatically.

Provider tokens must be encrypted with an authenticated cipher, with the key
stored separately from the database. Bind ciphertext to its owner and provider,
and remove stored credentials on disconnect. Reconnect replaces the credential.
Provider construction must accept the selected owner's connection directly;
process environment mutation is unsafe for concurrent requests. Team 4 Trello
v1.2.0 supports per-instance bearer or key/token credentials and an explicit list;
the per-user builder validates and supplies all required values. No shared credential
fallback is acceptable. Session revocation, expiration, recovery, and provider
refresh must be enforced independently of approval. The current preview must
not be presented as a multi-user release while these paths remain incomplete.

The real-person onboarding walkthrough is **PENDING EXTERNAL VERIFICATION**.
Controlled tests and a documented procedure cannot substitute for that record.

Each process limits token exchanges to 10 per minute per peer, and agent
submissions and protected connection/approval mutations to 30 per minute per
peer and per presented session. Rejections return 429 before dispatch and log
only the category. This is a bounded process-local safeguard, not a distributed
limit: deployments behind a proxy need correctly configured peer addressing and
multiple workers do not share counters.

The development API exchanges a verified Google ID token for a hashed, expiring,
revocable bearer session in SQLite and validates that session on protected API
and agent routes. The deployed API and agent resolve sessions and run ownership through the same PostgreSQL `DATABASE_URL`. Local SQLite uses `IDENTITY_DATABASE` and `AGENT_STATE_DATABASE` on the shared volume; `GOOGLE_SIGNIN_CLIENT_ID` is the expected Google token audience.
Agent runs and their conversation IDs are owner-scoped; legacy unowned runs are
inaccessible over HTTP. The approved execution API checks run ownership and
stores owner-scoped exact actions and approvals, including the connection set.

The workflow resolver checks connection-set ownership and loads the owner's
encrypted Calendar, Storage and Issue Tracker connections before calling an
injected per-user builder. Calendar and Dropbox clients can be constructed from
per-user refresh credentials; the Issue Tracker builder uses Team 4 v1.2.0 with
explicit credentials and list. The configured approval API claims an owned,
approved exact action before invoking that resolver. Direct Calendar operations
use the authenticated owner's connection; the legacy direct workflow fails
closed. The agent forwards the validated
session to the API over HTTPS or loopback HTTP without following redirects; the
API validates it again. The browser does not yet implement
sign-in or provider OAuth onboarding. Connection status and local disconnect are
available; raw-credential registration is restricted to explicitly configured
tests. Remote revocation is not attempted. Google account recovery belongs to Google; after a revoked or
expired application session, sign in again with Google to obtain a new session
for the same internal user. Revoked sessions stay revoked. Live provider verification,
and durable production database deployment remain open. Existing process-wide provider setup is not a
multi-user resolver and must not be enabled as a fallback.

The browser is untrusted input. A server-side session may support navigation but
is not proof of identity. The backend must derive the user from verified
credentials, scope every run/approval/provider connection to that user, and
reject cross-user identifiers before any provider call.

Provider OAuth material and service API keys are runtime secrets. They must not
be included in prompts, tool results, telemetry, or repository evidence. The
raw-credential registration API is disabled in the normal application. The
server has authorization and callback routes with single-use, provider-bound
state and encrypted PKCE verifiers; live provider behavior remains unverified.
The model is also untrusted: its text and tool arguments
are validated like any other caller input.

## 7. Approval and execution model

Approval applies to an immutable action artifact: operation, target, exact
values, affected providers, and a digest. Editing or regenerating the proposal
invalidates prior approval. Rejection performs no write. A durable atomic claim
prevents two workers or a replayed approval from executing the same proposal.

The agent registers an exact proposal with the authoritative approval API and
returns its issued identifier and digest. Execution requires approval by the
same owner and revalidates the current connection set. The preview interface
has not yet integrated this authenticated approval flow.

## 8. Persistence and recovery

Authoritative users, conversations, runs, proposals, approvals, tool attempts,
and outcomes belong in durable backend storage. Client memory is only temporary
view state. On restart, the service must recover completed results and pending
approval without guessing that an in-flight provider write failed.

Each provider attempt records started/confirmed/failed/uncertain state. A lost
response after a write remains uncertain until reconciled. The system does not
automatically retry writes or claim rollback of provider effects.

## 9. Vertical integrations

### HW3 Milestone 1: workflow configuration and partial failure (#84)

`WORKFLOW_IMPLEMENTATION=configured` selects real construction outside the
workflow. `CALENDAR_IMPLEMENTATION`, `STORAGE_IMPLEMENTATION`, and
`ISSUE_TRACKER_IMPLEMENTATION` select the supported packages. Configuration is
validated before the first write, and client cleanup is owned by composition.

The fixed order is Storage → Issue Tracker → Calendar. Failure stops downstream
steps and retains confirmed earlier outcomes. Controlled implementations can
force each step to fail; they verify orchestration behavior but do not count as
a genuine package swap.

### HW3 Milestone 1: Calendar composition entry point (issue #81)

The Calendar adapter consumes the tagged shared `CalendarService` contract and
reuses Team 2's Google provider boundary. Google request construction, response
translation, and credentials stay outside orchestration.

### Storage and Issue Tracker

The storage composition boundary selects either Team 3's tagged Dropbox package
or Team 6's tagged S3 package through the same shared Cloud Storage contract.
Selection and provider settings remain outside workflow code. The configured
issue implementation is Team 4's tagged Trello package through the shared Issue
Tracker contract. Package versions and construction settings are in
`pyproject.toml`, `STORAGE.md`, and `ISSUE_TRACKER_HANDOFF.md`.

## 10. Model-versus-code decisions

The model may interpret intent, ask a clarification, and propose one of the
documented actions. Code owns schema validation, authorization, approval,
provider selection, sequencing, deadlines, cancellation, retry policy, state,
and response rendering. This boundary makes safety behavior deterministic and
testable even when model output is wrong or adversarial.

## 11. Failure behavior and reconciliation

The combined workflow identifies the failed step and reports earlier confirmed
steps separately from unattempted steps. Known provider rejections map to the
documented service error model. A timeout or lost response after a write is
non-retryable uncertainty, not a definite failure.

Users must not resubmit an uncertain workflow blindly. S2 and operator guidance
use retained references and authorized reads where available; otherwise they
state the specific manual provider check. Automatic compensation is out of scope
because it is another mutation requiring its own authorization and can also fail.

## 12. Security model

Security enforcement is server-side and deny-by-default:

- authenticated identity is required for user data and provider connections;
- object ownership is checked before returning data or dispatching a tool;
- approval is bound to user, run, proposal digest, and current revision;
- tool names and argument schemas are allowlisted;
- run time, model turns, and tool calls are bounded;
- cancellation is checked before and after external calls;
- secrets and private provider payloads are excluded from model context and
  telemetry;
- remote service URLs require TLS, and CSRF/session protections apply to the UI.

The readiness ledger requires explicit isolation, credential lifecycle,
approval-replay, prompt-injection, cancellation, and restart evidence before a
release is marked ready.

## 13. Major design decisions and tradeoffs

1. **One narrow product instead of general chat.** This reduces tool authority
   and creates observable success criteria. Revisit only after S1/S2 evidence.
2. **Shared package contracts, local adapters.** This prevents provider SDK
   leakage while accepting small construction adapters. Revisit if a shared
   contract cannot express required behavior.
3. **Exact approval before writes.** This adds persistence and UI work but makes
   user intent auditable and prevents stale approval. It is a launch gate.
4. **No automatic write retry or rollback.** This preserves ambiguity instead of
   causing duplicates. Revisit only with provider-backed idempotency/reconciliation.
5. **Interface remains a client.** It avoids duplicated policy and credentials;
   backend availability is therefore a product dependency.

## 14. Verification strategy

Automated tests use controlled verticals, transports, and model decisions for
deterministic contract, partial-failure, UI, security, and orchestration checks.
Opt-in tests cover real providers. Real-model evaluations, uncoached usability,
two-user isolation, deployment traceability, alert delivery, load/capacity,
backup restore, and recovery rehearsals require retained execution records.

Procedures do not count as proof. [READINESS.md](READINESS.md) is the canonical
ledger, and [evidence/README.md](evidence/README.md) defines the record format.

## 15. External and internal design reviews

### External design review — Faisal (Team 6)

Faisal reviewed the Milestone 1 integration boundary and identified package-swap
and provider compatibility constraints. The response retained configuration
outside workflow code, documented incompatible candidate packages, and did not
misrepresent controlled fakes as a genuine second implementation. Historical
details are in [DESIGN_HISTORY.md](DESIGN_HISTORY.md).

Milestone 2 review comments, reviewer identity, response, and resolving commit
must be retained in a concrete evidence record rather than represented by a bare
issue link.

## 16. Known limitations and future changes

- The agent service is implemented, but repeated real-model evaluations and a
  measured before/after improvement remain manual evidence gates.
- The backend and agent integrate session identity and authoritative proposals;
  the preview interface does not yet integrate the full approval flow.
- Provider OAuth and the complete integration remain subject to live and human
  verification. Direct Calendar operations use authenticated per-user
  connections; agent-proposed S1 kickoff writes use the approved workflow.
- The interface is a local single-test-account preview and has no completed
  uncoached usability record.
- Production multi-user persistence and deployment, complete API isolation
  coverage, deployed end-to-end correlation, load, alert delivery,
  backup restoration, game day, cost measurement, and dated teardown evidence
  remain release gates.
- Historical HW2 evidence demonstrates earlier operational capabilities but
  does not prove the future Milestone 2 release.
- Team 6 storage is installed and covered by controlled integration tests, but
  real S3 verification and a same-image hosted configuration swap have not been
  retained. Its upstream adapter also uses check-then-put creation, SDK retries,
  and exposes no public client-close method; see [STORAGE.md](STORAGE.md).

## Compatibility anchors

### HW3 Milestone 2: Kickoff Handoff planning design

The product scope and technical plan are summarized in Sections 1–14 above.

### HW3 deployment and request trace (#85)

The Milestone 1 three-provider trace is preserved in
[DESIGN_HISTORY.md](DESIGN_HISTORY.md#hw3-deployment-and-request-trace-85).
Current Milestone 2 deployment evidence must be tied to the exact release in
[READINESS.md](READINESS.md).
