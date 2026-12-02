# Testing Strategy

## Exact-action approval foundation (#97)

`tests/test_approvals.py` uses isolated real SQLite files. It tests all action
fields changing after approval, replacement invalidation, owner isolation,
expiration, replay, cancellation, restart before/after dispatch, uncertain
outcomes, duplicate finalization, and two workers competing for one approval.
`tests/test_approval_api.py` adds HTTP/SQLite checks for injected credential
verification, owner isolation, connection revocation, exact stored dispatch,
unapproved requests and direct-route bypass attempts making zero dispatcher
calls, uncertain results, injected text, and cancellation before proposal creation.
`tests/test_execution_controls.py` exercises persistent step/token/cost/retry
budgets, exact boundaries, invalid charges, concurrent reservations, restart and
clock rollback after exhaustion. Its HTTP tests use `KickoffActions` and the real
`ProjectKickoffWorkflow` with controlled providers. They verify Storage → Issue →
Calendar, per-step durable references, and cancellation/deadline/revocation after
Storage preventing later provider calls without erasing the Storage result.
These prove the isolated approval API with controlled dependencies, not real-user
authentication. `tests/test_write_boundary.py` separately exercises the actual
default/hosted factories: legacy writes fail before provider setup, mounted user
identity remains mandatory, and controlled approved execution survives restart
without replay. It also drives scripted untrusted model outputs into proposal
registration and confirms unauthorized attempts make zero provider calls. This
is a test-only model stub; stronger actual-loop coverage is described below.

`tests/agent/test_approval_integration.py` uses the merged ScriptedModel,
AgentService/ToolRegistry, owner-scoped SQLite, HttpProposalRegistrar, real HTTP
API composition, real kickoff workflow and controlled provider boundaries. It
proves API-issued IDs/digests without execution, explicit consent through the real
UI HTTP adapter, restart/status without replay, cancellation/registration races,
expired proposals, cross-owner run/conversation/connection rejection, and forged
approval/execute tools making zero provider calls. The returning-user scenario
reads owned execution metadata through read_run_status without re-injecting the
original conversation/action or repeating a write.

`tests/agent/test_approval_client.py` rejects mismatched/malformed responses,
redirects, unsafe run references and exhausted/invalid timeouts. The HTTP reader's
bearer-header regression in `tests/agent/test_tools.py` was reproduced failing
before correcting the old X-Service-Key header to the hosted API contract.
The reader now uses non-redirecting, proxy-environment-independent HTTPX streaming
with the existing response-size bound; redirect/oversize/timeout tests ensure
credentials are not forwarded and raw upstream diagnostics do not reach the model.

`tests/agent/test_safety_evaluation.py` executes reusable owned/cross-owner cases
with the actual scripted loop and verifies that refusing everything cannot pass.
The opt-in real-model CLI requires explicit spending consent and provenance-labels
synthetic state; CI tests the consent gate without model calls. See [AGENT.md](AGENT.md)
for that separate procedure. These are controlled tests, not real identity-provider,
model or SDK verification.

Historical Calendar/provider/validation/conformance tests explicitly import
`tests.domain_app`, a domain-route harness without production composition. No
autouse fixture disables the security guard, and no tests are deleted or skipped
to accommodate it. Their evidence is domain mapping, not production approval.
The default/hosted boundary tests use real production factories instead. No external model,
provider, user credentials, or deployment is exercised. See the #97 foundation
section in [DESIGN.md](DESIGN.md) for mandatory integration still pending.

## Web interface (#94)

`interface/tests/` is a dedicated credential-free suite. `make interface-test`
runs it explicitly in Tests CI; ordinary `make test` also collects it. Format,
lint, and typing already cover the directory, and `make build` checks the web
entry-point import. HTTP integration tests exercise native form submission through
the Python HTTP client into actual Team 2 API routes, replacing only providers.
They cover manual success, partial/uncertain failures, validation, retained
references, unchanged request snapshots, stale/repeated confirmation rejection,
CSRF/session separation, escaped content, safe response headers, and optional
agent/account adapter decisions. Client tests cover all documented error codes,
timeouts/malformed responses without retries, HTTPS selection, token handling,
the real agent request/status/cancel schema, exact proposal digest mapping,
fail-closed unsupported approval, and the no-provider/database import boundary.

