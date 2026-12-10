# Workspace getting started

Kickoff Handoff puts a kickoff document, a follow-up issue, and a calendar
event in one approval flow. The workspace offers the natural-language
Assistant and a deterministic Manual Kickoff form. Both hosted paths require
approval of an exact proposal before any provider write. See the
[product scenarios](HW3_MS2_PRODUCT_BRIEF.md) and the
[redesign verification record](UI_WORKSPACE_REVIEW.md).

## Hosted sign-in

1. Open [Kickoff Handoff](https://ospsd-team-2-5ogi.onrender.com/) and use
   **Sign in with Google** on the landing page.
2. Open **Connections**. Select **Connect** for Calendar, your chosen document
   storage, and Trello. Select **Continue to …** to review permissions on the
   provider's site. After returning, check the reported connection status.
   Use **Refresh account status** if it has not updated. Choose the Trello board
   and list by name, or use manual list ID entry if discovery is unavailable.
   Choose Dropbox or Team 6. For Team 6, connect your own Google Cloud
   bucket or use an existing [operator-linked bucket](STORAGE.md#link-a-team-6-bucket-to-a-signed-in-user).
3. Use **Assistant** to prepare a kickoff or check an existing one. Expand
   **View full details** on each proposal card to check the destination, full
   document text, and event times before selecting **Approve all three changes**
   or **Approve this exact version**. Request changes or reject if anything is
   wrong. The sidebar opens each workspace section without clearing the draft.
4. To prepare the same workflow without a model, use **Manual kickoff**. Choose
   start/end dates and times with the native picker and check the displayed IANA
   time zone (for example `America/New_York`). The browser suggests its zone;
   without JavaScript, enter it yourself. The server applies each date's daylight
   saving offset. Nonexistent clock-change times are rejected; for a repeated
   hour, choose **ISO times with UTC offsets** to identify the exact occurrence.
   Fill in the remaining fields, select **Review changes**, and approve the exact API
   proposal with **Confirm and create all three**. To change the draft, first
   select **Reject and edit**. **Refresh recorded outcome** reads the same
   proposal without repeating a write.
5. Open **Usage** for aggregate counts or **Account** to sign out.

### Which Google account can I use?

The website sign-in and Google Calendar consent are separate steps. Use your own
Google account for Calendar. Google accepts accounts according to the Calendar
OAuth project's Audience. Under **External / Testing**, the operator must add
your exact address to **Test users**, including for a personal Gmail account.
An `org_internal` error means that the client handling that request is restricted
to its Google Workspace organization. The operator can check the Audience for
that client. A successful website sign-in alone does not grant Calendar access.

## Local preview

1. Ask the operator to start the interface, then open **http://127.0.0.1:8002**.
2. Check which environment the operator supplied. The controlled demo uses
   synthetic accounts and provider records. Keep real credentials out of it.
3. In **Manual kickoff**, enter a searchable event title such as `Atlas kickoff`,
   choose start/end dates and times and confirm the time zone. Enter a lowercase
   document path, document text, and follow-up issue title. For example:
   - Start: January 15, 2030, 10:00 AM
   - End: January 15, 2030, 10:30 AM
   - Time zone: `America/New_York` (the review shows `-05:00`)
   - Document path: `/projects/my-test-project/kickoff.md`
4. Select **Review changes**. No provider write happens during review. Check the
   complete document text, issue title, and event times. Select **Reject and edit**
   to change them, or **Confirm and create all three** to submit once.
5. While waiting, leave the page open. The backend executes document → issue →
   calendar. It does not stream step updates, so the interface says **awaiting
   backend confirmation** rather than guessing which step is running.
6. Read each result. Use **Open created document/card/event** when a direct link
   is available, and keep the returned document path/ID, issue ID, and event ID.
   Links open in a new tab and may require signing into the connected provider
   account. If no link is available, use the retained reference to find the
   record in that service. Print the page if you need a copy. Client drafts/results expire after 30 minutes
   of inactivity or a restart; this is not a durable run-history service.

### Result link availability

New authenticated executions can retain Google Calendar's `htmlLink`, Trello's
card `url`, and Dropbox's `preview_url`. These are fetched read-only with the
same owner's execution connection snapshot. Google Cloud Storage uses its
known bucket and object path for an authenticated console link. No sharing link,
permission change, or temporary public download URL is created. The interface
only renders approved HTTPS provider destinations.

Confirmed writes are persisted before optional link lookup. A missing URL,
metadata permission failure, timeout, or token refreshed only inside a provider
SDK leaves the successful result and its references intact. Dropbox does not
return `preview_url` for every file; older runs, controlled fixtures, and generic
S3 destinations also may have no direct link. The UI explicitly explains this
fallback. Refreshing a result reads the recorded links; it never retries writes
or creates links retroactively.

### If something goes wrong

- **Failed:** read the backend's message and the suggested correction. Inspect
  whether any step succeeded before beginning a new execution.
- **Partially succeeded:** earlier records still exist. Keep their references
  and ask the account owner to reconcile the incomplete steps. Nothing is rolled back.
- **Uncertain:** a write may have happened even though confirmation was lost.
  Do not submit again. Retain the original path and request details for the owner.
- **Document path already exists:** do not rename it merely to bypass the error.
  Ask the owner to compare its contents and earlier results first.
- **Access denied:** check access to Team 2's service and ask the owner to check
  the affected connection. The interface never needs a Google/Dropbox/Trello token.

Refreshing a result does not repeat its POST. A consumed review cannot be
submitted again. Hosted execution also uses the API's durable, single-use
approval claim. A fresh approved proposal is a separate write operation.

### Assistant and account panels

When `INTERFACE_AGENT_URL` is configured, the assistant uses the implemented
agent request, durable-status, and cancellation operations. It displays the exact
proposal digest, API action, before/after changes, affected services, and effects.
With the authenticated API configured, the adapter offers approval only for an
API-issued authoritative proposal. It checks the exact ID, run, and digest,
sends consent using the current session, and dispatches once. Refresh reads
recorded status from the approval API without executing. Rejection requests
cancellation; it does not undo completed effects. The Assistant retains the latest 20 exchanges in the current browser session.
Only the current proposal offers actions. Signing out clears the conversation.
A plain chat message is not approval. The account panel uses the signed-in session for connection status,
reconnect, and disconnect.

The controlled demo supplies **fake** agent/account responses to exercise these
screens. Controlled demo screenshots and synthetic sign-in do not establish
hosted account access or provider outcomes.

## Terminal Interface

`interface/cli.py` is a second, terminal client for the same product. It is a
presentation layer over the same `HTTPAccountClient` and `HTTPAgentClient` the
web interface uses, composed by the same `session_agent_client` helper. It
calls only existing API and agent-service endpoints. It needed no API change
and holds no provider credentials, database access or approval state of its own.

**Setup.** Run `uv sync --locked` from the repository root. Point the CLI at the
services with the same settings as the web interface:

| Setting | Default |
| --- | --- |
| `INTERFACE_API_URL` | `http://127.0.0.1:8000` (remote URLs must use HTTPS) |
| `INTERFACE_AGENT_URL` | `http://127.0.0.1:8001` (remote URLs must use HTTPS) |
| `TEAM2_SESSION_TOKEN` | none. Without it, every command except `status` and `--help` stops with "Authentication required" |

**Session.** The CLI does not sign you in itself; it reuses a Team 2 session that
was already issued. Sign in with Google on the web interface, then copy
the value of the `team2_session` cookie from your browser's developer tools
(Application/Storage → Cookies). That value is your one-hour application session.
Treat it like a password: enter it without leaving it in shell history, never
commit it, and sign out on the web page to revoke it.

```bash
read -rs TEAM2_SESSION_TOKEN && export TEAM2_SESSION_TOKEN   # bash/zsh
```

```powershell
$env:TEAM2_SESSION_TOKEN = Read-Host -MaskInput "Team 2 session"   # PowerShell 7
```

**Commands.**

```bash
uv run --locked python -m interface.cli status
uv run --locked python -m interface.cli ask "Prepare a kickoff for our Milestone 3 launch work"
uv run --locked python -m interface.cli ask "Use Friday at 3pm instead" --continue <RUN_ID>
uv run --locked python -m interface.cli run <RUN_ID>
uv run --locked python -m interface.cli approve <RUN_ID> --digest <DIGEST>
uv run --locked python -m interface.cli reject <RUN_ID>
uv run --locked python -m interface.cli usage
```

`status` shows whether you are signed in and whether Calendar, Dropbox and Trello
are connected, disconnected or need attention. `ask` sends a request to the
agent and prints the run ID, status, the agent's message and, when a change is
proposed, the exact changes and the proposal digest. `run` re-reads the
recorded state of a run: proposal, approval status and confirmed outcomes.
It never reruns the agent or a provider operation.

**Approval.** `approve` requires the 64-character digest that `ask` or `run`
printed, so you approve only what you reviewed. The CLI re-reads the
authoritative proposal from the API. It then sends approval and execution only
if that proposal is still pending, is registered with the approval API, and still
has exactly that digest. Otherwise it stops and tells you to review the run
again. The API still enforces owner, digest, expiry, connection set and
single execution independently. `reject` uses the existing cancellation path.
It does not undo work that already completed.

**Errors.** The CLI prints short, actionable messages:

- Authentication required.
- Run not found; it may belong to another user.
- The proposal changed; review it again.
- A provider may need to be reconnected.
- The operation is uncertain; do not retry automatically.

It never prints tokens, stack traces or raw service responses. Proposal text is
shown with terminal control and bidirectional-override characters escaped so
model or provider text cannot disguise what you approve.

**Limitations.** Each `ask` starts a new conversation unless `--continue` is
given. Like the web client, it sends the conversation ID but no message history.
The CLI cannot sign in or connect providers; use the web interface for that.
It is a local client, not a deployed service.

## Usage Statistics Page

Open **/usage** on the web interface (also linked as **Usage** in the header)
after signing in. The terminal equivalent is `python -m interface.cli usage`.
Both read `GET /usage/summary` from the API with your session and show:

- **Requests**, **Approved Changes** and **Approved Change Rate**: accepted agent
  requests in the window, and those whose exact proposal was explicitly approved
  and confirmed `succeeded` by the API.
- **Active Users — Last 5 Minutes**: distinct signed-in people who submitted a
  request or approved a proposal in the previous five minutes.
- **Sessions Over Time**: agent conversations started per UTC date.

With no recorded activity the page says *No product usage has been recorded
yet.* It never shows sample data. Only counts are displayed. There are no names,
emails, requests, proposals or provider content. Any signed-in user can see
these aggregate counts; there is no separate administrator role. Definitions,
storage and limitations are in the
[usage statistics record](evidence/extra-credit/usage-statistics.md).

## Operator setup

Follow the repository [setup](../README.md#3-install-python-and-locked-dependencies),
then run `uv sync --locked`. Start Team 2's API separately using the existing
[configuration](HW3_DEPLOYMENT.md). To point the UI at that API:

```bash
export INTERFACE_API_URL=http://127.0.0.1:8000
export INTERFACE_AGENT_URL=http://127.0.0.1:8001
make interface-run
```

For a remote Team 2 API use HTTPS and supply its **application access token** as
`INTERFACE_API_TOKEN` through the local process environment. Do not put it in a
URL, command history, source file, browser form, or screenshot. This is the
existing test-account API access mechanism, not a provider credential or user login.
The token stays in the Python client's outbound Authorization header.

| Setting | Behavior |
| --- | --- |
| `INTERFACE_API_URL` | Team 2 API origin/base path; default `http://127.0.0.1:8000`; remote URLs require HTTPS |
| `INTERFACE_API_TOKEN` | Optional application bearer token for the configured API; never returned to the browser |
| `INTERFACE_AGENT_URL` | Optional agent-service origin; use `http://127.0.0.1:8001` locally and HTTPS remotely |
| `INTERFACE_AGENT_TOKEN` | Optional application bearer token for the agent; never included in model goals or browser responses |
| `INTERFACE_SECURE_COOKIE` | Set to `1` for an HTTPS-hosted interface; local loopback development leaves it unset |

`make interface-run` binds to loopback, port 8002, with access logging disabled.
This is a single-test-account preview. **Do not publicly deploy it** before
per-user authentication, backend approval enforcement, HTTPS/cookie configuration,
and durable run/reconciliation APIs are integrated. The container defaults to the
API; opt-in local UI/agent roles are documented in
[the container preview guide](MS2_CONTAINER_PREVIEW.md). The UI rejects non-local Host headers.

The Python web client owns HTTP requests and template rendering. The browser
script only updates waiting text and disables duplicate clicks; it contains no
API client. Because the service client is Python like the backend, a separately
generated TypeScript/OpenAPI client is not required. Integration tests exercise
the actual API schemas and route through HTTP. Jinja2 is an explicit runtime
dependency; httpx moves from the dev group to runtime at its existing version.

## Controlled demo and usability check

No provider credentials, real provider writes, or model calls are involved.
Start these in separate terminals from the repository root:

```bash
# Terminal 1: actual API routes with controlled providers
uv run --locked uvicorn interface.tests.demo:api --host 127.0.0.1 --port 8003 --no-access-log

# Terminal 2: UI pointed only at that local controlled API; fake agent/account panels
uv run --locked uvicorn interface.tests.demo:ui --host 127.0.0.1 --port 8002 --no-access-log
```

Open http://127.0.0.1:8002 and follow the user steps above. To demonstrate a partial
failure, stop Terminal 1 and restart it with:

```bash
INTERFACE_DEMO_FAILURE=calendar uv run --locked uvicorn interface.tests.demo:api --host 127.0.0.1 --port 8003 --no-access-log
```

The document and issue succeed synthetically, Calendar fails with `access_denied`,
and the UI preserves the earlier references. Add `INTERFACE_DEMO_UNCERTAIN=1`
to demonstrate an uncertain Calendar write. Stop both servers with Ctrl+C afterward.

The current port allocation reserves 8001 for the agent service. The historical
smoke record below predates that allocation and therefore lists its original ports.

Ask a teammate who did not implement this interface to use **only this page and
the interface**, without coaching. Have them:

1. Prepare a kickoff, identify exactly what will change, reject it, edit, review,
   and confirm; find all three resulting references.
2. Repeat with the controlled failure; explain what succeeded, what failed,
   and what they would safely do next.
3. Inspect a fake agent proposal and identify its target and exact digest;
   reject it or request a change. Confirm they understand the demo is synthetic.

Record the reviewer/date/commit, environment, task outcome, verbatim confusion,
severity, fix commit, and independent retest. Do not record secrets or private data.

| Evidence | Status |
| --- | --- |
| Automated forms → HTTP client → actual API with controlled providers | Covered by `interface/tests/test_web.py` |
| Native Manual time entry and result navigation | `interface/tests/test_time_inputs.py` covers seasonal offsets, DST gaps/overlap, explicit ISO fallback and no-JavaScript forms; `tests/test_resource_links.py` covers owner-scoped metadata, safe URLs, progress persistence, failures, and result rendering. No live provider writes. |
| Agent request/status/cancel adapter | Covered against the exact agent-service HTTP payloads with controlled transport; no live model call |
| Account and future approval adapter interactions | Covered using explicit fakes; no real auth/approval endpoints |
| Browser visual inspection | Pending: computer-use permission was unavailable in the implementation environment |
| Uncoached teammate success/failure session | Pending; no teammate session or feedback is claimed |
| Observed usability issues and fixes | Pending the uncoached session; do not infer these from automated checks |
| Live provider/model execution through this UI | Not performed |

On 2026-11-23, an automated local HTTP smoke check also ran two separate uvicorn
processes (web client on 8001, controlled API on 8002). Native-form HTTP submissions
confirmed all three synthetic references on success. Restarting the controlled
API with a Calendar rejection produced partial success with the document/issue
references retained, `access_denied`, reconciliation guidance, and rejection of
a repeated confirmation. Both processes were stopped afterward. This was a
programmatic HTTP check, not a browser visual review or a human usability session.

## Integration handoff

- **Product owner:** kickoff labels/fields live in `interface/web.py` and its
  templates. Keep business validation/execution in the API when replacing the scenario.
- **Alexander / Maksym:** `HTTPAgentClient` implements the agent service's request,
  status, and cancellation endpoints. Rejection sends the exact run/proposal ID
  and digest through the adapter and cancels the run. When the approval workstream
  adds authenticated execution, extend `available_decisions` only after its client
  can send the proposal ID and digest to that enforced endpoint. The backend must
  derive identity from verified credentials, enforce the current digest/approval,
  persist state, and prevent replay. The UI never executes agent tools itself.
- **Dorien:** `AccountClient` reports status and handles sign-in/reconnect/disconnect.
  A factory supplies a separate adapter per browser session. Implement the actual
  authentication/redirect/callback flow and verified per-user API credentials when
  the contract lands. Do not treat the UI session identifier as an authenticated user.
- **Hosting owner:** integrate the UI only after these security dependencies land.
  Transient UI state is not database storage. Restart/expiry discards drafts, not
  authoritative runs; backend run lookup must replace that limitation for launch.

Backend contracts and enforcement remain the source of truth. No provider SDK,
database client, provider credentials, new workflow rule, or duplicated agent/auth
subsystem is introduced by the interface.

## Container packaging

The shared image supports separate API, agent and UI processes. See
[MS2 container preview](MS2_CONTAINER_PREVIEW.md) for local orchestration,
private runtime configuration, persistence and remaining cloud-release gates.

### Test both kickoff storage options

Sign in and open **Connections**. On the **Google Cloud Storage** card, enter your existing bucket name,
select **Connect Google Cloud**, and grant access with a Google account that
can read and create objects in that bucket. Return and select **Refresh account
status**. Check that the displayed bucket
name matches your test bucket. Under **Document storage for kickoff**, choose **Dropbox**
or **Team 6 cloud storage** and select **Save storage choice** before requesting
a new agent proposal. Both options use your connected Google Calendar and Trello
list. A bucket hosted on Google Cloud Storage uses the Team 6 option.
Google Calendar authorization alone does not grant access to that bucket.

To test each option, request a kickoff using a unique lowercase document path,
review and approve it, then verify the document in the selected Dropbox account
or bucket and the corresponding calendar event and Trello card. Switch storage
and request a fresh proposal for the second run. If Google denies access, check the account and
bucket name, then reconnect. See the [storage setup guide](STORAGE.md#link-a-team-6-bucket-to-a-signed-in-user).
