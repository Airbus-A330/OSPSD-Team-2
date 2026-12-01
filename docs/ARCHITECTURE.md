# Architecture

This document describes the intended structure and dependency boundaries of the service.

Keep this document synchronized with meaningful architectural changes.

The architecture should remain as small as possible while preserving clear responsibilities.

---

## Design Goals

The codebase should optimize for:

1. correctness;
2. readability;
3. clear public contracts;
4. testability;
5. simple dependency direction;
6. easy contribution by another developer.

Avoid architecture whose complexity exceeds the problem it solves.

---

## System Boundary

At a high level:

```text
Caller
  ↓
FastAPI HTTP API
  ↓
Application / domain behavior
  ↓
Provider boundary
  ↓
Provider-specific implementation
  ↓
External provider
```

Responses travel back through the same layers:

```text
External provider
  ↓
Provider-specific translation
  ↓
Domain representation
  ↓
FastAPI response
  ↓
Caller
```

Provider SDK objects should not become public API objects.

---

## Approval execution boundary (#97, integration pending)

`app.approval_api` composes an isolated approval-only API. It requires verified
identity and an API-owned dispatcher; it does not expose legacy write routes.
`app.approvals` owns transactional SQLite approval claims, cancellation, progress
and budgets. `app.kickoff_execution.KickoffActions` validates the exact kickoff
request, resolves an injected per-user workflow, and passes the API's checks and
progress sink into the existing `ProjectKickoffWorkflow`. Provider boundaries and
SDK translation remain unchanged. Default and hosted production factories deny
all legacy mutation routes before dependency/provider setup. A trusted approval
application can be mounted at `/approved`; absent that composition, writes remain
closed. The hosted shared key is not user identity: mounted approval requests
are authenticated by their required identity verifier. Historical HTTP/domain
coverage uses `tests/domain_app.py`, not a production authentication bypass or
an environment flag. The actual agent and UI HTTP adapter now participate in
controlled approval/status/restart tests. Real identity/provider resolution,
per-user UI client construction and live verification remain launch gates. See [DESIGN.md](DESIGN.md) for execution
semantics and [HW3_MS2_TRACKER.md](HW3_MS2_TRACKER.md) for acceptance status.

## Responsibilities

### HTTP Layer

Responsible for:

- HTTP request parsing;
- path/query/body validation;
- invoking application behavior;
- HTTP response serialization;
- HTTP status codes.

Should remain thin.

Should not contain substantial provider-specific logic.

---

### Application / Domain Layer

Responsible for:

- service-level behavior;
- domain decisions;
- coordinating operations;
- working with provider-independent domain data where applicable.

Application logic should not depend unnecessarily on HTTP concepts.

---

### Models

Responsible for:

- explicit data shapes;
- public request and response models;
- important domain invariants.

Use Pydantic at API/configuration boundaries.

Use simpler Python types or dataclasses internally when they communicate the model more clearly.

The tagged `calendar-contract` package is the authoritative implementation of
the shared `Event` returned by common operations. `app.models` re-exports that
type plus aliases of shared `CreateEvent` and `ReplaceEvent` for compatibility.
Only `EventPatch` remains a local request model. All four common routes consume
`CalendarService` through `CalendarServiceAdapter` and use shared error codes
and the `CalendarError` base; Google SDK values never cross that boundary.

---

### Provider Integration

Responsible for:

- provider authentication;
- provider SDK/API calls;
- provider-specific identifiers where necessary;
- translating provider-specific representations into service-domain representations;
- translating provider failures at the appropriate boundary.

Provider SDK-specific types should remain localized here.

---

### Configuration

Responsible for:

- environment-based configuration;
- provider configuration;
- credential locations or references.

Secrets must never be hardcoded or committed.

---

## Dependency Direction

Prefer dependencies that point inward toward service/domain concepts.

Conceptually:

```text
HTTP
 ↓
Application
 ↓
Domain contract
 ↑
Provider implementation
```

External provider details should not spread throughout the application.

Avoid circular dependencies.

---

## Code Organization

Do not create directories merely to satisfy this diagram.

Create modules when actual behavior justifies them.

A possible structure is:

```text
app/
├── main.py
├── models/
├── routes/
├── services/
└── providers/
```

The exact structure may evolve.

Prefer a few coherent files over many trivial modules.

---

## Request Flow

For every public operation, a contributor should be able to trace:

```text
HTTP input
    ↓
validation/parsing
    ↓
application decision
    ↓
provider interaction, if required
    ↓
provider → domain translation
    ↓
public response construction
```

Document unusual deviations.

---

## External Boundaries

External dependencies should have clear boundaries because they are:

- slower than local code;
- capable of failing independently;
- difficult to reproduce deterministically;
- often provider-specific.

Tests should normally control these boundaries using fakes, fixtures, or mocks.

Real-provider verification is separate.

---

## Provider Boundary

The service uses this provider-independent contract for calendar operations:

```python
class EventProvider(Protocol):
    def get_event(self, event_id: str) -> Event: ...
    def list_events(self, limit: int) -> list[Event]: ...
    def create_event(self, event: CreateEventRequest) -> Event: ...
    def replace_event(self, event_id: str, replacement: EventReplacement) -> Event: ...
    def patch_event(self, event_id: str, changes: EventPatch) -> Event: ...
    def delete_event(self, event_id: str) -> None: ...
```

`get_event` retrieves one event by its service-visible identifier. The
`event_id` input is an opaque string supplied by the caller, and the return
value is the existing service-domain `Event` model. The operation is read-only:
it does not create, update, or delete provider state. Callers may depend on
these properties, but not on Google identifiers, request shapes, response
objects, or SDK types.

`create_event` accepts only the provider-independent title and timed-event
boundaries. It returns the created domain `Event`, including the identifier
generated by the provider. Google request bodies and responses do not cross
this interface.

Normal execution follows this dependency direction:

```text
FastAPI route
    ↓
application event operation
    ↓
EventProvider
    ↓
GoogleCalendarProvider
    ↓
Google Calendar SDK/API
```

Tests replace the provider at the same boundary:

```text
test
    ↓
application event operation
    ↓
EventProvider
    ↓
ControlledEventProvider
```

Application code depends only on `EventProvider` and domain models, while HTTP
code remains provider-independent. Google SDK calls, request construction,
response parsing and translation, and Google-specific configuration remain
inside the concrete Google provider. Neither raw provider dictionaries nor
Google SDK objects cross the interface. Startup or other composition code
selects and supplies the concrete provider; application logic must not import or
construct it.

The final API extends the original retrieval interface with the five additional
team-owned operations: list, create, replace, partial update, and delete. Listing
accepts a validated limit from 1 to 100, returns a possibly short or empty list
in provider order, and changes no calendar state. Writes accept only
provider-independent request values and return domain `Event` objects when the
operation has a response body. All six operations use the same composition
boundary and service errors. The interface contains only operations required by
the public API and does not imply multiple real providers or runtime provider
switching.

---

## Architectural Changes

### Final operation 6: deletion

The deletion operation adds `delete_event(event_id: str) -> None` to
`EventProvider`.
The HTTP validation dependency checks the opaque ID before client construction.
The application repeats that validation for non-HTTP callers and invokes the
injected provider once. The Google adapter calls `events.delete` on the configured
calendar and translates failures; no SDK response crosses the boundary.

HTTP returns an empty 204 only after deletion succeeds. Existing exception
handlers render failures and log `operation=delete_event`, category, status, and
provider involvement without IDs, credentials, or raw errors. Request-scoped
client cleanup is reused on success and failure. There is no retry or rollback
promise: a lost response can leave the event deleted despite a 502.

Live deletion verification showed that Google GET can still return the deleted
event's old fields with `status=cancelled`. The retrieval adapter treats this
tombstone as `NotFoundError` before translating its fields, so deleted events
cannot reappear as successful public reads. Active-event retrieval is unchanged.

### Final operation 4: complete replacement

The replacement operation extends `EventProvider` with the method required by PUT:
`replace_event(event_id: str, replacement: EventReplacement) -> Event`.
`EventReplacement` contains validated `title`, `start`, and `end` strings; it is
an alias of shared `ReplaceEvent`, with no separate validation implementation. The provider
replaces external state and returns the resulting domain Event. Shared service
errors describe missing resources, permission denial, and provider failures;
failed writes may have taken effect.

The PUT validation dependency checks the ID and complete body before resolving
`get_event_provider`. Malformed JSON uses the shared HTTP error renderer. The
application operation validates the ID again for non-HTTP callers and uses only
the protocol. Google request construction and translation stay in
`GoogleCalendarProvider.replace_event`. Composition, request-scoped client
ownership/cleanup, and existing GET behavior are unchanged. Successful replacement
refreshes the affected cache entry; uncertain failures leave no stale entry. PUT
failure logs use `operation=replace_event` with the existing sanitized fields.