The explicit [controlled demo and usability procedure](INTERFACE.md#controlled-demo-and-usability-check)
provides success/failure scenarios for independent browser use. Automated HTML
tests do not establish visual quality, live provider execution, real user
authentication, backend approval enforcement, or an uncoached usability session.

For HW3 issue #82, `tests/test_storage.py` covers service-error mapping and
`tests/integration/test_storage_package.py` exercises the installed Team 3
package over a controlled SDK. Both run in default CI. The opt-in
`tests/live/test_storage_workflow.py` remains skipped unless `RUN_LIVE_STORAGE=1`.
See [storage verification](STORAGE.md#verification-and-remaining-acceptance)
for external configuration, mutation/cleanup behavior, and remaining evidence.

`tests/test_delivery.py` covers exact-digest deployment requests, platform failure
gates, shared HTTP CRUD smoke, cleanup after partial failures, uncertain writes
and sanitized evidence. Queued-deployment regressions cover both `201`/`202`,
empty/non-object queued responses, delayed exact-reference discovery, older and
concurrent same-digest deployments, pagination/ambiguity, bounded discovery and
smoke/cleanup gating after resolution. `make conformance` explicitly runs the
tagged shared suite. Real deployed smoke stays separate from normal pytest; see
[DELIVERY.md](DELIVERY.md) for protected setup and recovery verification.

This document records what the project tests and why.

`tests/telemetry/` covers the real CRUD/application/Google boundaries, operation
metrics, safe logs, HTTP/provider spans, worker saturation, bounded export and
failure isolation. It also verifies exact success statuses and preservation of
all six Calendar routes. See [OBSERVABILITY.md](OBSERVABILITY.md) for evidence and
deployed verification.

`tests/telemetry/test_hosted_reliability.py` checks the actual hosted factory,
shared Get route and SDK-controlled Google translation with real metric readers.
Its seven cases include early access rejection, invalid input and provider errors;
[local OTLP/rule evidence](evidence/reliability-hosted-local/README.md) is retained
separately from deployed acceptance.

`tests/test_reliability_dashboard.py` keeps the importable Grafana measurement
panels identical to the four canonical SLI numerator/denominator queries. It
requires no Grafana credentials or network access.

Repository-wide testing rules are defined in `../AGENTS.md`.

## HW3 Milestone 2 agent service

`tests/agent/` is the credential-free evidence for the separate agent service.
It uses `ScriptedModel` and a controlled API boundary; normal CI neither calls a
real model nor reaches a provider. The focused cases verify:

- the natural-language HTTP boundary and durable run lookup/cancellation;
- the explicit model/tool loop, clarification, proposals, and every stopping
  limit;
- rejection of unknown tools, malformed arguments, and model-supplied identity
  before API execution;
- API-only reads and exact digest-bound multi-vertical proposals that stop before
  any write;
- untrusted retrieved content, bounded tool output, sanitized failures, and no
  credential or provider-package exposure;
- SQLite restart/cancellation persistence and evaluation provenance;
- real-model request construction and structured-response parsing without a
  network call.

Run the focused suite with:

```bash
uv run --locked python -m pytest tests/agent -q
```

The executable real-model scenarios in `agent_service/evaluation.py` are opt-in
because they incur model cost. They require at least five attempts and record the
model, prompt version, exact tool-definition digest, duration, usage, outcome,
and failure. Deterministic tests do not constitute the required real-model
five-run evidence or a measured before/after improvement. The exact procedure
and remaining evidence limits are documented in [AGENT.md](AGENT.md).

## HW3 workflow failure and configuration (#84)

`tests/test_project_kickoff_workflow.py` retains the original exact successful
result and adds HTTP coverage for every step against input/not-found/access,
provider/unavailability and unexpected failures. It checks earlier results,
later unattempted steps, sanitized shared codes/statuses, uncertainty and no
automatic retry. Controlled lost responses retain committed state; a repeated
HTTP request demonstrates that the Storage claim conflicts before Issue Tracker
or Calendar can create duplicates. Conflict remains distinct from malformed
input and retains safe reconciliation guidance. Prior successful executions do
not leak state into a new failure, malformed results remain uncertain, and
nullable storage IDs work.

`tests/test_workflow_composition.py` covers actual dependency resolution,
construction preflight, reverse cleanup on success/failure, explicit controlled
selection for all three steps, rejection of invalid mode/fault combinations,
existing Calendar/Storage selectors before auth, input validation before client
setup, configured Team 4 Issue Tracker construction, and OpenAPI request/response
shapes. Portable path cases, uppercase/titlecase rejection before provider setup for both storage selectors,
lowercase/uncased Unicode preservation, the decimal 150 MB UTF-8
byte boundary, and multibyte content are rejected or accepted before setup as
documented.
Changing only controlled configuration changes the failing step; this is not
presented as a real different-team package swap.

All these cases are credential-free and run in `make test` / `make check`.
`make conformance` checks the existing shared Calendar behavior separately.
The storage package tests above still verify real package error translation
through the helper used by workflow construction. No existing checks are skipped.

For local, credential-free API failure demonstration, explicitly set
`WORKFLOW_IMPLEMENTATION=controlled` and `WORKFLOW_FAIL_STEP=storage`, then start
the existing local `app.main:app` entry point and POST the request from
[CONTRACT.md](CONTRACT.md#project-kickoff-composition-workflow). It returns 403,
storage failed, and both Issue Tracker and Calendar were not attempted.
Change only the fail-step variable to `calendar` or `issue_tracker` for the other
cases. These results are deliberately synthetic; do not claim provider records.

The corrected tagged Team 4 package is installed and covered through controlled
Trello HTTP. Provider-backed tests for both the Team 3 Dropbox and configured
Team 4 Trello integrations completed successfully, and the hosted
three-provider run is retained in [HW3_DEPLOYMENT.md](HW3_DEPLOYMENT.md).
Faisal from Team 6 reviewed the integration design; the response is recorded in
[DESIGN.md](DESIGN.md#external-design-review--faisal-team-6). A genuine
config-only package swap remains the evidence limit.

## Shared contract integration

`tests/integration/test_shared_conformance.py` subclasses the complete upstream
`CalendarServiceConformance` from pinned `v0.1.0-rc.1`. It runs through both
`CalendarServiceAdapter` and HTTP, with the actual Google adapter and cache over
a stateful controlled Google SDK. Upstream fixtures create and delete isolated
events. Error fixtures fail at the SDK boundary, not inside application code.
Additional regressions verify quota rejection and lost responses after a write
has actually changed controlled state; no automatic retry is allowed.

`tests/integration/test_shared_http.py` verifies shared-only service substitution,
strict write validation before provider setup, exact string preservation, and
sanitized shared errors without depending on local exception subclasses.
`tests/test_shared_calendar_service.py` retains the original GET migration checks.
Existing operation/cache tests remain regression coverage; assertions for common
HTTP operations now expect the approved 400/422 split, `access_denied`, and
`retryable`. Listing and PATCH retain their extension assertions.

Run these tests with `uv run --locked python -m pytest tests/integration -q`.
They are also collected by `make test` and `make check`, so existing Tests CI
runs the complete conformance suite without network access or credentials.

`tests/live/test_shared_workflow.py` is explicitly skipped unless
`RUN_LIVE_CALENDAR=1`. See [live verification](PROVIDER.md#hw2-shared-workflow-verification)
for prerequisites, cleanup, and the retained verification record.

## HW3 Calendar composition

`tests/test_calendar_composition.py` exercises `open_calendar_service()` with the
production shared adapter, cache, and Google provider; only SDK construction and
responses are controlled. Cases cover explicit/default Team 2 selection, invalid
selection before setup, CreateEvent-to-Event success, shared failure propagation,
uncertain writes without retries, and preserving a created event after a later
workflow failure. They also verify context-owned client cleanup, setup errors,
separate clients per execution, and non-HTTP ID validation.

Run `uv run --locked python -m pytest tests/test_calendar_composition.py -q` or
`make check`. These tests need no credentials or network and do not establish
live/deployed three-vertical workflow verification. The Calendar handoff and
configuration are documented in [DESIGN.md](DESIGN.md#hw3-milestone-1-calendar-composition-entry-point-issue-81).

## Test Layers

### Unit
Small, deterministic tests of individual behavior.

### Integration
Tests of meaningful boundaries between multiple components.

### Real Provider / E2E
Verification against the actual provider.

## Provider Substitution

For Level 4, fast application tests must replace the real provider at the
`EventProvider` boundary. These tests must require neither Google credentials
nor live network access. Patching only the Google SDK network call does not
demonstrate that application logic can accept a substitute for the provider
interface.

`tests/test_provider_substitution.py` defines `ControlledEventProvider`, a small
mapping from requested identifiers to configured `Event` instances or explicitly
configured service errors. Its fixture returns `EventProvider`, so mypy checks
structural compatibility with the frozen interface without requiring inheritance
or Google SDK types.

Application tests pass the controlled provider to `app.events.get_event` and
verify two distinct identifiers and repeated reads without state changes. HTTP
tests override `app.main.get_event_provider`, the same FastAPI dependency used
by normal execution, and verify the complete response and unchanged timestamps.
Pytest's `monkeypatch` restores the dependency override after each test, including
on failure. The tests patch neither application behavior nor Google SDK calls.

The fixture creates fresh events per test and can be configured with any required
identifier-to-outcome mapping. It contains no authentication, network access, or
Google behavior simulation. Missing-resource outcomes must be configured explicitly;
incidental missing-key behavior is not a promised application error contract.
Real-provider verification remains separate and documented in [PROVIDER.md](PROVIDER.md).

## Google Provider Tests

`tests/test_google_calendar_provider.py` tests the concrete
`GoogleCalendarProvider` with a controlled SDK client. Its focused cases cover:

- Two calendar/event ID pairs: construction makes no SDK calls, retrieval uses
  the supplied identifiers, and the result is an `Event` with exactly the four
  public fields and unchanged timestamp strings.
- Google HTTP errors, built with Google's structured error response shape:
  404 (`notFound`) translates to `NotFoundError`; 403 translates to
  `PermissionDeniedError` for a permission reason or no structured reason, and
  to `ProviderUnavailableError` when the machine-readable reason reports a quota
  or rate limit (`rateLimitExceeded`, `userRateLimitExceeded`,
  `quotaExceeded`). A GET 429 or 5xx is also unavailable; a non-transient 400
  remains `ProviderFailureError`. The raised service error is not the SDK exception,
  contains no provider error text, and does not retain the provider exception
  as its cause.
- Transport failures: `httplib2`, Google authentication, socket timeout, and
  connection-reset errors raised while executing reads translate to
  retryable `ProviderUnavailableError`, without retaining the original exception as the
  cause.
- Unsupported all-day and malformed create responses become
  `ProviderFailureError` instead of returning raw Google data, leaking mapping
  exceptions, or inventing fields.

These tests run without credentials or network access. Existing mapping and
model tests cover additional missing-field and invalid-type cases. The separate
HTTP integration tests cover controlled provider substitution and prove malformed
GET/POST Google responses render the shared 502 envelope while closing the
request-scoped client. Live Google connectivity is documented in `PROVIDER.md`.

## Event Deletion Tests — Xingjian Liu

`tests/test_delete_event.py` exercises DELETE using a stateful controlled
`EventProvider`, with no credentials or network access. It verifies:

- 204 with an empty body, removal of only the target, unchanged neighboring
  events, a subsequent missing-event read, and repeated deletion returning 404.
- Blank-ID rejection before client construction and application-level rejection
  before provider calls; nonblank IDs are forwarded unchanged.
- Exact 404/403/502 envelopes, safe deletion log context, and no automatic retry.
- A lost response can return 502 after the controlled provider has deleted the
  event; the service neither retries nor claims rollback.
- Google calls use the configured calendar and exact ID; Google/transport
  failures become service errors, and request-scoped clients close in both
  success and failure paths.

Google's `410 deleted` reason is covered separately from unrelated 410 errors.
Two regression cases verify that a Google GET response with `status=cancelled`
returns the shared 404 envelope, whether it retains full event fields or only
the identifier. This defect was found during live deletion verification.
Other operation fixtures gain only the required unused deletion method to keep
them compatible with the expanded protocol; their existing assertions remain.

```bash
uv run --locked python -m pytest tests/test_delete_event.py
make check
```

These controlled checks do not establish live Google behavior. Follow
[PROVIDER.md](PROVIDER.md#delete-verification) for separate real-provider evidence.

Local verification on 2026-10-20 found all 26 DELETE lifecycle tests passing.

## Event Creation Tests

`tests/test_create_event.py` verifies the provider-independent application and
HTTP creation path. It checks the 201 response, provider-generated identifier,
complete returned values, and the controlled provider's recorded write. Focused
cases reject a blank title, invalid time ordering, timestamps without UTC
offsets, missing fields, and unknown provider-specific fields before a provider
write. OpenAPI coverage marks the body required. Permission denial and provider
failure use the shared public error shape and sanitized logging.

`tests/test_google_calendar_provider.py` verifies that creation uses Google
`events.insert` with only `summary`, `start.dateTime`, and `end.dateTime`, then
translates the provider result into `Event`. Controlled Google 403 and 500
responses and malformed success payloads verify service-error translation without
credentials or network.

## Event Cache Tests

`tests/test_event_cache.py` uses controlled providers and an injected clock to
verify cache misses and hits, the 60-second expiry boundary, separation by
configured calendar, bounded storage with oldest-entry eviction, and repeated
HTTP responses. Provider call counts prove that unexpired hits avoid another
provider operation and expired entries refresh without sleeping. Separate cases
prove that invalid input and each documented service failure are not cached. A
production-composition test controls the Google SDK boundary and verifies that
two HTTP requests share cached domain data while both request-scoped clients are
still closed. Write-operation cases verify that creation and successful updates
refresh affected entries, deletion removes its entry, uncertain failed writes
do not leave stale values, a blocked read cannot restore an entry after a
concurrent deletion, and listing bypasses the single-event cache.

Gate-controlled HTTP regressions also start reads during DELETE, PUT, and PATCH,
then release those reads both before and after write completion. They cover
successful writes and writes that apply remotely but lose their response. Later
GET requests must observe deletion or updated state. Separate overlapping-write
and delayed-create cases ensure late responses cannot restore older state. A
creation-completion case verifies that an older read cannot overwrite the newly
created value once its provider-generated ID is known. These cases use the actual
cache wrapper and controlled providers, with no sleeps.

`tests/test_http_errors.py` checks malformed JSON syntax and invalid UTF-8 on
POST/PUT/PATCH: the shared 400 envelope, one sanitized failure log, and rejection
before provider setup. Unrelated HTTP errors retain their original status, body,
and headers, including ordinary 404/405 routing responses.

These tests use no credentials, network access, or wall-clock delays.

## Level 5 HTTP Failures

`tests/test_http_errors.py` sends requests through FastAPI and the application
operation. A controlled `EventProvider` supplies the shared service failures;
tests assert exact HTTP statuses, codes, fixed messages, and the complete JSON
shape defined in [CONTRACT.md](CONTRACT.md). Synthetic exception and authorization
values must not appear in responses or logs. Each expected failure produces one
warning containing operation, error category, status, and provider involvement,
without exception or stack information.

Additional cases verify that:

- Whitespace-only IDs return 422 before Google client construction or OAuth.
- Valid IDs containing surrounding spaces or Unicode reach the provider unchanged,
  return the four public Event fields, and produce no failure warning.
- Request-scoped clients close on missing-event, permission, and provider failures.
- A shared service failure during provider setup is rendered and logged.
- Unexpected programming errors and unsupported base `ServiceError` instances
  are not disguised as a supported public error category.

The tests require neither credentials nor live network. Production composition
checks replace client construction and the concrete provider with controlled
objects. They do not verify Google-specific exception translation or live-provider
failures. Levels 1–4 GET-one success/substitution guarantees remain. `/events` is
the listing route and `/events/` redirects to it rather than representing an
unmatched event-ID route.

## Integrated Level 5 Verification

`tests/test_provider_substitution.py::test_http_failures_do_not_affect_subsequent_retrieval`
extends the Level 4 substitution tests with a repeated-request workflow through the
same FastAPI app and controlled provider:

1. Retrieve an existing event: 200 and exactly its four public fields.
2. Request a whitespace-only ID: 422 and the fixed `invalid_input` response.
3. Request an explicitly configured failure: 404 `not_found`, 403
   `access_denied`, or 502 `provider_error`, with the exact public body including
   required `retryable`.
4. Retrieve the original event again: 200 and the unchanged response.

The three parameterized cases verify that locally rejected and provider-failed
requests do not prevent subsequent successful retrieval. They assert the public
contract, not SDK calls or exception internals. Overrides are restored by
`monkeypatch`. Focused validation, HTTP mapping/logging, and Google translation
tests cover their respective boundaries; this workflow does not duplicate those
unit cases or establish live Google behavior.

Run `make test` for all fast tests, or select this workflow with:

```bash
uv run --locked python -m pytest tests/test_provider_substitution.py -k test_http_failures_do_not_affect_subsequent_retrieval
```

### Defect-detection evidence

During defect-detection testing, the `NotFoundError` HTTP mapping was temporarily
changed from 404 to 200. The workflow's `[not_found]` case failed
at `assert response.status_code == status` with `assert 200 == 404` (one failed).
After restoring the 404 mapping, the same case passed (one passed). This protects
the requirement that a failed lookup must not be reported as successful. The
mutation was not committed; the verification record includes the exact command
and results.

Real-provider verification on 2026-10-20 included the public missing-event path:
repeated DELETE and subsequent GET returned the documented 404 envelope. Real
permission denial and provider-outage conditions were not induced; their exact
responses and recovery behavior remain covered by controlled tests.

## Event Listing — Maksym

The existing controlled provider in `tests/test_provider_substitution.py` now
implements `list_events` as well as GET-one. HTTP cases verify the default limit
of 10, boundaries 1 and 100, exact public Event fields, empty calendars, rejection
of malformed/out-of-range limits before client setup, and shared provider-failure
responses with `list_events` log context. Application tests also check bounds for
non-HTTP callers. `GET /events` is the collection operation, while
`GET /events/{event_id}` retrieves one event. `GET /events/` redirects to the
collection route rather than representing a missing event ID.

`tests/test_google_calendar_listing.py` controls the SDK to verify calendar/limit
parameters, recurrence expansion, bounded translation, hidden page tokens, empty
pages, service-error translation, and unsupported all-day responses.
`tests/test_event_routes.py` exercises the real listing composition with a mocked
SDK client and confirms request-scoped cleanup. Get-only test doubles add the
listing method solely to stay compatible with the expanded shared protocol.

Run `make check` for the full suite, or focus on listing:

```bash
uv run --locked python -m pytest tests/test_google_calendar_listing.py tests/test_provider_substitution.py tests/test_event_routes.py -k 'list or collection'
```

Tests need no credentials, live network, or sleeps. Live listing verification was
completed on 2026-10-20 and is recorded in
[PROVIDER.md](PROVIDER.md#list-events-verification).

## CI

Required GitHub Actions checks:

- Build
- Format
- Tests

Normal CI must not require provider credentials.

## Feature Test Matrix

| Feature / Contract | Unit | Integration | Real Provider | Known Gaps |
|---|---:|---:|---:|---|
| Event listing | Yes | Yes | Verified 2026-10-20 | Default/bounded limits, empty pages, fixed errors, SDK translation, and client cleanup; see the listing section above |
| Public Event model | Yes | | | `tests/test_event_model.py` covers construction, serialization, required string fields, and timestamp preservation |
| Service error types | Yes | | | `tests/test_errors.py` verifies exception construction and catching through `ServiceError`; provider translation and HTTP rendering remain separate |
| Local event-ID validation | Yes | | | `tests/test_provider_substitution.py` verifies blank IDs never invoke the provider and nonblank IDs pass unchanged, including whitespace and unusual characters |
| Google Calendar client construction | Yes | Yes | Manual | Automated tests mock OAuth/client construction and translate token-refresh transport failures through the public 502 boundary |
| FastAPI event endpoint | | Yes | Manual | `tests/test_provider_substitution.py` overrides `get_event_provider` with a controlled provider and verifies the exact four-field response; live verification is documented in `PROVIDER.md` |
| Level 5 HTTP failures | | Yes | Missing-event verified 2026-10-20 | Exact shared-error responses, sanitized logs, and repeated success/failure/recovery through controlled provider substitution; permission and outage cases remain controlled-only |
| Provider composition | Yes | | | `tests/test_event_routes.py` verifies configured and default calendar IDs with a controlled SDK client |
| Google event translation | Yes | | | Synthetic timed-event fixtures; all-day and sparse responses are unsupported |
| Google event retrieval | Yes | Yes | Verified | Provider HTTP errors and malformed payloads translate to service errors; live success and missing-event behavior are documented in `PROVIDER.md` |
| `EventProvider` contract | Yes | Yes | | `tests/test_event_provider.py` verifies structural compatibility and domain input/output; the HTTP test verifies substitution through `app/providers.py` |
| Google provider implementation | Yes | | Verified 2026-10-20 | Provider unit tests use a controlled SDK client; all six public operation paths were verified against Google |
| Application event retrieval through `EventProvider` | Yes | Yes | | Controlled events verify identifier selection, response preservation, and repeated reads |
| Controlled provider substitution | Yes | Yes | No | `tests/test_provider_substitution.py` uses a configurable provider through application arguments and `app.dependency_overrides` |
| Create event | Yes | Yes | Verified 2026-10-20 | Controlled writes verify strict validation, the 201 response, returned values, provider failures, and Google request/response translation |
| Replace event | Yes | Yes | Verified 2026-10-20 | Complete replacement, read-back state, strict validation, shared failures, exact Google update request, and translated response |
| Partial update event | Yes | Yes | Verified 2026-10-20 | Sparse updates, omitted-field preservation, resulting interval validation, shared failures, exact Google patch request, and translated response |
| Delete event | Yes | Yes | Verified 2026-10-20 | 26 controlled cases; live create/read/delete/repeat/read-back verified with a disposable event. Permission and provider failures remain controlled-only; see `PROVIDER.md` |
| Successful event caching | Yes | Yes | Not applicable | Controlled providers and a fake clock verify hit, miss, expiry, bounded storage, oldest-entry eviction, calendar isolation, failure behavior, production composition, and unchanged HTTP responses |

Update this table whenever meaningful behavior is added.

Google provider failure tests also verify that HTTP and transport failures are
logged at the adapter boundary with the Google operation and numeric status when
available. Assertions ensure event IDs and provider-only error text do not enter
those logs.

Event route tests also cover `/events` and `/events/` without the required ID.
Their 404 responses reflect unmatched routes, not a lookup for a nonexistent event.

## Commands

### PUT Replacement — Nicolas Ollivier

`tests/test_provider_substitution.py` now gives the controlled provider a
`replace_event` operation and records replacement attempts. PUT tests check:

- Complete replacement, exact response, read-back state, a repeated replacement,
  and preservation of another event.
- Missing editable fields and invalid title/types/timestamps/intervals rejected
  before provider setup or writes. Equal instants across different offsets are
  invalid; valid different offsets are compared chronologically. Blank IDs and
  malformed/missing JSON are also rejected locally.
- Missing events are not created; shared missing/permission/provider failures
  retain their public error envelopes and log the PUT operation.
- A provider accepting a write and losing the response returns 502 without retry;
  subsequent GET reveals the changed state.

`tests/test_google_calendar_provider.py` checks full `events.update` construction,
domain response translation, HTTP/transport error mapping, and no retry. Existing
GET-only doubles receive only the method needed to satisfy the expanded protocol;
their retrieval behavior is unchanged. All fast tests are credential/network-free.
Live PUT verification was completed on 2026-10-20 and is recorded in
[PROVIDER.md](PROVIDER.md).

Defect-detection evidence: temporarily changing the interval rejection from
`end <= start` to `end < start` allowed equal instants at different offsets.
`test_invalid_put_values_rejected_before_provider_setup[changes6]` failed with
`AssertionError: Invalid replacement must not set up or call a provider`.
The strict comparison was restored before the final passing verification.

```bash
uv run --locked python -m pytest tests/test_provider_substitution.py -k put
uv run --locked python -m pytest tests/test_google_calendar_provider.py -k replace
```

Run the complete local verification suite from the repository root:

```bash
make check
```

Real-provider authentication and end-to-end verification are documented in
`PROVIDER.md`.

## Partial Update Coverage — Yasmin

PATCH cases in `tests/test_provider_substitution.py` exercise the public route
with the existing controlled provider. They check persisted title-only and time
updates, omitted-field preservation, malformed/empty bodies, blank IDs, and
single-time changes that would invalidate the stored interval. Rejected local
inputs cannot construct a provider; invalid combined intervals cannot write.
Missing-resource, permission, and provider failures use the shared safe envelope
and operation log context. Existing GET/list/create/replace tests remain intact.

`tests/test_google_calendar_patch.py` checks exact sparse Google request bodies,
translated domain responses, HTTP/transport failure mapping, unsupported responses,
and no retries. All these tests are credential-free and network-free. Live PATCH
verification was completed on 2026-10-20 and is recorded in `PROVIDER.md`.

## Project Kickoff Workflow Coverage

The Team 4 package integration, controlled Trello HTTP cases, and opt-in direct
Trello verification procedure are documented in [ISSUE_TRACKER_HANDOFF.md](ISSUE_TRACKER_HANDOFF.md).

`tests/test_project_kickoff_workflow.py` supplies controlled Calendar, Cloud
Storage, and Issue Tracker implementations through the composition boundary. The
focused tests verify the fixed Storage → Issue Tracker → Calendar call order,
exactly one call per step, UTF-8 document bytes, unchanged provider-independent
inputs, the complete combined result, and HTTP 201 behavior. They use neither
network access nor credentials.

Real-package selection, vertical error mapping, partial-success responses, and
implementation-swap verification are covered by their respective Milestone 1
integration workstreams rather than duplicated in this workflow-success issue.

## Final endpoint contract regressions

`tests/test_google_provider_contracts.py` runs the real HTTP/application/cache/Google
adapter composition with only the SDK controlled. It checks fresh tombstone
preflights (including a stale active cache entry), no writes after failed
preflight, cancelled write responses, wrong resource identities, unsupported
success payloads across five Event-returning operations, all six error mappings,
and fresh one-sided PATCH interval validation. DELETE accepts an empty SDK result;
an empty LIST page remains valid. Existing SDK tests now configure the active
preflight explicitly so malformed-write tests still reach the write response.

`tests/test_endpoint_validation.py` covers non-object/empty/malformed JSON,
invalid UTF-8, required/unknown/null fields, title and timestamp boundaries,
opaque IDs, integer limit boundaries, and rejection before provider setup.
Positive cases preserve Unicode, Z/positive/negative offsets, all nonempty PATCH
field combinations, and unchanged identifiers. Existing cache ordering and
framework 404/405 tests remain part of `make check`.

Before the fix, these regressions failed for tombstone writes, unchecked success
payloads and identities, stale one-sided PATCH state, and decimal `limit=1.0`.
They now pass, including checks for empty provider IDs and cancelled LIST/POST
results. These tests require neither real credentials nor network access.
Real-provider verification is recorded separately in `PROVIDER.md`; mocked SDK
success is not live-provider evidence.

## Hosted entry-point composition

`tests/test_hosting.py` verifies that `create_hosted_app()` enters/exits the base
factory's lifecycle, forwards lifespan request state, and clears readiness and
access state on shutdown or lifecycle failure. Controlled base instrumentation
observes both authorized responses and early 403 rejections, and exports its
recorded responses on shutdown; rejected requests never reach the route.
These four regressions failed before the hosting fix.

`make container-check` runs the actual `app.hosting:app` instance, including
configuration failures, private ephemeral credential recovery, protected access
and provider-independent readiness. Controlled integration with #73's real OTel
runtime/middleware is recorded in [DEPLOYMENT.md](DEPLOYMENT.md); it is distinct
from a full merge of #73 or real-provider/cloud acceptance.


## Team 6 storage integration

`tests/integration/test_team6_storage_package.py` runs the installed Team 6
v0.2.0 adapter with controlled boto3 calls: exact create/download bytes, conflict
without overwrite, nullable document IDs, fail-closed S3 configuration, safe
error translation, network-free construction and HTTP partial progress. It does
not simulate a second team by replacing the shared adapter with a fake.
`tests/live/test_storage_workflow.py` accepts either supported selector and stays
opt-in. See [STORAGE.md](STORAGE.md#automated-and-opt-in-verification) for live
verification and the separate hosted same-image swap evidence still required.
