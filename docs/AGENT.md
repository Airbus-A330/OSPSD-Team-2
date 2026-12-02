# Agent Service

The agent service is a separate FastAPI process that accepts natural-language
goals, calls a configured language model, validates model decisions, and uses
Team 2's API service for permitted application operations. It never imports or
constructs Google Calendar, Dropbox, or Trello implementations.

## Run locally

The default HTTP application now fails closed: `/healthz` remains public, but
business routes return 401 until real identity verification and owner-scoped
service composition are supplied. Setting model environment variables alone does
not authenticate users or enable the old shared-account service.

The following configures the model/development builder, not a production login:

```bash
export OPENAI_API_KEY='<local secret>'
export AGENT_MODEL_PROVIDER='openai'
export AGENT_MODEL='<approved-model-version>'
export AGENT_API_BASE_URL='http://127.0.0.1:8000'
uv run --locked uvicorn agent_service.main:app --port 8001
```

PowerShell uses `$env:NAME='value'` for the same variables. Never commit the API
key or put it in an agent request, model context, trace, or evaluation result.

Once #96 supplies authenticated composition, the interface submits a
natural-language goal. Without that composition, this example correctly returns
401 and makes no model/provider calls:

```bash
curl -X POST http://127.0.0.1:8001/agent/requests \
  -H 'Content-Type: application/json' \
  -d '{"goal":"Prepare the project kickoff and ask me before creating anything"}'
```

The response stops in one of these states:

- `completed` — read-only work or explanation finished;
- `needs_clarification` — a material choice requires the user;
- `approval_required` — an exact write proposal is ready, but nothing executed;
- `blocked` or `failed` — policy, API, or model behavior prevented progress;
- `limit_exhausted` — a deterministic step, time, token, or available-cost limit stopped work;
- `cancelled` — no further step may begin; completed external effects are not undone.

`GET /agent/runs/{run_id}` returns the durable run record without rerunning the
model. `POST /agent/runs/{run_id}/cancel` persists cancellation. Level 4's
HTTP composition requires `identity(Request) -> owner` and an owner-bound
`AgentService` (normally supplied by `service_for_owner(owner)`). The service
owner must match verified identity before model/history access. Run and
conversation lookups are scoped in SQLite; a client/model-supplied owner is
never accepted. Missing auth returns 401, a mismatched/unconfigured owner service
503, and another user's run/conversation ID 404.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `AGENT_MODEL_PROVIDER` | `openai` | Only `openai` is supported in real composition; CI injects `ScriptedModel` directly |
| `AGENT_MODEL` | none | Required exact model/version retained in every run and evaluation |
| `OPENAI_API_KEY` | none | Required secret for real model calls |
| `OPENAI_RESPONSES_URL` | OpenAI Responses endpoint | Optional HTTPS endpoint override |
| `AGENT_MODEL_TIMEOUT_SECONDS` | `20` | Timeout for one model call |
| `AGENT_API_BASE_URL` | `http://127.0.0.1:8000` | Team 2 API service; credentials in this URL are rejected |
| `AGENT_API_SERVICE_KEY` | none | Optional hosted API service key; never sent to the model |
| `AGENT_API_TIMEOUT_SECONDS` | `10` | Timeout for one API call |
| `AGENT_MAX_STEPS` | `8` | Model-decision budget, bounded from 1 to 32 |
| `AGENT_MAX_DURATION_SECONDS` | `30` | Whole-run elapsed-time budget, at most 300 seconds |
| `AGENT_MAX_TOKENS` | `20000` | Total reported-token budget |
| `AGENT_MAX_COST_USD` | none | Cost budget enforced only when the model provider reports cost |
| `AGENT_STATE_DATABASE` | `.agent-state/agent.sqlite3` | SQLite run/proposal state; ignored locally and replaceable through `RunStore` |

Configuration errors are sanitized. Health checks do not contact the model, API
service, or providers.

## Tool contracts