Before introducing a new:

- abstraction;
- service layer;
- factory;
- interface;
- dependency;
- queue;
- cache;
- database;
- worker;
- package;

answer:

1. What concrete problem does it solve?
2. Why is the current simpler structure insufficient?
3. What additional complexity does it introduce?
4. How will it be tested?
5. Can the same goal be achieved more simply?

Do not add architectural machinery based only on anticipated future needs.

---

## Current Code Map

The provider-independent contract, application operation, Google provider, and
FastAPI composition are implemented as described above.

| Module | Current Responsibility |
|---|---|
| `app/main.py` | FastAPI application creation and error-handler registration |
| `app/api/routes.py` | Thin FastAPI route functions for the six HTTP operations |
| `app/api/validation.py` | Early HTTP input validation before provider construction |
| `app/composition.py` | Selection, caching wrapper, and request lifetime of the configured Google provider |
| `app/event_cache.py` | Process-local TTL cache and provider wrapper for successful domain `Event` reads |
| `app/http_errors.py` | Fixed HTTP responses for shared service exceptions and sanitized failure logging |
| `app/events.py` | Provider-independent application operations and validation |
| `app/errors.py` | Provider-independent service exceptions defined by the Level 5 contract in `CONTRACT.md` |
| `app/providers.py` | Provider-independent `EventProvider` protocol |
| `app/models.py` | Public `Event` response and provider-independent request models |
| `app/google_calendar.py` | Google authentication, client construction, event operations, translation, and concrete `GoogleCalendarProvider` |
| `agent_service/main.py` | Separate FastAPI process and environment composition for natural-language requests |
| `agent_service/service.py` | Framework-independent bounded model/tool loop and stopping policy |
| `agent_service/model.py` | Stable real/scripted model interface and OpenAI Responses adapter |
| `agent_service/tools.py` | Explicit product tool registry, API-service client, validation, and proposal construction |
| `agent_service/store.py` | Replaceable run-store protocol and SQLite persistence for runs, proposals, and cancellation |
| `agent_service/evaluation.py` | Executable scenario definitions and sanitized repeated-run records |

Do not describe files here before they exist.

## Level 5 HTTP Failure Boundary

FastAPI registers handlers for the four service exceptions from `app.errors`.
`app/http_errors.py` maps them to the exact public responses in
[CONTRACT.md](CONTRACT.md); it neither inspects Google exceptions nor returns
exception text. Other exceptions remain distinguishable from expected failures.

Routes run applicable application validation before resolving the provider
dependency. Retrieval rejects blank IDs without changing other identifiers.
Creation rejects invalid request bodies, blank titles, timestamps without UTC
offsets, and end times that are not after their start before a provider write.

Failure logs contain operation, service error code, HTTP status, and explicit
`provider_involved` error context. Local validation marks that context false;
provider-originated failures default to true. Route names and error attributes
replace the former hidden `request.state` communication. Logs exclude exception
text, request headers, event IDs, provider payloads, and expected-failure
tracebacks.

The Google adapter logs its safe operation name and numeric HTTP status, when
available, before translating an SDK or transport failure. It does not log raw
Google errors, response bodies, event identifiers, credentials, or tokens.

The Google client remains request-scoped and is closed in the composition
dependency's `finally`, including when an operation raises a handled service error.

## Event Retrieval Cache

Composition wraps each request-scoped Google provider with a
`CachedEventProvider`. The wrappers share one process-local `EventCache`, while
Google clients remain request-scoped because their HTTP transports are not
thread-safe. Cache entries contain only domain `Event` values and are keyed by
the tuple `(configured calendar ID, event ID)`, so equal event IDs from different
calendars cannot collide.

Successful reads remain cached for 60 seconds using a monotonic clock. Expired
entries are ignored and refreshed through the provider. Exceptions are never
stored, so invalid input and the shared `not_found`, `access_denied`,
`provider_error`, and `provider_unavailable` outcomes retain the behavior in
`CONTRACT.md`. The
cache holds at most 256 events per process and evicts the oldest stored entry
when full. It is local to each service process; no distributed consistency is
promised.

