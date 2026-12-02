# HW3 Milestone 2 implementation tracker

This repository tracker links the [product scenarios](HW3_MS2_PRODUCT_BRIEF.md#s1--set-up-a-kickoff)
to their owning issues. Status below is a November 23, 2026 snapshot of GitHub.
Issue owners update the linked issue as work changes and revise this tracker
when a milestone, blocker, dependency or scope changes. Nicolas maintains the
planning links and records consequential changes with a reason.

| Issue | Owner | Scenario or capability | Current status | Dependencies and gates | Verifiable outcome |
| --- | --- | --- | --- | --- | --- |
| [#93 Product and plan](https://github.com/Airbus-A330/OSPSD-Team-2/issues/93) | Nicolas Ollivier | S1, S2 | Plan reviewed; Kickoff Handoff selected | Continue discovery and revisit the segment if the evidence contradicts the documented assumptions | Linked brief, assumption evidence, scoped tracker and updated design reviewed. |
| [#94 Interface](https://github.com/Airbus-A330/OSPSD-Team-2/issues/94) | Yasmin Hassoobh | S1, S2 | [PR #100](https://github.com/Airbus-A330/OSPSD-Team-2/pull/100) merged; human usability and integration gates remain | #95 agent and run status; #96 sign-in; #97 approval/results. Controlled adapters support independent UI work. | Uncoached teammate completes manual S1 and understands a controlled partial failure; pilot UI can reopen S2 with an owned run. |
| [#95 Agent service](https://github.com/Airbus-A330/OSPSD-Team-2/issues/95) | Alexander Freedman | S1, S2 | [PR #99](https://github.com/Airbus-A330/OSPSD-Team-2/pull/99) merged; owner/approval integration exercised in #97 working tree | #93 scenarios; #96 verified identity context; #97 durable state and execution. Scripted model and controlled API support independent work. Live evaluation requires credentials. | Proposes S1, answers S2 from owned status, obeys budgets/cancellation, and records at least five real-model trials per scenario plus adversarial and before/after evidence. |
| [#96 Identity and connections](https://github.com/Airbus-A330/OSPSD-Team-2/issues/96) | Dorien Zhang | S1, S2; isolation | Open; implementation status unconfirmed | Real account registration and provider consent/scopes gate live verification. Coordinate identity and connection ownership with #94, #95 and #97. | Two independently authenticated accounts with separate connections cannot access each other's resources or run data. |
| [#97 Durable execution](https://github.com/Airbus-A330/OSPSD-Team-2/issues/97) | Maksym Yemelianenko | S1, S2; approval, cancellation and replay protection | In progress: durable approval API, kickoff dispatcher, per-step cancellation/progress and execution budgets tested with controlled providers; default/hosted legacy writes now fail closed; real auth/per-user connection composition pending; actual agent and UI adapter controlled integration tested | Coordinate immutable action artifacts with #95 and verified identity with #96. Controlled identities and providers support independent tests. | Prove restart recovery, exact approval, atomic execution claim, zero replay, cancellation and preserved per-step outcomes. |
| [#98 Readiness and release](https://github.com/Airbus-A330/OSPSD-Team-2/issues/98) | Xingjian “Leon” Liu | S1, S2; launch readiness | Open; release evidence pending | Integrated #94–#97, live credentials, exact-commit CI, operational evidence and external review. | Record release/deployment traceability, scenario smoke tests, alert delivery and dependency-failure rehearsal with owned follow-ups. |

Build one thin S1 path through the interface, agent, identity, execution
and deployment before expanding coverage. Add S2 using the same durable
outcomes. Treat any guardrail failure or unverified identity/approval
boundary as a launch blocker. Review #99 and #100 against the chosen
scenarios and agree on shared integration seams before merging.

## #97 local implementation acceptance ledger

This is local implementation status, not deployed/real-user evidence. The isolated
approval API requires injected identity and an authorized action dispatcher. It is
mounted by default/hosted factories only when trusted composition is supplied;
otherwise all legacy writes fail closed. Real identity and per-user connection composition remain pending. The merged
agent service and real UI HTTP adapter now participate in controlled integration
tests; the stock UI still withholds approval until authenticated per-user client
composition is explicitly supplied.

| Issue acceptance criterion | Status and evidence/remaining work |
| --- | --- |
| DB conversations/runs/proposals/approvals/outcomes | PASS in file-backed controlled composition — owner-indexed conversations/runs, bounded DB-loaded dialogue, usage, proposals/approvals/progress/outcomes persist; deployed durable storage still required |
| No authoritative in-memory approval/execution state | PASS in controlled composition — agent/approval stores retain authority; client caches are presentation-only |
| Every write creates a structured proposal | PASS in controlled composition — actual default/hosted legacy paths deny writes before setup; approved kickoff dispatch uses an exact stored proposal |
| Approval bound to authenticated owner and exact proposal | PASS with controlled verified identities and HTTP bridge; #96's real Google session passed in isolation, not yet in the integrated approval path |
| Altering proposal invalidates approval | PASS in ledger — superseding and every changed action field tested |
| Expired approvals rejected | PASS in ledger/approval API server-time checks |
| Replayed approvals rejected | PASS in ledger/HTTP restart and concurrent-claim checks |
| Cross-user proposal/approval IDs rejected | PASS with controlled identities through real HTTP/SQLite |
| Authorization/approval rechecked before execution | PASS with controlled identity/connection checks at dispatch and every provider step; real provider authorization remains #96 |
| Pending approval survives restart without executing | PASS through actual agent, API-issued proposal and reopened owner store; no model/provider calls on refresh |
| Completed writes not replayed after restart | PASS through actual agent/API/workflow with controlled providers; completed status and references read without a second dispatch |
| Cancellation stops future work and preserves effects | PASS in controlled tests — actual agent propagates cancellation/races; workflow stops between mutations and retains durable references; in-flight calls are not undone |
| Step/retry/time/model-usage limits | PASS by phase — actual agent enforces limits and persists reported usage; API persists execution checkpoints; SDK retries/timeouts and cross-phase aggregation remain explicit limitations |
| Exhaustion stops safely with documented outcome | PASS in controlled agent and execution tests — persisted usage/halt reason, concurrency, restart and deadlines; no hidden replay |
| Scripted-model safety tests in CI | PASS in default automated suite — actual merged ScriptedModel/AgentService/ToolRegistry exercise HTTP proposal registration and real workflow with controlled providers; see PR #108 for revision-specific CI results |
| Unapproved model write makes zero provider calls | PASS with actual ScriptedModel loop — forged approval claims, approval/execute tool attempts, malformed args and forged owners never authorize provider calls; no live model claimed |
| Injection cannot change authority/tools/approval | PASS in actual scripted loop/registered tools — forged approval claims/owners and cross-user run reads rejected; output remains untrusted data. Live model behavior still unverified |
| Uncertain outcomes distinct from success/failure | PASS for ledger/isolated API — partial references and lost response tests |
| Executable real-model adversarial cases | PASS tooling — owned/cross-user and disclosure, altered approval, ambiguity and step-budget cases run through `scripts.evaluate_owned_safety`; `scripts.evaluate_agent` covers retrieved-content injection. Scripted fixtures pass; the [real Hydrogen CLI evaluation](evidence/agent-evals/2026-12-02/README.md) passed 35/35 on controlled state. Production model adapter and integrated live per-user runs remain pending |
| DESIGN documents persistence/approval/cancellation/safety | PASS — implemented boundaries, trusted composition, migration and live/deployment limitations documented |

Integration handoff: #96 supplies `identity(Request) -> stable user ID` (or raises
PermissionError), `permission(owner, connection_set_id)` (or raises PermissionError),
and `workflow(owner, connection_set_id)` returning a context-managed per-user
ProjectKickoffWorkflow. A connection-set reference must identify immutable
provider destinations/version: changing a calendar, bucket/workspace or board
must invalidate the old reference/approval and require a new proposal. Refreshing
credentials for the same authorized destinations must not silently retarget it.
The existing `KickoffActions` composes the latter two;
#96 need not implement another action registry. Never pass shared-account provider
composition as the resolver. The actual agent now binds SQLiteRunStore to the verified owner, registers drafts
with HttpProposalRegistrar, propagates cancellation (including registration races),
persists actual reported model usage, and joins authoritative execution status.
The read_run_status tool supports a returning user's owned-run query without
replaying execution or exposing original conversation/action content. No competing
conversation store or model loop was introduced. API execution budgets and agent
reported usage are separate persisted phases; do not claim API provider-phase
counters are model billing. Cross-service usage aggregation remains a documented
integration consideration. The interface must use
explicit digest approval, not a conversational yes. The agent's draft digest covers method/target/changes, while the execution digest
also binds the registered tool and connection reference. The new registrar
performs that registration and replaces the draft ID/digest only after validating
the API response. An explicit authoritative flag enables UI approval only when a
trusted per-user approval URL/client is supplied; the model cannot set this flag
through tool arguments, and it is not itself execution authorization. Production main/hosted factories now reject legacy writes before dependency
setup. Mount the trusted approval composition at `/approved`; the legacy shared
key does not authorize those user endpoints. When mounted, shared-account Calendar routes are removed and hosted startup does
not bootstrap shared Google credentials; #96 must also supply per-user reads.
The existing UI/manual smoke client must migrate to that approval flow before
deployment. Old HTTP/conformance tests
now explicitly use a domain-only test harness, while production bypass tests
exercise the real entrypoints; this is not an autouse security override. Do not mark #97
or launch readiness complete until these integration and evidence gaps are closed.

The API also echoes its authenticated owner in proposal/status/cancellation
responses. The real agent supplies its verified store owner as an assertion and
rejects a mismatched API principal; this assertion is never sent as an acting-user
request field. A shared/misbound delegated credential must not silently become
another user's authority. Follow-up messages restore bounded owned dialogue
from SQLite after agent restart, rather than trusting a client-supplied transcript;
the interface carries only the server-issued conversation reference. Both SQLite
state files enforce owner-only POSIX file permissions. The identity library/session/token lifecycle remains
#96's responsibility.

## Local #97 verification snapshot

This branch integrates MS2 through `37984cd`, including #107 container
packaging, plus #97 changes. These results are local controlled evidence, not remote CI or a
deployment. Publication and remote CI status must be checked against the feature
branch's current Git revision, not inferred from these local test counts.

- `make check`: **1,313 passed, 3 opt-in live tests skipped**; Ruff format/lint,
  mypy, compilation and API/agent/interface imports passed.
- `make conformance`: **54 passed**, scoped to the explicitly documented domain
  harness, not proof of unauthenticated production CRUD availability.
- Both staged/unstaged `git diff --check` passed; no unresolved merge conflicts.
- No dependency/pin changes beyond the merged MS2 base.
- `make container-build` / `make container-check`: **PASS** on pinned local
  OrbStack Docker 29.8.2, linux/amd64, with container networking disabled for
  runtime verification. Actual API/agent/UI startup, template rendering, CSS/JS
  bytes, legacy write 403, non-root UID, synthetic credential recovery and
  shutdown passed. The image uses #107's role launcher and agent/UI smoke check;
  the #97 API smoke asserts the legacy write guard.
- `uv pip check`: **PASS**, 79 installed packages compatible.
- `make infra-check`: **PASS**, Render Blueprint schema validation only; no
  cloud resources created or deployed.
- [Real Hydrogen CLI evaluation](evidence/agent-evals/2026-12-02/README.md):
  **35/35**, seven synthetic scenarios at five attempts each. This does not
  verify the production model adapter.
- [Controlled #96/#97 auth seam check](evidence/security/2026-12-02/auth-seams.md):
  **PASS** with #109 session/connection code, stubbed Google identity and
  controlled providers. This is not stock browser wiring or a merged build.
- [Real Google sign-in and logout](evidence/security/2026-12-02/google-signin.md):
  **PASS** in an isolated local Chrome probe using #109 identity routes. This
  did not exercise the stock UI or approve a write.
- [Signed-in browser approval](evidence/security/2026-12-02/signed-ui-approval.md):
  **PASS** in this integration candidate with real Google sign-in, actual UI,
  scripted agent, and controlled providers. Confirmed exact approval, three
  recorded references, read-only refresh, and session revocation.
- Production integration and model adapter, live provider onboarding and
  deployment: **PENDING LIVE/EXTERNAL VERIFICATION**.

Default/hosted legacy writes now return 403 and the default agent's business
routes require identity composition. This is an intentional security contract
change, not a drop-in deployment of the old write clients/smoke procedure. Real
per-user read/session/provider construction, durable deployment storage and
role-specific launch/health/smoke wiring must be reviewed before deployment.