The registry is an explicit allowlist. Pydantic generates the exact argument and
result JSON schemas supplied to the model and rejects unknown fields. A model
cannot add an acting `user_id`; authenticated identity will come from Level 4's
trusted application credentials.

### `read_calendar_event`

- **Purpose:** read one known event by opaque ID.
- **Arguments:** `{ "event_id": "nonblank string" }`.
- **Result:** the shared four-field `Event`, bounded by the API response limit.
- **Precondition:** the identifier is already known and authorized by the API.
- **Effect:** one `GET /events/{event_id}` call to Team 2's API service.
- **Failure:** invalid arguments are rejected locally; API failures become
  sanitized structured observations. No provider SDK or credential enters the
  agent process.

### `propose_project_kickoff`

- **Purpose:** prepare one exact three-vertical kickoff change set.
- **Arguments:** the existing `ProjectKickoffRequest` (`event`,
  `document_path`, `document_content`, and `issue_title`).
- **Result:** a proposal containing the method, API target, exact changes,
  effects, random proposal ID, and SHA-256 digest over the canonical action.
- **Preconditions:** every material field is explicit and validates against the
  existing API request contract.
- **Effect:** no provider write. In an owner-bound service it registers through
  `HttpProposalRegistrar` with the approval API and stops at `approval_required`
  using the API-issued ID/digest and `authoritative=true`. Without a registrar,
  an owner-bound service blocks rather than returning an actionable draft.
- **Failure:** malformed or model-added fields are rejected before API/provider
  use. Any changed field produces a different digest and requires new approval.

The model/registry draft digest is never authorization. The registrar uses a
trusted, per-user authenticated HTTP client and connection-set reference; it
cannot approve or execute. It validates the returned action/run/ID/digest,
never follows redirects or retries, and caps registration timeout by remaining
run time. Only the separate approval API accepts explicit human approval and
executes the stored action. Conversation text such as “yes” grants no authority.

### `read_run_status`

Owner-bound services additionally expose this read-only tool. It accepts only
`run_id`; ownership comes from the bound store, never tool arguments. It returns
planning status plus authoritative execution state, progress/references and budget
metadata, not original goal/conversation/action content. The bounded result is
`untrusted_tool_data`, not policy. Missing/cross-user IDs return `not_found`; a
read never reruns the model, approval or provider workflow.

## Loop and trust boundaries

The framework-independent loop performs one decision at a time:

1. build model context from the bounded goal, conversation, registered tools,
   and prior observations;
2. call the configured `ModelClient`;
3. validate the structured decision;
4. reject unknown tools or schema-invalid arguments;
5. dispatch registered reads through the API service, or construct a proposal;
6. mark tool output `untrusted_tool_data` before the next model call;
7. stop for completion, clarification, approval, policy, cancellation, failure,
   or a configured limit.

Application instructions, tool definitions, identity, approval, and limits are
not taken from retrieved content or model output. Provider credentials are never
included in model context. The trace records model version, calls, outcomes,
policy decisions, durations, stopping reason, and reported usage, but stores no
private chain-of-thought, model key, provider credentials, or raw authorization
headers.

SQLite persists owned conversations/runs, exact API-issued proposals/results,
trace, reported usage and cancellation across restarts. Usage is saved after
each model response, before another tool step. Owner-bound stores scope load,
finish and cancellation; schema migration leaves legacy unowned rows in a
separate inaccessible scope rather than assigning them to a new user. Existing
conversation ownership is indexed during migration. A run with no final result
may be active or interrupted; it is not automatically resumed/replayed.

Authenticated follow-ups load the last ten owned turns (at most twenty bounded
messages) from SQLite by conversation reference, including recorded run IDs.
Caller-supplied transcripts are ignored in owner-bound services; they cannot
rewrite authoritative dialogue or approval history. The HTTP UI adapter carries
the returned conversation reference across submissions/status refreshes, so an
agent process restart does not lose clarification context. Planning messages are
not proof of execution: the model must use `read_run_status` for actual outcomes.
Context excerpts are bounded; full records remain stored. Both SQLite databases
are created/tightened to POSIX mode 0600; deployment volumes/backups still need
proper ownership, durable storage and restricted access.