Successful create, replace, and patch operations update the affected cached
event. Delete invalidates the affected entry. Potentially stale entries are
removed before and after replace, patch, and delete calls, including failures
whose remote outcome is uncertain. Advancing the mutation epoch at both boundaries
rejects late reads that started before or during a write; completion also removes
reads already cached during that write. A successful write populates the cache
only if its epoch shows no overlapping mutation. Otherwise, a later GET refreshes
from the provider rather than trusting response completion order. Once creation
returns its provider-generated ID, it uses the same completion invalidation to
reject older reads before caching its response. The existing global epoch
can conservatively skip caching when another key is mutated; it does not serialize
provider calls or add per-key state. Listing bypasses the single-event cache.

## Bounded Event Listing

The list route validates its limit before provider resolution, using the same
integer parser as FastAPI, rejecting decimal notation before coercion, and the
shared application bounds. Non-HTTP listing also checks the bounds. The existing
error handler uses request-local operation context for listing logs and its fixed
`Invalid event limit` message; GET-one messages and the shared error structure
remain unchanged.

`GoogleCalendarProvider.list_events` performs one `events.list` call, expands
recurrences, and translates at most `limit` items into domain Events. Google
failure classification is reused; unsupported event shapes become
`ProviderFailureError`. No public pagination or listing cache is introduced.

For G provider records fetched and N = min(G, limit) returned, the SDK holds the
raw page and translation builds N domain objects. Local work and memory are
O(G + N) for fixed-size records (actual payload bytes also matter), with exactly
one provider request and no traversal of later pages. Google normally returns
G <= limit and may return fewer. Its internal query cost is unknown.

## Event Creation Flow

`POST /events` parses shared `CreateEvent` (aliased as `CreateEventRequest`)
before provider resolution. The route calls `CalendarService.create`; its
adapter passes the same model to application logic, which calls only
`EventProvider.create_event`. `GoogleCalendarProvider` constructs the Google
`events.insert` body, executes the provider write, translates the returned
Google event into `Event`, and maps Google failures to the shared service
errors. The request-scoped client is closed on success and failure.

### Final operation 5: partial update

Yasmin's PATCH operation adds
`patch_event(event_id: str, changes: EventPatch) -> Event` to `EventProvider`.
`EventPatch` records the supplied subset of editable string fields. The HTTP
validation dependency rejects invalid bodies/IDs before provider setup; application
validation also protects direct calls. One changed time boundary requires a domain
`get_event` read before interval validation. The adapter maps only supplied fields
to Google's patch body and returns the translated Event. Existing service errors,
request-scoped client cleanup, cache coherence, and failure logging are reused.

### Final provider-state validation

Google PUT/PATCH perform a fresh, uncached `events.get` inside the adapter before
mutation. Missing/cancelled resources stop there with `NotFoundError`; the
application continues to depend only on `EventProvider`. For one-sided PATCH the
adapter rechecks the combined interval using that fresh state. It then sends only
supplied fields. This is a read/check/write sequence, not an atomic conditional
update. See `PROVIDER.md` for call counts and the remaining external-change race.

The Google boundary validates successful response shapes, titled/timed values,
and requested-resource identity before returning an Event. Unsupported provider
data uses the existing 502 mapping; cancelled GET/PUT/PATCH results use 404.
HTTP list validation rejects decimal limit strings before provider construction.
Public Event fields, service error categories, and cache architecture are unchanged.

## Fixed Three-Vertical Workflow

`app.workflows.ProjectKickoffWorkflow` is the provider-independent orchestration
boundary for `POST /workflows/project-kickoff`:

```text
FastAPI route
    ↓
ProjectKickoffWorkflow
    ├── DocumentCreator.create(path, bytes)
    ├── IssueCreator.create_issue(title)
    └── CalendarCreator.create(CreateEvent)
```

The three small structural protocols expose only the capabilities this workflow
uses. Their signatures match the shared Calendar create operation, Cloud Storage
`DocumentStorage.create`, and Issue Tracker `IssueProvider.create_issue`
boundaries. The orchestrator imports no Google, Dropbox/S3, Trello/Linear, or
other provider SDK types. Concrete package construction and implementation
selection belong in `app.workflow_composition`, outside workflow behavior.

