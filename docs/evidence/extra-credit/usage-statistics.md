# Extra Credit — Usage Statistics Page

Current hosted evidence is the [December 7 UTC post-close aggregate capture](../launch-week/product-usage-post-close.json), interpreted in the [MS3 traction report](../../HW3_MS3_TRACTION_REPORT.md). The metadata below describes the original local implementation check.

Date/time: 2026-12-02 (local implementation verification)
Performed by: implementation pass on branch `hw3-ms2-extra-credits`
Commit: base `ba66a0c886d8bef6eb658b88ebca81ea872ce8dc`; implementation commit `2500ea0675ad94c076d3d8abae4c8a7ec257fff2`
Release/tag: NOT APPLICABLE
Environment: local and controlled pytest stacks
Deployment ID: NOT RETAINED (no deployed capture yet)
CI run: NOT RETAINED
Image: NOT APPLICABLE

## Purpose

The assignment asks for a page that shows how the product is used: sessions over
time, the share of requests that end in an approved change, and the number of
people using it in the last few minutes. Use it to report traction at Demo Day.

## Metric definitions

| Metric | Definition |
| --- | --- |
| Session | One owned agent conversation (`conversation_id`), counted once on its UTC start date. Later requests in the same conversation, page refreshes, status polls and run refreshes never create sessions. |
| Requests | Accepted, owned agent runs (`POST /agent/requests` that the agent service persisted) created in the reporting window. |
| Approved changes | Requests whose API-issued proposal was explicitly approved and whose execution the API recorded as `succeeded`. Pending, rejected, cancelled, approved-but-unexecuted, failed and uncertain outcomes do not count, nor does model text that only suggests an action. |
| Approved change rate | `approved_changes / requests`, rounded to 4 decimals; `null` when there are no requests. |
| Active users (last 5 minutes) | Distinct internal user IDs with an accepted request or an explicit approval strictly within the last 300 seconds (`t > now − 300`). Reads and polling do not count. |
| Window | The last `days` UTC dates ending now (default 14, maximum 90). Active users always use the 5-minute window. |

## Storage source

There is no new database or analytics event stream. The two existing
authoritative stores lacked timestamps, so the smallest necessary additive
columns were added. They live wherever the stores already live: the shared
PostgreSQL database (`DATABASE_URL`) on Render, or the local SQLite files
(`AGENT_STATE_DATABASE`, `APPROVAL_DATABASE`) in development.

| Store | Change | Written when |
| --- | --- | --- |
| Agent run store, `agent_conversations` | nullable `created_at` | A new owned conversation is claimed inside the same transaction as its first run |
| Agent run store, `agent_run_owners` | nullable `created_at` | An owned run is accepted |
| Approval store, `exact_approvals` | nullable `decided_at` | The authoritative `pending → approved` transition succeeds (same `UPDATE`) |

Columns are epoch seconds: `DOUBLE PRECISION` on PostgreSQL (its `REAL` is
single precision) and `REAL` (8-byte) on SQLite. `app.database.add_timestamp_column`
adds them inside the existing schema transaction, which holds the schema advisory
lock on PostgreSQL and `BEGIN IMMEDIATE` on SQLite. API and agent processes
starting together therefore cannot race.

Success is read from the existing authoritative `exact_approvals.state =
'succeeded'`, matched on `(owner, run_id)`. The API already opened both stores,
so no deployment configuration changed. Columns are added with
`ALTER TABLE … ADD COLUMN` (`IF NOT EXISTS` on PostgreSQL) during schema
initialization. Nothing is deleted or reinitialized.
Inserts now name their columns. Rows from before the migration keep `NULL`
times and are excluded from time-windowed counts rather than guessed. Proposal
inspection responses are unchanged (`decided_at` is not returned).

Agent prompts, tool selection, step/retry budgets, proposal digests and approval
semantics are unchanged. The digest covers the `ExactAction` snapshot, which
was not modified. No usage data enters model context.

## API and page

