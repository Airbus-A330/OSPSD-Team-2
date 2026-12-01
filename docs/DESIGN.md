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

## HW3 Milestone 2: approval-store foundation (#97, integration pending)

`app.approvals.ApprovalStore` adds an exact-action approval ledger alongside,
not instead of, #95's conversation/run store. Pass a database path on a durable
volume; SQLite transactions serialize proposal replacement and approval claims
across workers. There is no new dependency and no provider implementation here.

The immutable stored snapshot covers tool, HTTP method, target, provider
connection reference, and exact changes. The API supplies verified owner identity
separately. Creating a replacement proposal supersedes prior unclaimed proposals
for the same owner/run, including already-approved ones. Approval checks the
presented digest, owner, current status, and expiration. Dispatch consumes that
approval atomically and commits `uncertain` **before** a provider call. A restart
never reclaims that record or automatically repeats a mutation. Only an execution
worker records sanitized confirmed/failed/uncertain outcomes. A lost response is
not a confirmed failure, and no rollback or exactly-once provider effect is claimed.

Cancellation stops unclaimed proposals without erasing in-flight/completed
outcomes. It does not interrupt a network call or undo its effects. Cancellation before a proposal exists is persisted in a separate owner/run
cancellation table so a future proposal cannot revive it after restart. The
agent must also stop its own model/read loop when a run is cancelled. Interrupted dispatch remains uncertain until an
explicit provider reconciliation confirms its outcome; automatic retries are not
implemented.

`app.approval_api.create_approval_app` provides a separate approval-only HTTP
composition. It requires injected credential verification and an API-owned action
registry/provider dispatcher; neither has a permissive default. Identity is
checked on every request, permission is checked at proposal/approval/dispatch,
and the dispatcher receives the stored action rather than an execution request
body. It exposes no legacy mutation routes. Confirmed and uncertain outcomes
remain distinct, and exceptions after dispatch are recorded as uncertain without
returning raw provider diagnostics. HTTP tests exercise this application over real
SQLite with controlled identity/dispatch implementations.

**Production defaults now fail closed:** main and hosted factories deny legacy
POST/PUT/PATCH/DELETE before dependency setup, including requests carrying the old
service key. Those write operations are omitted from default OpenAPI. The only
configured write surface is a trusted approval application mounted at `/approved`;
its required identity verifier authenticates users independently of the hosted
shared key. There is no environment toggle to restore legacy writes. Historical
HTTP/domain tests use an explicit test-only harness, while separate regression
tests exercise actual default/hosted factories. Nothing has been deployed, and
#96 must still supply real authentication/per-user provider resolution. When a
per-user approval application is supplied, legacy Calendar routes are removed,
and hosted startup does not bootstrap shared Google credentials. Per-user reads
must also be integrated rather than falling back to the developer account. The
factory itself does not implement authentication or store provider credentials. `KickoffActions` validates the sole supported `project_kickoff`
tool, POST route and complete existing `ProjectKickoffRequest` schema. It requires
injected per-user permission and context-managed workflow resolution; no shared
provider fallback exists. The API's checkpoint revalidates request identity,
connection permission, durable cancellation and execution budgets before dispatch
and before each of the three workflow mutations. Confirmed step references are
persisted before the next provider operation, so stopping after Storage does not
lose its result or start Issue Tracker/Calendar.

Execution claims atomically create a persisted budget: defaults are 32 dispatch
steps, 30 seconds, 20,000 tokens, 1,000,000 micro-USD and zero retries. These are
server configuration, not model-request fields. Checkpoints reserve dispatches;
trusted model integration may charge reported usage with `steps=0`. Counters and
halt reasons survive restart, including a backwards wall-clock adjustment after
exhaustion. Status includes budget counters/limits, confirmed progress and final
outcome. These counters are accounting inputs, not verified billing evidence.
The actual agent now persists reported usage in its owner-bound run store after
each model response and enforces its own model-phase limits. API execution-phase
budgets remain separate; cross-service aggregation is not represented as verified
billing.

Elapsed limits stop the next call; they do not interrupt an already-started
network request or undo writes. Provider/model timeout configuration must bound
in-flight calls as part of the real integration. No automatic application replay
is introduced; underlying SDK retry settings remain the provider owner's
responsibility.
Before dispatch, the #96 API boundary must derive identity from validated
credentials, validate the exact operation/arguments, recheck the provider
connection, then claim approval immediately before executing the stored action.
Do not expose these store methods directly as unauthenticated HTTP endpoints or
accept owner IDs/model output as authorization. The merged agent is now integrated
with owner-indexed SQLite conversations/runs, API-issued proposals, cancellation
propagation and persisted usage. Legacy unowned rows are not adopted by newly
authenticated users. The read_run_status tool exposes bounded owned metadata,
never credentials/original conversation content or an execution capability.

HTTPAgentClient now optionally supports explicit approval of API-issued artifacts
and renders authoritative execution results/references after restart. Its approval
URL must be supplied by a trusted per-user session factory; the default environment
factory does not enable approval for anonymous/shared-token sessions. A planning
result is not proof of execution, and a locally stopped agent with unconfirmed
remote cancellation is reported as uncertain. See [AGENT.md](AGENT.md) and
[INTERFACE.md](INTERFACE.md) for canonical interfaces.

The default/hosted legacy write bypass and actual scripted-model/API/workflow/UI
adapter restart tests are complete in controlled composition. Real authentication,
per-user sessions/provider connections, durable deployment storage and integrated
live evidence remain required before the product can be marked complete.

## 2. Users and key scenarios

The pilot user is a student software-team lead who controls the three provider
destinations.

- **S1 — Set up a kickoff:** collect complete inputs, show an exact proposal,
  require approval, then execute document → issue → calendar once.
- **S2 — Check a previous kickoff:** return durable per-step outcomes and known
  references without performing provider writes.

The existing manual interface demonstrates S1 in the controlled domain harness;
its legacy write client is denied by the production defaults until the approval
flow is integrated. Real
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
process restarts. It is not the final multi-user persistence or identity layer.
Configuration, operation details, and evidence limits are documented in
[AGENT.md](AGENT.md).

## 6. Identity and trust boundaries

The browser is untrusted input. A server-side session may support navigation but
is not proof of identity. The backend must derive the user from verified
credentials, scope every run/approval/provider connection to that user, and
reject cross-user identifiers before any provider call.

Provider OAuth material and service API keys are runtime secrets. They are never
included in prompts, tool results, browser payloads, telemetry, or repository
evidence. The model is also untrusted: its text and tool arguments are validated
like any other caller input.

## 7. Approval and execution model

Approval applies to an immutable action artifact: operation, target, exact
values, affected providers, and a digest. Editing or regenerating the proposal
invalidates prior approval. Rejection performs no write. A durable atomic claim
prevents two workers or a replayed approval from executing the same proposal.

The current interface can display proposals and persist rejection through agent
cancellation, but it deliberately withholds real approval until the authenticated
approval endpoint exists. The controlled demo's confirmation is a manual UI
baseline, not backend-enforced agent approval.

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
- Real user sign-in, provider-connection ownership, durable run/approval state,
  and authenticated execution are not integrated.
- The interface is a local single-test-account preview and has no completed
  uncoached usability record.
- Authenticated approval execution, authoritative multi-user persistence,
  two-user isolation, deployed end-to-end correlation, load, alert delivery,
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