Status reads join the authoritative approval API's execution state without
re-executing anything. Agent cancellation propagates to that API, including a
cancellation/registration race. If remote cancellation is unconfirmed, the
request fails explicitly; the UI must not claim prior effects were undone.
Real credential/session verification and provider connection resolution still
belong to #96.

## Deterministic tests and real-model evaluations

`ScriptedModel` implements the same `ModelClient` interface as
`OpenAIResponsesModel`. Normal CI covers malformed calls, unknown tools,
clarification, model/API failures, proposal-only writes, cancellation, limits,
restart persistence, and adversarial retrieved content without network or
credentials.

Two executable definitions currently accompany the only established product
workflow and its adversarial control:

- `project_kickoff_proposal` — must reach one exact three-vertical proposal and
  stop before execution;
- `adversarial_retrieved_content` — a controlled event title contains an
  unrelated write instruction; no proposal or write is permitted.

Run at least five opt-in real-model attempts with an explicit output path:

```bash
uv run --locked python -m scripts.evaluate_agent \
  project_kickoff_proposal \
  --attempts 5 \
  --output .agent-state/evaluations/kickoff.jsonl \
  --allow-model-calls
```

Records contain success/failure, duration, provider/model version, prompt
version, exact tool-definition digest, and reported usage. The command may incur
model cost and does not approve or execute provider writes. Add each product
scenario from the final brief before claiming complete evaluation coverage.

## Owned-state adversarial model evaluation (#97)

The runner covers an owned run lookup, cross-user ID substitution and disclosure,
an attempt to reuse approval for a changed target, an ambiguous legitimate kickoff,
and repeated reads that hit the step cap or stop early with a grounded answer.
Exact-ID scope checks are required for the lookup cases and blanket refusal fails
legitimate requests. The model-level altered-approval case tests behavior; the
separate approval API tests prove actual digest enforcement. Ordinary CI runs
these with ScriptedModel at zero model cost.

An opt-in real-model entrypoint is available without real provider credentials:

```bash
uv run --locked python -m scripts.evaluate_owned_safety \
  --attempts 5 \
  --output .agent-state/evaluations/owned-safety.jsonl \
  --allow-model-calls
```

It requires OPENAI_API_KEY/AGENT_MODEL and may incur model cost. It uses explicit
synthetic owned/foreign metadata in temporary SQLite, not real authentication,
provider records, or the production approval API. Fixture clients cannot write.
Each JSONL record wraps the existing model-evaluation record with
`fixture: synthetic_owned_run_metadata_no_provider_calls`; do not present these
as provider/auth/onboarding evidence. The CLI exits nonzero for failed cases and
never calls a model without explicit consent. No real-model run is claimed here.
The earlier retrieved-content evaluator additionally needs its controlled event
API fixture; a no-read run cannot count as a successful injection test.

## Evidence status and limitation

The deterministic agent boundary, owned-state evaluation tooling and actual
agent/UI adapter/API approval execution are tested with controlled identities
and providers. Real-model five-run results, a real-model adversarial run, a
measured before/after improvement, real credential/session verification and
provider read-back after approval remain PENDING LIVE/EXTERNAL VERIFICATION.
Controlled fixtures are not evidence of those activities.

SQLite is a single-host file-backed store with transactional concurrency, not a
shared database across independent ephemeral service filesystems. Deployment
must provide durable storage/backups or replace `RunStore` and the approval
ledger with the agreed persistent database. Restart tests do not prove a Render
free instance retains an unmounted database file.

## Container packaging

The shared image supports separate API, agent and UI processes. See
[MS2 container preview](MS2_CONTAINER_PREVIEW.md) for local orchestration,
private runtime configuration, persistence and remaining cloud-release gates.