- `GET /usage/summary?days=N` on the API (see [contract](../../CONTRACT.md#http-api)).
  It requires a valid session; any authenticated user may read the aggregates
  because there is no admin role.
- Web: `/usage` (header link **Usage**) renders four cards and a
  Sessions Over Time table through the signed-in session's `HTTPAccountClient`.
- Terminal: `python -m interface.cli usage`.
- Empty state: *No product usage has been recorded yet.* There is no sample data.

## Privacy rules

The response and page contain only counts and the window. They contain no user
IDs, emails, Google subjects, provider account IDs, tokens, conversation or run
IDs, request text, proposal content, calendar, Dropbox or Trello data, or model
output. The interface client rejects any response with extra fields
(`extra="forbid"`), so a future server change cannot silently leak identities
onto the page. Internal user IDs are used only to count distinct users and
never leave the API.

## Procedure

```bash
uv run --locked python -m pytest -q tests/test_usage_stats.py interface/tests/test_usage_page.py
uv run --locked python -m pytest -q interface/tests/test_cli.py -k usage
```

## Observed

`tests/test_usage_stats.py` **17 passed**; `interface/tests/test_usage_page.py`
**9 passed**; CLI usage end-to-end tests **2 passed** (inside the 24 CLI tests).
`tests/postgres_cases.py::test_usage_timestamps_migrate_and_aggregate_on_postgres`
passed against a disposable local `postgres:16` container. It migrates a
pre-existing table, checks that all three columns are `double precision`, and
aggregates 1 request / 1 approved change / 1 active user. CI runs the same
PostgreSQL suite.

| Requirement | Test evidence |
| --- | --- |
| Zero usage, one, two conversations, multiple dates, window edge | `test_no_usage_…`, `test_each_conversation_is_one_session_…`, `test_conversations_before_the_window_…` |
| Repeated activity in one conversation = one session | `test_repeated_activity_in_one_conversation_is_one_session` (real store) |
| Denominator counts all requests; pending/rejected/approved-only/failed/uncertain excluded; succeeded counted | `test_only_confirmed_approved_execution_counts_…` (real approval lifecycle: 7 requests → 1 approved change) |
| Cancelled run without proposal | `test_cancelled_agent_run_without_proposal_counts_only_as_a_request` |
| Success matched to the owning user | `test_success_is_matched_to_the_owning_user` |
| One user with many events = 1; distinct users counted; >5 min excluded; exactly 300 s excluded | `test_active_users_count_distinct_owners_…`, `test_activity_exactly_five_minutes_old_…` |
| Approval records its decision time | `test_approval_records_its_decision_time_for_activity` |
| Injectable clock, no `sleep()` | all tests use a fixed `NOW` and store `clock=` |
| Survives store reopen | `test_usage_survives_store_reopen` |
| Legacy databases migrate; ownership and pending approval still work | `test_legacy_run_database_migrates_…`, `test_legacy_approval_database_migrates_…` |
| Unauthenticated/forged session → 401 | `test_usage_endpoint_requires_authentication` |
| Exact aggregate JSON; no IDs, subjects, prompts, provider data or tokens; `user_id` query ignored | `test_usage_endpoint_returns_only_aggregates` |
| Window validation (400) and unconfigured stores (503) | `test_usage_endpoint_validates_window_and_reports_missing_stores` |
| Page cards, table, empty state, sign-in requirement, sanitized failure | `interface/tests/test_usage_page.py` |
| Client rejects identifying/unexpected fields | `test_account_client_rejects_unexpected_or_identifying_fields` |
| Real activity through the CLI appears in counts (2 requests, 1/2 approved, 2 active) | `test_usage_counts_real_cli_activity_without_identifying_it` |

Example output from a real local API process with empty databases (2026-12-02):

```text
$ TEAM2_SESSION_TOKEN=<issued> python -m interface.cli usage
No product usage has been recorded yet.
$ curl http://127.0.0.1:18000/usage/summary        # no Authorization header
{"detail":"Unauthorized"} status=401
```

## Screenshot

PENDING. Capture `/usage` from the deployed product during launch week. No
screenshot was produced in this pass and none is implied.

## Result

PASS for implementation and automated verification. Launch-week traction
numbers are **not yet available** and must not be estimated. Report them from
the deployed page at Demo Day.

## Limitations

- Activity before this change has no timestamps and is not counted.
- "Active" means a request or an approval in the last 5 minutes. Someone only
  reading a proposal is not counted.
- Any signed-in user can see the aggregate counts (no admin role).
- Counts are per deployment database. Deleting or restoring that database
  changes history.
- The API and agent service may run on different hosts. No upper time bound is
  applied, so small clock skew cannot drop real events.
