# Public Contract

This document is the canonical source of truth for the service's public behavior.

Code, tests, examples, and other documentation must remain consistent with this contract.

Do not change a public contract as a side effect of implementation. Contract changes must be intentional, documented, tested, and reviewed.

---

## Contract Principles

The public API describes the domain of this service, not the representation used by an external provider.

Callers should not need to understand:

- provider SDK types;
- provider-specific request objects;
- provider-specific response objects;
- authentication implementation details;
- unnecessary provider metadata.

Provider-specific data must be translated into the service's public models before it reaches callers.

---

## HTTP API

### Identity migration status

Protected Calendar and workflow routes require a valid bearer session. The API
accepts `POST /auth/google` with a Google ID-token `credential` and returns a
one-hour application bearer session; `POST /auth/logout` revokes the presented
session. Both services require `IDENTITY_DATABASE` pointing to the same durable
SQLite database; the API also requires `GOOGLE_SIGNIN_CLIENT_ID` for sign-in.
Missing or invalid sessions are rejected with 401, and missing identity
configuration returns 503. Workflow requests identify the connection set in
the `X-Connection-Set` header; a set owned by another user returns 404.

Direct Calendar operations use the authenticated owner's Calendar connection;
an optional `X-Connection-Set` must also belong to that owner. The legacy
workflow route fails closed because agent-proposed kickoff writes use the
separate exact-approval path.
When the
approval store, run ownership check, and per-user resolver are configured,
`/approved/proposals` exposes the owner-scoped approval and execution path.
Authenticated connection status and local disconnect are available as
documented in [provider integration](PROVIDER.md#milestone-2-connection-registration).
Browser integration and live provider verification remain incomplete. The service is not
ready for a multi-user release. See [the design](DESIGN.md#identity-and-provider-connection-migration-96).

`GET /runs/{run_id}/calendar` verifies a confirmed Calendar reference from the
authenticated owner's stored kickoff outcome using that owner's connection.
Another user's run returns 404. A missing reference returns 409; a disconnected
or attention-state Calendar connection returns 503 with reconnect guidance.

`GET /usage/summary?days=N` (extra credit) returns aggregate product usage for
the `N` UTC dates ending now (default 14, allowed 1–90; other values return
400 `invalid_input`). Any authenticated user may read it; missing or invalid
sessions return 401, and an API without the approval store and agent run store
returns 503. The response contains only counts:

```json
{
  "window": {"start": "2026-12-02T00:00:00Z", "end": "2026-12-03T12:00:00Z"},
  "sessions_over_time": [{"date": "2026-12-02", "sessions": 0}],
  "requests": 0,
  "approved_changes": 0,
  "approved_change_rate": null,
  "active_users_last_5_minutes": 0
}
```

`approved_change_rate` is `null` when there are no requests. Metric definitions
are in the [usage statistics record](evidence/extra-credit/usage-statistics.md).

### Retrieve Event

**Purpose**

Retrieve one timed event from the calendar configured for this service. Provider
events without a title are returned with an empty `title` string.

**Method**

```text
GET
```

**Route**

```text
/events/{event_id}
```

**Path parameters**

| Name | Type | Required | Meaning |
|---|---|---:|---|
| `event_id` | `string` | yes | Opaque, service-visible identifier of the event to retrieve |

**Query parameters**

None.

**Request body**

None.

**Successful response**

```json
{
  "id": "event-123",
  "title": "Team Meeting",
  "start": "2026-10-01T10:00:00-04:00",
  "end": "2026-10-01T11:00:00-04:00"
}
```

**Success status**

```text
200 OK
```

**Observable behavior**

- A successful request returns the event identified by `event_id` as an `Event`.
- The response `id` matches the requested `event_id`.
- The response contains exactly the public Event fields documented below.
- Provider-specific metadata is not exposed.
- Callers must not rely on the example field values shown above.

**State changes**

This operation reads event state and does not create, modify, or delete an event.

**Caching**

Successful event reads are cached in memory for 60 seconds using the configured
calendar ID and requested event ID as the cache key. A repeated request may
therefore return data that is up to approximately 60 seconds older than the
provider's current value. After expiry, the next request retrieves and caches a
fresh provider result. Invalid input and failed retrievals are not cached. The
cache stores at most 256 events per process; when full, storing a new event
evicts the event that has been cached longest.

The cache is local to one running service process and is cleared when that
process stops. Successful create, replacement, and partial-update operations
normally cache their returned Event; overlapping mutations may instead leave a
cache miss so a subsequent GET refreshes provider state. Delete invalidates the
identified entry. Replacement, partial update, and deletion invalidate before
and after the provider write, even on failure, so overlapping reads cannot leave
known-stale data cached after completion. An already-overlapping read can still
return its earlier snapshot; this is not transaction isolation. Listing does not
populate or read the single-event cache.

**Errors**

The four common operations follow the tagged shared Calendar contract. Local
service exception names subclass the shared `CalendarError`, carry a shared
`ErrorCode` and required `retryable` value, and retain only internal diagnostic
text. HTTP responses use fixed safe messages, never arbitrary exception text or
Google error messages.

| Service exception | When it occurs | Code | HTTP status | Public message | Retry |
|---|---|---|---:|---|---|
| `InvalidInputError` | Event ID is empty or whitespace-only | `invalid_input` | 422 | `Invalid event ID` | `false` |
| `NotFoundError` | Requested event does not exist | `not_found` | 404 | `Event not found` | `false` |
| `PermissionDeniedError` | Access to the event is denied | `access_denied` | 403 | `Access denied` | `false` |
| `ProviderFailureError` | Provider returned invalid or unexpected data | `provider_error` | 502 | `Calendar provider request failed` | `false` |
| `ProviderUnavailableError` | A temporary provider/transport failure prevents the read | `provider_unavailable` | 503 | `Calendar provider is unavailable` | `true` |

Public error responses have exactly this shape:

```json
{
  "error": {
    "code": "invalid_input",
    "message": "Invalid event ID",
    "retryable": false
  }
}
```

Local validation rejects empty and whitespace-only strings before invoking
`EventProvider.get_event`. Every other string is passed unchanged, including
leading/trailing whitespace and unusual characters. There is no local Google
event-ID syntax validation or trimming. Existence and provider-specific validity
remain the provider's responsibility.

`GET /events` is the listing operation below. `GET /events/` redirects to
`/events`; neither is a missing-ID `invalid_input` error.

Implementation status: the tagged shared package supplies the response `Event`,
base error type, and error codes used by this operation. HTTP validation runs
before provider setup; the application operation also validates non-HTTP calls.
Controlled-provider and controlled-SDK tests verify the exact responses. The real
missing-event path was verified on 2026-10-20; permission and provider-outage
behavior remains deterministic controlled-test coverage because those conditions
are unsafe or impractical to induce during routine verification.

### Create Event

**Purpose**

Create one titled, timed event in the calendar configured for this service.

**Method and route**

```text
POST /events
```

**Request body**

```json
{
  "title": "Team Meeting",
  "start": "2026-10-22T10:00:00-04:00",
  "end": "2026-10-22T11:00:00-04:00"
}
```

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `title` | `string` | yes | Human-readable event title containing non-whitespace content |
| `start` | `string` | yes | Inclusive RFC3339-compatible start date-time with a UTC offset |
| `end` | `string` | yes | Exclusive RFC3339-compatible end date-time with a UTC offset, later than `start` |

Validation preserves the supplied strings but compares the represented instants.
Invalid, missing, or unknown fields are rejected before any provider write.

**Successful response**

HTTP `201 Created` returns the created public `Event`. Its `id` is generated by
the provider; `title`, `start`, and `end` represent the created values.

```json
{
  "id": "provider-generated-id",
  "title": "Team Meeting",
  "start": "2026-10-22T10:00:00-04:00",
  "end": "2026-10-22T11:00:00-04:00"
}
```

**State changes**

A successful request creates an event in the configured provider calendar. A
failed provider request is not evidence that no provider state changed; this
service does not retry or supply idempotency guarantees.

**Errors**

| Condition | Code | HTTP status | Public message | Retry |
|---|---|---:|---|---|
| Malformed/non-JSON or empty body | `invalid_input` | 400 | `Invalid event data` | `false` |
| Valid JSON with missing, invalid, or unknown fields | `invalid_input` | 422 | `Invalid event data` | `false` |
| Provider denies event creation | `access_denied` | 403 | `Access denied` | `false` |
| Unexpected response or uncertain write | `provider_error` | 502 | `Calendar provider request failed` | `false` |
| Confirmed quota rejection or unavailable setup/preflight | `provider_unavailable` | 503 | `Calendar provider is unavailable` | `true` |

Errors use the shared response shape documented above. Raw provider failures
and provider-specific response fields are not exposed.

---

### List Events

**Owner:** Maksym Yemelianenko (Operation 2).

`GET /events` reads a small collection from the configured calendar. It accepts
one optional integer query parameter, `limit`: default **10**, minimum **1**,
maximum **100**. There is no request body. Invalid limits are rejected before
provider setup or retrieval with HTTP 400:

```json
{"error": {"code": "invalid_input", "message": "Invalid event limit"}}
```

Success is HTTP **200** with a JSON array of zero to `limit` public `Event`
objects, each containing exactly `id`, `title`, `start`, and `end`. Timestamp
strings retain their provider offsets. IDs can be used with GET-one. The
operation is read-only and safe to repeat; separate requests are not a snapshot.

This first version returns one provider page in provider order. It does not
promise chronological order, a full calendar traversal, or a full page. No Google
page tokens or collection metadata are exposed. Timed events, including
untitled events, are supported; an unsupported event in the page produces the shared
502 `provider_error` response instead of silently dropping it or inventing fields.

This optional extension retains its legacy two-field error envelope: 403
`permission_denied`, 404 `not_found`, and 502 `provider_error` (503
`provider_unavailable` for failed client setup). Retry advice remains the same; this service does not retry
requests automatically. Locally rejected limits cause no provider work.

With provider setup complete, run:

```bash
curl -i 'http://127.0.0.1:8000/events?limit=2'
```

Expected: 200 and an array such as `[{"id":"event-123","title":"Team Meeting",
"start":"2026-10-01T10:00:00-04:00","end":"2026-10-01T11:00:00-04:00"}]`,
or `[]` if the page has no events. No calendar state changes or cleanup are needed.
See [PROVIDER.md](PROVIDER.md#list-events-verification) for live verification.

---

### Replace Event — Nicolas Ollivier (Operation 4)

`PUT /events/{event_id}` replaces the complete editable representation of an
existing event on the configured calendar. It returns **200 OK** and the resulting
public `Event` (`id`, `title`, `start`, `end`). It does not create missing events.

The JSON body requires all three string fields: `title`, `start`, and `end`.
Unknown fields, nulls, omitted fields, and non-string values are invalid.
`title` must contain a non-whitespace character. Times must be valid RFC3339
date-time strings using `T`/`t`, seconds, optional fractional seconds, and `Z`/`z` or an
explicit `+HH:MM`/`-HH:MM` offset. Date-only and timezone-free values are invalid.
`end` must be strictly after `start`, comparing instants across offsets. Accepted
request strings are passed unchanged; the response preserves the provider's
result strings. The existing Event response model and GET semantics are unchanged.

The shared event-ID rule applies: reject blank IDs, pass every nonblank ID
unchanged. All locally checkable validation completes before provider setup or
writes. Schema/value errors and blank IDs return **422 `invalid_input`**;
malformed/non-JSON or empty bodies return **400 `invalid_input`**. Messages are
`Invalid event ID` for a blank ID and `Invalid event replacement` for body errors.
Errors include `retryable` and use **404 `not_found`**, **403 `access_denied`**,
**502 `provider_error`**, or **503 `provider_unavailable`**. Unexpected responses
and uncertain writes have `retryable=false`; confirmed quota refusals and failed
setup/read preflights have `retryable=true`.

Success changes all three editable values. This is full replacement, not PATCH;
provider fields outside the public representation are not guaranteed to survive
the provider's full update. Only use disposable events when verifying this operation.
There are no retries. A provider failure, including a lost response, does **not**
guarantee unchanged provider state. Retrieve the event to investigate its current
values before deciding whether to retry; authorization/input failures require
correcting access/input first.

With the service running and a disposable event ID:

```bash
EVENT_ID='your-test-event-id'
curl -i -X PUT "http://127.0.0.1:8000/events/$EVENT_ID" \
  -H 'Content-Type: application/json' \
  -d '{"title":"Replacement meeting","start":"2026-10-22T10:00:00-04:00","end":"2026-10-22T11:00:00-04:00"}'
curl "http://127.0.0.1:8000/events/$EVENT_ID"
```

### Partially Update Event — Yasmin Hassoobh (Operation 5)

`PATCH /events/{event_id}` changes only explicitly supplied editable fields of an
existing event. Success returns **200 OK** and the resulting four-field `Event`.
Omitted fields remain unchanged; this is distinct from PUT replacement.

The JSON object accepts any nonempty subset of `title`, `start`, and `end`.
Unknown fields, explicit nulls, non-string values, and an empty object are invalid.
A supplied title must contain non-whitespace content. Supplied times follow the
existing Team 2 RFC3339-compatible, offset-aware timestamp rules; the
resulting `end` must be strictly after `start`, comparing instants. Strings are
preserved, including whitespace in meaningful titles and nonblank event IDs.
Google ID syntax is not validated locally.

Body/ID validation happens before provider setup. When exactly one time field is
supplied, the application reads the current event and validates the combined
interval before writing. A title-only patch or a patch supplying both times needs
no application-level preliminary read. Independently, the Google adapter performs
an uncached existence/cancelled-state preflight for every PUT/PATCH and rechecks
one-sided intervals before writing. Only caller-supplied fields are sent as
changes, including when the existing event was read for validation.

This read/check/write sequence is not atomic. Concurrent edits can change the
other boundary after validation; no conditional-update guarantee is offered.
Locally rejected changes perform no provider write. A provider failure or lost
response can leave the write outcome uncertain; the service never retries
writes automatically. Inspect the current event before deciding to retry.

This optional extension retains its legacy two-field envelope: **400 `invalid_input`** (`Invalid event ID` for a
blank ID, otherwise `Invalid input`), **404 `not_found`**, **403
`permission_denied`**, and **502 `provider_error`**, with the existing safe public
messages. Fix invalid input/access or a missing identifier before retrying;
provider failures may be retryable but do not establish unchanged state.

With write access and a disposable event ID:

```bash
EVENT_ID='your-test-event-id'
curl -i -X PATCH "http://127.0.0.1:8000/events/$EVENT_ID" \
  -H 'Content-Type: application/json' -d '{"title":"Updated meeting"}'
curl "http://127.0.0.1:8000/events/$EVENT_ID"
```

Expected: the new title and unchanged `id`, `start`, and `end`. See
[provider verification](PROVIDER.md#partial-update-verification) for setup and cleanup.

### Delete Event — Xingjian Liu (Operation 6)

`DELETE /events/{event_id}` deletes the identified event from the configured
calendar. Success returns **204 No Content** with an empty body, not an Event,
JSON `null`, or a Google response. No request body is required.

The shared event-ID rule applies: reject empty or whitespace-only identifiers
before provider setup, and pass every other identifier unchanged. There is no
local Google ID syntax check or trimming. A missing path segment does not match
this route.

Errors use the shared `{"error":{"code":"...","message":"...","retryable":false}}` envelope:

| Condition | HTTP | Code | Message |
|---|---:|---|---|
| Blank ID | 422 | `invalid_input` | `Invalid event ID` |
| Missing/already deleted event | 404 | `not_found` | `Event not found` |
| Access denied | 403 | `access_denied` | `Access denied` |
| Unexpected response or uncertain deletion | 502 | `provider_error` | `Calendar provider request failed` |
| Confirmed quota rejection or unavailable setup | 503 | `provider_unavailable` | `Calendar provider is unavailable` |

`retryable` is true only for the documented temporary/unavailable case; it is
false for invalid input, absence, access denial, and uncertain deletion.

Only the identified event is deleted; other events are not changed. Repeating a
confirmed deletion reports the missing-event error rather than a second success.
There are no automatic retries or preliminary reads. A lost provider response
can yield 502 even after deletion took effect, so 502 does not imply rollback.
Check the event's state before retrying; correct invalid input or access first.
Google may retain a cancelled tombstone after deletion. Retrieving that cancelled
record returns the shared 404 missing-event envelope, even if Google retains
its old title and timestamps. This service does not promise immediate physical
erasure of provider records.

With the service running and the ID of a **disposable event**:

```bash
EVENT_ID='your-disposable-event-id'
curl -i -X DELETE "http://127.0.0.1:8000/events/$EVENT_ID"
curl -i -X DELETE "http://127.0.0.1:8000/events/$EVENT_ID"
curl -i "http://127.0.0.1:8000/events/$EVENT_ID"
```

Expected: first request 204 with no body; repeated DELETE and subsequent GET
return 404 with the fixed missing-event envelope.
See [provider verification](PROVIDER.md#delete-verification)
for the create/delete/cleanup procedure and live-verification status.

## Project Kickoff Composition Workflow

`POST /workflows/project-kickoff` executes one fixed workflow in this order:

1. create a related Cloud Storage document as the stable-path claim;
2. create a related Issue Tracker issue;
3. create a Calendar event.

The request body is:

```json
{
  "event": {
    "title": "Project kickoff",
    "start": "2026-11-16T10:00:00-05:00",
    "end": "2026-11-16T11:00:00-05:00"
  },
  "document_path": "/projects/alpha/kickoff.txt",
  "document_content": "Agenda and decisions",
  "issue_title": "Track kickoff follow-up"
}
```

`event` uses the existing shared Calendar create model. `document_path` must be a
nonempty absolute path below `/`, with no empty, `.` or `..` segments and no
trailing slash. Cased letters must already be lowercase (`path == path.lower()`);
uppercase or titlecase paths return 422 `invalid_input` with the message
`Document path must use lowercase letters` before provider construction. Paths
are never silently normalized. Lowercase and uncased Unicode remain allowed.
This is a kickoff input rule, not a change to the shared Storage contract:
`/Kickoff.md` is invalid input, while a repeated `/kickoff.md` is a storage
conflict (409). Existing mixed-case provider records are not renamed; reconcile
them before submitting a lowercase path. `document_content` must be a nonempty string whose UTF-8 encoding is no
larger than 150,000,000 bytes, the selected Team 3 implementation's documented
single-upload ceiling. `issue_title` must contain non-whitespace content and be
at most 256 characters, matching the shared Issue Tracker contract. Unknown
fields are rejected. All these checks run before provider construction.

After all three steps succeed, the operation returns HTTP 201 with one combined
provider-independent result:

```json
{
  "calendar": {
    "outcome": "succeeded",
    "event": {
      "id": "event-123",
      "title": "Project kickoff",
      "start": "2026-11-16T10:00:00-05:00",
      "end": "2026-11-16T11:00:00-05:00"
    }
  },
  "storage": {
    "outcome": "succeeded",
    "document": {
      "id": "file-456",
      "path": "/projects/alpha/kickoff.txt"
    }
  },
  "issue_tracker": {
    "outcome": "succeeded",
    "issue": {
      "id": "issue-789",
      "title": "Track kickoff follow-up"
    }
  }
}
```

### Failure and progress response (#84)

The success request/HTTP 201 response above are unchanged. For a workflow setup
or operation failure, the endpoint preserves the shared `error` fields and adds
`failed_step`, `failure_stage` and `steps`. For example, when the first Storage
write has an uncertain outcome, HTTP 502 returns:

```json
{
  "error": {
    "code": "provider_error",
    "message": "Workflow storage operation failed",
    "retryable": false
  },
  "failed_step": "storage",
  "failure_stage": "operation",
  "steps": {
    "calendar": {"outcome": "not_attempted"},
    "storage": {"outcome": "uncertain"},
    "issue_tracker": {"outcome": "not_attempted"}
  }
}
```

`failed_step` is `calendar`, `storage`, `issue_tracker`, or `configuration` for
invalid workflow selection. `failure_stage` is `setup` or `operation`. Setup
completes before any workflow write; a setup failure leaves all three writes
`not_attempted`, even when the failed constructor is the last one acquired.
Constructors acquire Issue Tracker, Calendar, then Storage; **writes** run
Storage, Issue Tracker, then Calendar. Acquired resources close on every exit.

A confirmed successful step retains its existing public result/identifier.
Known input/not-found/access rejections are `failed`; provider errors,
unavailability and unexpected call/result-validation errors are conservatively
`uncertain` because the workflow cannot prove the write did not commit. The
later steps stay `not_attempted`. Exception text/details are never returned.

Codes/statuses remain `invalid_input`/422, `not_found`/404, `access_denied`/403,
`provider_error`/502 and `provider_unavailable`/503. A create-only Storage path
that already exists is the workflow-only `conflict`/409 outcome, with
`failed_step=storage`, later writes `not_attempted`, and `retryable=false`.
Malformed request JSON is 400; request/schema errors are 422 with only `error`
(no step was entered).
Input validation precedes provider construction. All workflow error envelopes
include boolean `retryable`; Calendar operations' existing contracts are unchanged.

**No automatic retry, rollback, resume or request deduplication is provided.**
Operation failures always return `retryable=false`, even if the underlying
single-operation error was retryable: replaying the workflow may duplicate an
earlier successful write. A setup-only error may retain retryability because no
workflow writes ran. The caller must correct configuration/access/input or
reconcile provider state, using retained identifiers and the stable document
path, before starting a new execution. Repeating the same HTTP request is a
**new run**, not a continuation, but the stable create-only Storage path now
rejects a repeat before Issue Tracker or Calendar writes. A conflict is not
proof that the original content matches or that the whole workflow succeeded.
Call `get_metadata(path)` and `download(path)`, compare the existing bytes with
the intended request, and determine what earlier work completed before taking
manual action. Never automatically replay the entire workflow.

Runtime configuration, the completed Team 3 and Team 4 package integrations,
and the unavailable second-team storage-package option are documented in
[DESIGN.md](DESIGN.md#hw3-milestone-1-workflow-configuration-and-partial-failure-84).
Only explicit controlled mode uses synthetic providers; it is never a fallback,
real-provider verification, or evidence of a different-team implementation swap.

## Agent Service HTTP Contract

The agent is a separate service from the deterministic API above. An interface
submits a bounded natural-language request with:

```http
POST /agent/requests
Content-Type: application/json
```

```json
{
  "goal": "Prepare the project kickoff and ask me before creating anything",
  "conversation_id": "optional-interface-session",
  "conversation": []
}
```

`goal` must contain non-whitespace text and is limited to 4,000 characters.
Conversation context contains at most 20 user/assistant messages of at most
4,000 characters each. Unknown fields are rejected. The request contains no
acting-user field; Level 4 identity must come from verified credentials.
After a clarification, send the answer as `goal` with the returned
`conversation_id`. When the supplied conversation is empty, the service
restores the owner's original goal and recent turns after a clarification or a
completed text reply. A proposal or execution is never replayed from this history.
A nonempty caller-supplied transcript remains explicit context. A short answer
such as a year fills the corresponding detail in the pending request. The
workspace labels a completed text response “Assistant reply”; provider outcomes
are shown after an approved execution.

HTTP 200 returns a durable run identifier, status, user-visible message,
model/prompt versions, exact proposal when applicable, sanitized trace, and
reported model usage. Status is one of `completed`, `needs_clarification`,
`approval_required`, `blocked`, `limit_exhausted`, `cancelled`, or `failed`.

For `approval_required`, the response includes the authoritative API-issued
proposal ID and digest, the connection-set ID, tool name, HTTP method, API
target, exact validated changes, and expected effects. The agent must receive
`X-Connection-Set` when registering a proposed kickoff.

This response is not approval and causes no write. Changing any exact change,
method, target, or connection set requires a new approval. The authenticated
owner approves and executes through the `/approved/proposals` API.

For a pending assistant kickoff, `POST /approved/proposals/{proposal_id}/revisions`
accepts the reviewed `digest` and any changed fields from `title`, `start`,
`end`, `document_path`, `document_content`, and `issue_title`. It
returns the new pending snapshot with HTTP 201. The owner, run, connected
destinations, and all omitted fields are preserved. The previous revision
can no longer execute. An expired or stale revision returns 409 and invalid
kickoff details return 422. To recover the latest review after a refresh, request
`GET /approved/proposals/{proposal_id}?current=true` with an owned proposal ID.

`GET /agent/runs/{run_id}` reads persisted state without rerunning the model or
tools. `POST /agent/runs/{run_id}/cancel` prevents the next step of a known run;
it cannot undo a completed external action. Unknown run IDs return 404.

Tool schemas, runtime configuration, trust boundaries, and evaluation status
are canonical in [AGENT.md](AGENT.md).

## Domain Models

Public domain models belong here.

For each model, document:

- field name;
- type;
- whether it is required;
- meaning;
- important invariants.

### Event

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `id` | `string` | yes | Service-visible event identifier |
| `title` | `string` | yes | Human-readable event title |
| `start` | `string` | yes | Inclusive start date and time for a timed event |
| `end` | `string` | yes | Exclusive end date and time for a timed event |

All four fields are required strings. A provider event without a title uses
`title=""`. `start` and `end` preserve their source date-time strings without
timezone conversion or normalization and must represent an increasing,
offset-aware range. All-day events are not supported.

### Shared write requests

`app.models.CreateEventRequest` and `EventReplacement` are compatibility import
aliases for shared `CreateEvent` and `ReplaceEvent`, not separate model classes.
Both use the tagged package's strict title and timestamp validation, reject unknown
fields, and preserve supplied strings. No local title-length limit is imposed.
Team 2 does not deliberately truncate fractional seconds.

`CreateEventRequest` contains exactly the caller-supplied editable values
`title`, `start`, and `end`. It has no `id` because the provider generates the
identifier when creation succeeds. Its validation rules are defined by
`POST /events` above.

---

## Contract Change Rules

A public contract change requires:

1. an intentional decision by the team;
2. updated contract documentation;
3. updated implementation;
4. updated unit or contract tests;
5. updated integration tests where applicable;
6. an explicit note in the pull request.

Do not modify the public API merely to match an external provider's representation.

---

## Assumptions

- The service operates on one configured calendar. Calendar selection is not a
  caller-provided parameter. Revisit this if callers need access
  to more than one calendar.
- Event identifiers are opaque strings and must not be parsed by callers. Revisit
  this only if the service introduces its own identifier scheme.
- Only timed events are supported. Provider events may be untitled and are
  returned with `title=""`; write requests still require a nonblank title.
  Revisit the Event model before adding all-day events.
- Date-time strings are not normalized. Revisit their exact format
  before callers need date-time comparison or conversion guarantees.
- The Level 5 error contract above is frozen; provider translation and HTTP
  integration must implement it without exposing provider-specific details.

### Kickoff document storage selection

`PUT /connections/storage/implementation` requires the caller's Team 2 session
and JSON with one field, `implementation` (`dropbox` or `team6`). Success returns
204, including when the caller selects Team 6 before linking a bucket. An unlinked
Team 6 selection blocks hosted kickoff proposals and execution until the owner
links a bucket or selects Dropbox. An invalid
choice returns 400. Existing accounts default to Dropbox. Switching preserves
both providers' grants and rotates the owner's connection-set ID, so proposals
approved for a previous destination cannot execute against the new one.

For an owned Trello connection, `GET /connections` includes `needs_destination`.
A valid grant without a selected list reports `status: needs_attention`,
`needs_destination: true` and `needs_reconnect: false`. The existing
`account_id` field carries the saved Trello list ID once selected.

`GET /connections?storage_options=true` adds a `storage_options` object with
`selected` and `team6_bucket` (a display name or null). The existing
`providers.storage` status and OAuth routes describe the Dropbox connection.
Calendar and issue-tracker choices are independent of document storage.


The account card starts personal bucket OAuth with authenticated
`POST /connections/team6/bucket/authorize` and JSON containing `bucket`.
It returns an `authorization_url`. A single-use PKCE state binds the bucket,
signed-in owner and connection revision to the registered Google callback.
The callback checks the consenting user's bucket permissions before saving any
grant. Insufficient permission returns 403 and preserves the previous connection.
A successful link invalidates approvals for the previous destination.

The legacy authenticated `PUT /connections/team6/bucket` still links
the signed-in owner's assigned API-configured bucket. It accepts no credential
or destination from the client. Success returns 204, an unassigned owner gets
403, and incomplete server settings return 503. Repeating a successful link
preserves the grant and pending approvals. `DELETE /connections/team6/bucket`
returns 204 and removes only the caller's local grant, invalidating the
connection-set ID when a grant existed. Neither operation changes the preference.

### Storage revision on a kickoff approval

Treat connection-set IDs as opaque strings. Team 6 selections return a
namespaced revision that fails the exact-ID check on a Dropbox-only server.
A current Team 6 revision is accepted by the bucket provisioning command.
A change of owner, target or selected provider invalidates the prior binding.

For newly registered hosted kickoffs the approval API returns and persists an
additional read-only `storage_destination` label with the proposal. The agent
includes this label in its authoritative proposal. It describes the stored
action's exact connection revision and has no role in authorization. Clients
may encounter older proposals without it. See [Storage](STORAGE.md#approval-destinations-and-rollback)
for adapter uncertainty and release rollback.

## Hosted manual kickoff approval

The authenticated browser registers a deterministic draft with
`POST /approved/manual-proposals`. The body contains the current
`connection_id` and a `kickoff` object shaped like the project kickoff
request. The API returns `201` with its stored pending proposal and digest.
It generates the run identifier and binds the proposal to the authenticated
owner and connection revision. Draft registration performs no provider writes.

Approval and execution use the existing
`/approved/proposals/{proposal_id}/approve` and
`/approved/proposals/{proposal_id}/execute` operations. They still require the
exact digest, a current connection revision and a single execution claim.
`POST /approved/manual-proposals/{proposal_id}/reject` cancels the owner's
manual proposal and returns `204`. This path requires no model call. The direct
hosted kickoff endpoint retains its existing write guard.

## Protected Delivery authentication

When enabled, `POST /auth/ci/session` exchanges a GitHub Actions OIDC bearer for a JSON object with `access_token`, `token_type` and `expires_at` (Unix seconds). The response is marked `Cache-Control: no-store`. The API returns 404 when disabled, 401 for an invalid assertion, 403 for a repeated exchange and 503 for unavailable configuration. The server binds the session to one test account and one secondary Calendar. It permits only event creation, individual reads, replacement and deletion. `DELETE /auth/ci/session` revokes the presented CI session and returns 204. See the [Delivery runbook](DELIVERY.md#unattended-calendar-smoke-on-production) for trust policy, setup, verification and rollback.

### Destination discovery and display

Authenticated `GET /connections/destinations/boards` lists the owner's open
Trello boards. `GET /connections/destinations/lists?board=<board-id>` lists open
lists in a board accessible with that owner's grant. Each entry has only
`id` and `name`. Discovery works before a Trello list has been selected.
Save a chosen list with the existing `PATCH /connections/issue_tracker/target`.

For the selected Trello board/list or calendar name, use
`GET /connections/destinations/{trello|calendar}?revision=<connection-set-id>`.
A changed or unavailable revision returns 409. A missing or unusable grant
returns 409 and a provider lookup failure returns 502. These lookups perform
no kickoff writes and request no calendar event content.
