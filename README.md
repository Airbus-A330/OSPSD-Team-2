# OSPSD Team 2 — Calendar Service

Backend Calendar service developed for NYU's **Open Source and Professional Software Development** course, Fall 2026.

The service exposes a small, provider-independent HTTP API using **Python 3.12** and **FastAPI**, with **Google Calendar** as the concrete provider.

The repository is designed so that another developer can clone it, install dependencies, run the automated checks, start the service, and understand the provider setup without help from the team.

---

## HW3 Milestone 3 — Kickoff Handoff

[Release notes](docs/HW3_MS3_RELEASE_NOTES.md) ·
[Traction report](docs/HW3_MS3_TRACTION_REPORT.md) ·
[Retrospective](docs/HW3_MS3_RETROSPECTIVE.md) ·
[Final readiness and verification](docs/READINESS.md) ·
[Live Demo Day plan](docs/HW3_MS3_DEMO_DAY.md) ·
[Demonstration video](docs/evidence/demo-day/kickoff-handoff-controlled-backup.mp4) ·
[Extra-credit evidence](docs/evidence/extra-credit/README.md)

| Product extension | Evidence |
| --- | --- |
| A second interface | [Terminal client](docs/evidence/extra-credit/second-interface.md) uses the same authenticated API and approval boundary. The local-process walkthrough and automated tests are retained. |
| Your agent manages your own work | [Nicolas’s December 2 use](docs/evidence/extra-credit/agent-manages-own-work.md) records the team’s document, Trello task, Calendar event, and manual intervention. |
| Usage statistics page | [Hosted Usage](https://ospsd-team-2-5ogi.onrender.com/usage) shows sessions, approved-change share, and recent active users. [Definitions and launch capture](docs/evidence/extra-credit/usage-statistics.md) |
| Unit economics | [Cost analysis](docs/HW3_MS3_UNIT_ECONOMICS.md) separates observed charges, modeled cost per active lead, and the proposed price. |

## HW3 Milestone 2 planning

See the [Kickoff Handoff product brief](docs/HW3_MS2_PRODUCT_BRIEF.md),
[implementation tracker](docs/HW3_MS2_TRACKER.md),
[reader-first design](docs/DESIGN.md), and canonical
[archived MS2 readiness ledger](docs/READINESS_HISTORY.md).

The [standalone Google Calendar package](packages/team2-calendar/README.md) supports Python 3.12–3.14 and can use another app’s Google Calendar grant.

## Team Members and Operation Ownership

| Team Member | Public Operation |
|---|---|
| Dorien Zhang | `GET /events/{event_id}` — retrieve an event |
| Maksym Yemelianenko | `GET /events` — list events |
| Alexander Freedman | `POST /events` — create an event |
| Nicolas Ollivier | `PUT /events/{event_id}` — replace an event |
| Yasmin Hassoobh | `PATCH /events/{event_id}` — partially update an event |
| Xingjian Liu | `DELETE /events/{event_id}` — delete an event |

Each operation is implemented through the shared provider-independent `EventProvider` boundary and integrated into the same Calendar service.

Telemetry configuration, the golden-signals dashboard, and deployed verification
are documented in [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).
The hosted workspace supports connected Dropbox or Team 6 Google Cloud Storage. The operator-configured composition path supports Team 3 Dropbox and Team 6 S3.
[Storage integration](docs/STORAGE.md) documents tagged dependencies, external
credentials, workflow handoff, error/retry behavior, and completed live-provider
verification.
The fixed [`POST /workflows/project-kickoff`](docs/CONTRACT.md#project-kickoff-composition-workflow)
retains step-aware failure/progress information without retrying writes.
[Workflow configuration](docs/DESIGN.md#hw3-milestone-1-workflow-configuration-and-partial-failure-84)
distinguishes real construction from explicit synthetic failure verification;
the [Issue Tracker handoff](docs/ISSUE_TRACKER_HANDOFF.md) documents the tagged
Team 4 package, configuration, automated integration coverage, and direct Trello
provider verification. Team 6 `v0.2.0` is now installed as a second storage
implementation; the hosted configuration-only swap is still pending. See
[the swap procedure](docs/STORAGE.md#configuration-only-hosted-swap).
The [operator quick reference](docs/OPERATIONS.md) identifies the running
resources, health, release, telemetry, recovery path, costs, and blast radius.

---

## Delivery foundation

[Delivery and rollback](docs/DELIVERY.md) documents the container and Render
foundation. Delivery publishes from `hw3-ms3-submission`, builds one immutable image,
and deploys the agent and API services from that same digest. The successful
MS2 release run, both Render deployment IDs, service health, Calendar CRUD
smoke, and cleanup are retained in the
[2026-12-02 evidence record](docs/evidence/release/2026-12-02/README.md).
[HW3 deployment and verification](docs/HW3_DEPLOYMENT.md) records the prior
three-provider integration, while [READINESS.md](docs/READINESS.md) distinguishes
completed release evidence from remaining manual gates.

Historical HW2 verification is retained in
[docs/FINAL_VERIFICATION.md](docs/FINAL_VERIFICATION.md). Current MS3
release gates and evidence links are collected in
[docs/READINESS.md](docs/READINESS.md).

# Quick Start

## Web interface (HW3 Milestone 2)

The Python-rendered web client lives in `interface/`. See the
[getting-started guide](docs/INTERFACE.md) for sign-in, provider connections,
the manual and agent-assisted kickoff scenarios, exact approval, status refresh,
and actionable recovery guidance. The hosted product is
<https://ospsd-team-2-5ogi.onrender.com/>.

For local interface development, start the API and agent using the documented
configuration, run `make interface-run`, and open <http://127.0.0.1:8002>.
Authenticated sessions identify the owner; provider connections and approvals
are owner-scoped, and agent-proposed writes require exact approval before the
API dispatches them. The identity and approval architecture is documented in
[the design](docs/DESIGN.md#identity-and-provider-connection-migration-96).

## Requirements

- **Python 3.12**
- **uv 0.12.17 or newer**
- Git

Google credentials are **not required** to install the project, run the automated test suite, or start the FastAPI application.

Google OAuth credentials are required only when making requests that use the real Google Calendar provider.

---

## 1. Clone the Repository

```bash
git clone https://github.com/Airbus-A330/OSPSD-Team-2.git
cd OSPSD-Team-2
```

To reproduce a particular submitted release, check out its published tag before installing dependencies:

```bash
git checkout <release-tag>
```

Published release tags are immutable.

---

## 2. Install uv

Check whether uv is already installed:

```bash
uv --version
```

The project supports **uv 0.12.17 or newer**.

If `make check` reports that your running uv is too old, update the installation
that appears in `command -v uv`. For a Homebrew installation:

```bash
brew upgrade uv
uv --version
make check
```

To run the checks with the exact CI version without changing your installed uv:

```bash
uv tool run --from uv==0.12.17 uv run --locked make check
```

The outer command supplies uv 0.12.17 to the nested Makefile commands as well.
Keep the project's `required-version` and lockfile unchanged for this setup fix.

### macOS / Linux

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### Windows PowerShell

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Other installation methods are available in the official uv documentation:

https://docs.astral.sh/uv/getting-started/installation/

---

## 3. Install Python and Locked Dependencies

From the repository root:

```bash
uv python install 3.12
uv sync --locked
```

The project uses:

- `pyproject.toml` for direct dependencies;
- `uv.lock` for the exact resolved dependency set.

No virtual-environment activation is required. Use `uv run --locked` for project commands.

---

# Container and Infrastructure

For the hosted entry point, locked Docker build, Render Blueprint, runtime
configuration, account prerequisites, and teardown, see
[Deployment](docs/DEPLOYMENT.md). Local development below continues to use
`app.main:app`; containers use the validated and protected `app.hosting:app`.
The service has been deployed through the documented Delivery workflow. Leon Liu
owns the direct Render account; routine team deployments use the protected GitHub
workflow without sharing his provider credentials. Nicolas Ollivier independently
tested the application against the Render-hosted build.
For MS2 the Blueprint selects three Free web services and a shared Render PostgreSQL database. OAuth application credentials are supplied at runtime and per-user grants remain encrypted across web-service restarts.
See the deployment guide for cold-start limits and the protected ownership and
GitHub/CD access model.

---

# Fresh Checkout Verification

A new contributor can verify the repository without Google credentials.

If GNU Make is installed:

```bash
uv sync --locked
make check
```

`make check` verifies:

- formatting;
- linting;
- static type checking;
- automated tests;
- Python compilation;
- application import.

If GNU Make is not available, run the equivalent commands:

```bash
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy .
uv run --locked python -m pytest
uv run --locked python -m compileall app agent_service
uv run --locked python -c "import app.main, agent_service.main"
```

These automated checks use controlled dependencies and do not require Google credentials or live Google Calendar access.

---

# Running the Service

Start FastAPI from the repository root:

```bash
uv run --locked uvicorn app.main:app --reload
```

The service is available at:

```text
http://127.0.0.1:8000
```

FastAPI Swagger UI is available at:

```text
http://127.0.0.1:8000/docs
```

## Agent service

The Milestone 2 agent is a separate FastAPI process. It accepts natural-language
goals, uses a configured model through a stable interface, and may read only
through this API service. Write requests are registered as exact proposals with
the authoritative approval API before an owner can approve their execution.

With the API service running on port 8000, configure `OPENAI_API_KEY` locally and
start the agent on port 8001:

```bash
uv run --locked uvicorn agent_service.main:app --port 8001
```

See [Agent service](docs/AGENT.md) for its HTTP operations, model/API settings,
tool contracts, limits, persistence seam, deterministic tests, and honest
real-model evaluation status. Credentials are not part of the repository or
runtime artifact.

The canonical API contract is:

[`docs/CONTRACT.md`](docs/CONTRACT.md)

---

# Public API

The final API exposes six operations:

| Method | Route | Behavior |
|---|---|---|
| `GET` | `/events/{event_id}` | Retrieve one event |
| `GET` | `/events` | List events |
| `POST` | `/events` | Create an event |
| `PUT` | `/events/{event_id}` | Fully replace an existing event |
| `PATCH` | `/events/{event_id}` | Partially update an existing event |
| `DELETE` | `/events/{event_id}` | Delete an event |

The public Event representation is:

```json
{
  "id": "event-id",
  "title": "Event title",
  "start": "2026-10-22T10:00:00-04:00",
  "end": "2026-10-22T11:00:00-04:00"
}
```

The service supports timed events; externally created untitled events return an empty title.

For exact request rules, status codes, validation behavior, and error responses, use:

[`docs/CONTRACT.md`](docs/CONTRACT.md)

---

# Error Contract

The four common operations use the tagged shared Calendar contract. Listing and
PATCH retain their documented extension behavior; see [CONTRACT.md](docs/CONTRACT.md).

| Condition | HTTP Status | Error Code |
|---|---:|---|
| Malformed/non-JSON or empty body | `400` | `invalid_input` |
| Invalid fields, values, or path input | `422` | `invalid_input` |
| Existing workflow document path | `409` | `conflict` |
| Missing resource | `404` | `not_found` |
| Access denied | `403` | `access_denied` |
| Unexpected response or uncertain write | `502` | `provider_error` |
| Temporarily unavailable / confirmed quota rejection | `503` | `provider_unavailable` |

Uncertain writes have `retryable=false` and are never automatically retried.

Example:

```json
{
  "error": {
    "code": "not_found",
    "message": "Event not found",
    "retryable": false
  }
}
```

Google SDK objects, raw provider responses, credentials, tokens, and provider error messages are not exposed through the public API.

---

# Quick API Examples

The examples below use the real provider and therefore require Google Calendar configuration first.

## Create an Event

```bash
curl -i -X POST http://127.0.0.1:8000/events \
  -H "Content-Type: application/json" \
  -d '{"title":"OSPSD Test Event","start":"2026-10-22T10:00:00-04:00","end":"2026-10-22T11:00:00-04:00"}'
```

Expected:

```text
HTTP 201
```

Save the returned `id` for the following examples.

---

## Retrieve the Event

```bash
curl -i http://127.0.0.1:8000/events/<event-id>
```

Expected:

```text
HTTP 200
```

---

## List Events

```bash
curl -i "http://127.0.0.1:8000/events?limit=10"
```

`limit` defaults to `10` and accepts values from `1` through `100`.

Expected:

```text
HTTP 200
```

---

## Replace the Event

`PUT` is a complete replacement of the editable fields of an existing event.

```bash
curl -i -X PUT http://127.0.0.1:8000/events/<event-id> \
  -H "Content-Type: application/json" \
  -d '{"title":"OSPSD Replaced Event","start":"2026-10-22T12:00:00-04:00","end":"2026-10-22T13:00:00-04:00"}'
```

Expected:

```text
HTTP 200
```

`PUT` does not intentionally recreate a missing or deleted event. Missing events use the documented `404 not_found` response.

---

## Partially Update the Event

`PATCH` changes only the supplied fields.

```bash
curl -i -X PATCH http://127.0.0.1:8000/events/<event-id> \
  -H "Content-Type: application/json" \
  -d '{"title":"OSPSD Patched Event"}'
```

Expected:

```text
HTTP 200
```

Omitted fields remain unchanged.

---

## Delete the Event

```bash
curl -i -X DELETE http://127.0.0.1:8000/events/<event-id>
```

Expected:

```text
HTTP 204
```

A subsequent retrieval of the deleted event should return:

```text
HTTP 404
```

---

# Google Calendar Provider Setup

Google Calendar is the concrete provider used during normal provider-backed service execution.

Complete OAuth setup, permissions, credential locations, verification steps, known provider limitations, and cleanup instructions are documented in:

[`docs/PROVIDER.md`](docs/PROVIDER.md)

In summary, real-provider execution requires your own Google OAuth credentials.

Never commit:

- OAuth client credentials;
- access tokens;
- refresh tokens;
- `.env` files;
- local credential files;
- API keys.

Local provider secrets must remain outside version control.

Automated tests do not require these credentials.

---

# Testing

Run the complete credential-free test suite with:

```bash
uv run --locked python -m pytest
```

Or, with GNU Make:

```bash
make test
```

Tests cover:

- public HTTP behavior;
- input validation;
- domain models;
- controlled `EventProvider` substitution;
- Google provider translation;
- Level 5 failure behavior;
- malformed request handling;
- caching behavior;
- concurrency and invalidation regressions.

The detailed testing strategy and coverage map are documented in:

[`docs/TESTING.md`](docs/TESTING.md)

---

# Real-Provider Verification

Automated tests intentionally use controlled dependencies so they remain deterministic, credential-free, and network-free.

Real Google Calendar verification is performed separately.

The documented verification procedure exercises all six public operations and compares the expected API result with the observable Google Calendar result.

Follow:

[`docs/PROVIDER.md`](docs/PROVIDER.md)

Use disposable events for provider verification and clean them up when finished.

---

# Caching

The service includes the optional event-cache extension.

The cache uses:

- keys scoped by calendar ID and event ID;
- a 60-second TTL;
- bounded storage of 256 entries;
- deterministic eviction;
- write-aware invalidation/update behavior;
- concurrency protection against stale cache restoration.

The cache is process-local and is not shared across multiple service processes or deployments.

Implementation details, permitted staleness, provider-call behavior, and complexity are documented in:

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

Testing evidence is documented in:

[`docs/TESTING.md`](docs/TESTING.md)

---

# Repository Structure

```text
.
|-- .github/workflows/   # CI workflows
|-- app/                 # Application, composition, domain, cache, and provider code
|   `-- api/             # Thin FastAPI routes and HTTP validation
|-- agent_service/       # Separate model, tool, run-store, and agent-loop service
|-- docs/                # Contract, design, provider, testing, and decision docs
|-- tests/               # Credential-free automated tests
|-- AGENTS.md            # Repository-wide contribution rules
|-- Makefile             # Canonical development commands
|-- pyproject.toml       # Project configuration and direct dependencies
|-- uv.lock              # Locked dependency versions
`-- README.md
```

The project intentionally favors clear boundaries and straightforward Python over unnecessary abstraction.

---

# Documentation

| Document | Purpose |
|---|---|
| [`docs/CONTRACT.md`](docs/CONTRACT.md) | Canonical public API, validation, and error behavior |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Architecture, provider boundary, operation cost, and caching |
| [`docs/PROVIDER.md`](docs/PROVIDER.md) | Google Calendar configuration and real-provider verification |
| [`docs/TESTING.md`](docs/TESTING.md) | Test strategy, coverage, and regression evidence |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | Engineering decisions and trade-offs |
| [`docs/DESIGN.md`](docs/DESIGN.md) | Current product architecture, trust boundaries, and design decisions |
| [`docs/READINESS.md`](docs/READINESS.md) | Current HW3 release decision, scope, and verification |
| [`docs/evidence/README.md`](docs/evidence/README.md) | Evidence format, location, and privacy rules |
| [`docs/JOINT_CALENDAR_CONTRACT.md`](docs/JOINT_CALENDAR_CONTRACT.md) | Cross-team Calendar contract decision memo |
| [`docs/TEAM_AGREEMENT.md`](docs/TEAM_AGREEMENT.md) | Team workflow and collaboration |
| [`docs/AGENT.md`](docs/AGENT.md) | Agent-service operations, tools, safety boundaries, and evaluation procedure |
| [`AGENTS.md`](AGENTS.md) | Repository-wide contribution rules |

---

# Code Quality

The canonical complete local check is:

```bash
make check
```

If Make is unavailable:

```bash
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy .
uv run --locked python -m pytest
uv run --locked python -m compileall app agent_service
uv run --locked python -c "import app.main, agent_service.main"
```

To automatically format source files:

```bash
uv run --locked ruff format .
```

---

# Continuous Integration

GitHub Actions provides three required CI workflows:

- **Build** — verifies installation, compilation, and application import;
- **Format** — verifies formatting, linting, and configured static analysis;
- **Tests** — runs the automated behavioral suite.

Workflow definitions are located under:

```text
.github/workflows/
```

All required checks must pass before a change is considered release-ready.

---

# Contributing

Before making a change:

1. open or read the relevant GitHub issue;
2. read [`AGENTS.md`](AGENTS.md);
3. read the relevant section of [`docs/CONTRACT.md`](docs/CONTRACT.md);
4. inspect the existing implementation and tests;
5. understand the issue acceptance criteria.

A substantive change should normally include:

- implementation;
- focused regression or unit tests;
- integration tests when a meaningful boundary changes;
- relevant documentation updates.

Changes should be submitted through focused pull requests and reviewed by another teammate before merge.

Avoid unrelated refactoring in feature or bug-fix pull requests.

---

# Public Contract Policy

Public API behavior is treated as a contract.

Changes to:

- routes;
- HTTP methods;
- request models;
- response models;
- public fields;
- status codes;
- validation rules;
- documented errors;

must be intentional and reflected consistently in:

- implementation;
- automated tests;
- documentation.

The canonical source of truth is:

[`docs/CONTRACT.md`](docs/CONTRACT.md)

---

# Development Principles

Prefer:

- small changes;
- clear names;
- explicit types;
- focused functions;
- deterministic tests;
- established libraries;
- straightforward Python.

Avoid unnecessary:

- abstraction layers;
- wrapper hierarchies;
- factories;
- custom dependency-injection frameworks;
- speculative infrastructure;
- premature optimization.

A more complicated design should solve a concrete problem.

---

### MS2 container preview

[Shared image and local three-service startup](docs/MS2_CONTAINER_PREVIEW.md)
documents the local SQLite stack. The [MS2 Render runbook](docs/HW3_DEPLOYMENT.md#ms2-release-configuration) uses a separate API, agent and UI with managed PostgreSQL shared by the first two services.

# License

This project is licensed under the [MIT License](LICENSE).