The fixed sequence is Storage, Issue Tracker, then Calendar. Storage's stable,
create-only path acts as the first claim and blocks downstream duplicate writes
on a repeated request. Each write is called once. The successful result contains
the public Calendar Event, stored-document ID/path, and issue ID/title with an
explicit `succeeded` outcome for every step.
Controlled tests replace the composition dependency, so they require no provider
credentials or network. Real package adapters, configuration selection,
cross-vertical error translation, and partial-failure reporting are implemented
at the composition boundary without changing this sequence.

## Separate Agent Service

Milestone 2 adds a second process with `agent_service.main:app` as its entry
point. The interface sends natural-language goals to this process; it does not
add model behavior to the stateless API service:

```text
Interface
    -> POST /agent/requests
Agent service
    |- ModelClient (OpenAIResponsesModel or ScriptedModel)
    |- ToolRegistry
    |- RunStore (SQLite development implementation)
    `- HttpApiServiceClient
             -> HTTP only
Team 2 API service
    ->
Calendar / Cloud Storage / Issue Tracker implementations
```

The agent package imports no provider implementation or provider SDK. Its only
application execution client is the Team 2 API client. `read_calendar_event`
uses the existing read route. The composed write tool validates the existing
`ProjectKickoffRequest` but creates only an exact digest-bound proposal; no
agent endpoint can apply that proposal. Level 4's authenticated approval and
authorization layer must validate the acting user, proposal ID/digest, target,
and exact changes at the API execution boundary.

`ModelClient` keeps OpenAI-specific transport behind the model boundary and
allows deterministic `ScriptedModel` tests. Every model decision and tool call
is parsed through strict Pydantic models. The registry rejects unknown names,
extra fields, invalid domain values, and model-supplied user IDs before an API
call. Tool output is labeled `untrusted_tool_data` and remains separate from
application instructions.

The loop stops on completion, clarification, approval, policy block, model
failure, cancellation, or explicit step/time/token/available-cost limits. It
records sanitized model/tool/policy/stop events and reported usage, never chain
of thought, credentials, authorization headers, or provider payload dumps.
Owner-bound SQLiteRunStore persists conversations/runs, reported usage and
cancellation; migration never assigns unowned legacy records to new users.
Agent HTTP requires verified identity and rejects a service bound to another
owner. HttpProposalRegistrar reaches the approval API only over HTTP and cannot
approve or execute. Status reads join API execution evidence; the read_run_status
tool projects only owned metadata, not original conversation/action content.
The UI adapter optionally supports explicit API-issued approval and authoritative
execution display, but the default environment factory does not enable it before
real per-user authentication is integrated. Durable shared deployment storage and
real credential/provider composition remain required.

The complete HTTP/tool/configuration contract and evaluation procedure are in
[AGENT.md](AGENT.md).

## Operation Cost Summary

Let `S` be the total size of one event's identifier, title, and timestamp strings,
`N` the number of events returned to a caller, and `G` the number of provider
records inspected in the single list page. The bounds below describe local
service work and memory; Google Calendar's internal storage, query, and mutation
costs are external and unknown.

| Public operation | Local time and data structures | Local auxiliary space | Google Calendar calls on a successful path |
|---|---|---|---|
| `GET /events/{event_id}` | Average `O(1)` dictionary cache lookup plus `O(S)` translation/serialization on a miss | `O(S)` for one returned/cached `Event`; the shared cache is capped at 256 entries | `0` on a cache hit; `1` `events.get` on a miss or after expiry |
| `GET /events` | `O(G + N)` to inspect one provider page and build a list of at most `N` domain Events | `O(G + N)` plus provider payload bytes | `1` `events.list`; later pages are not traversed |
| `POST /events` | `O(S)` validation, request construction, translation, and serialization | `O(S)` | `1` `events.insert` |
| `PUT /events/{event_id}` | `O(S)` validation and fixed-size event translation | `O(S)` | `2`: a fresh `events.get` preflight, then `events.update` |
| `PATCH /events/{event_id}` | `O(S)` validation, sparse dictionary construction, and translation | `O(S)` | Normally `2`: fresh `events.get` plus `events.patch`. A one-sided time change also performs an application read, for `2` calls on a cache hit or `3` on a miss |
| `DELETE /events/{event_id}` | `O(S)` identifier validation and cache-key handling | `O(S)` for the request/cache key | `1` `events.delete` |

The request-scoped Google client is constructed and closed for every HTTP
request. Cache dictionary operations are average `O(1)`; insertion may scan up
to 256 bounded entries to discard expired values. Network latency and provider
processing dominate local work and are not expressed by these asymptotic bounds.
