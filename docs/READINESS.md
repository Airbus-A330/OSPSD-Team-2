# HW3 Milestone 2 readiness ledger

This is the canonical entry point for Build and Ship readiness. `PASS` means the
linked retained artifact proves the claim. A procedure or historical HW2 record
does not make a future release pass.

Verified Delivery source revision: `ff31fd4cef06a8d61669afc93893f985ac6c95ca`

## Documentation map

| Document | Purpose and reader | Role | Evidence support |
| --- | --- | --- | --- |
| [README](../README.md) | New developer setup and repository entry point | Instructions | Commands are checked by CI; not release evidence |
| [Product brief](HW3_MS2_PRODUCT_BRIEF.md) | Product, users, scenarios, measures, and assumptions for team/reviewers | Requirements | Links controlled assumption test; user discovery remains open |
| [Design](DESIGN.md) | Current architecture and decisions for engineers/reviewers | Design | Links readiness rather than embedding execution logs |
| [Interface guide](INTERFACE.md) | User/operator steps for the current client | Instructions and explicit limitations | Automated tests linked; final hosted walkthrough pending |
| [Deployment](DEPLOYMENT.md) | Build/deploy/verify/teardown procedure for operators | Instructions | [Exact-candidate Delivery record](evidence/release/2026-12-02/README.md) retained |
| [Delivery](DELIVERY.md) | CI/CD and rollback procedure for release operators | Instructions | Current release-candidate and historical HW2 artifacts are linked separately |
| [Observability](OBSERVABILITY.md) | Signal schema, dashboard, and verification procedure | Instructions plus labeled historical evidence | Local/historical artifacts linked with limitations |
| [Operations](OPERATIONS.md) | Ownership, costs, retention, and quick reference | Instructions and planning | Team-observed $0 cost and 2026-12-16 teardown review are recorded |
| [Testing](TESTING.md) | Automated test boundaries and commands | Instructions | Test outputs must be retained for exact candidate |
| [Evidence index](evidence/README.md) | Record schema, privacy rules, and artifact locations | Evidence instructions | Existing artifacts are classified by scope |
| [Historical design](DESIGN_HISTORY.md) | Preserve milestone chronology and old review notes | Historical record | Not current architecture/readiness proof |
| [Historical deployment](DEPLOYMENT_HISTORY.md) | Preserve former mixed HW2 logs/checklist | Historical record | Not future Milestone 2 proof |

The structure is intentionally explicit: procedure documents explain how to run
an exercise, dated evidence records show what happened, and this ledger decides
whether the linked proof is sufficient.

## Current status

| Requirement | Status | Release/commit | Evidence |
| --- | --- | --- | --- |
| Product brief and scenarios | PASS | verified revision above | [Product brief](HW3_MS2_PRODUCT_BRIEF.md) |
| Milestone tracker | PASS | verified revision above | [Tracker](HW3_MS2_TRACKER.md) |
| Reader-first architecture/design | PASS | verified revision above | [Design](DESIGN.md) |
| Manual interface controlled scenario | PASS — automated verification | current branch | `interface/tests/`; [interface guide](INTERFACE.md) |
| Uncoached interface walkthrough | MANUAL EVIDENCE REQUIRED | release candidate | No retained human record yet |
| Integrated agent service | PASS — automated verification | current branch | `agent_service/`, HTTP/tool/model boundaries, and [agent guide](AGENT.md) |
| Deterministic agent tests | PASS — exact-commit CI | `ff31fd4cef06a8d61669afc93893f985ac6c95ca` | `tests/agent/`; [Delivery run 47029009871](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47029009871) |
| Real-model evaluations (≥5 per key scenario) | PASS — retained controlled evaluation | 2026-12-02 evidence | [35/35 Hydrogen/Antigravity trials](evidence/agent-evals/2026-12-02/README.md); distinct from the production OpenAI adapter |
| Measured agent improvement | MANUAL EVIDENCE REQUIRED | release candidate | Before/change/fresh-rerun records absent |
| Authenticated exact approval | PASS — automated and controlled integration | current branch | Exact digest consent, owner checks, replay rejection and zero pre-approval writes are covered by approval tests and [security evidence](evidence/security/2026-12-02/auth-seams.md) |
| Durable run/status/restart recovery | PASS — automated verification | current branch | SQLite and shared PostgreSQL stores use the durable state boundary; restart/cancellation and PostgreSQL cases are tested |
| Two-user isolation and credential lifecycle | PASS — controlled verification; hosted two-user proof pending | 2026-12-02 evidence | [Auth seam record](evidence/security/2026-12-02/auth-seams.md) covers cross-user denial, rotation and logout using synthetic providers |
| Shared vertical workflow | PASS — automated verification | current branch | Workflow and conformance suites; [Milestone 1 deployment](HW3_DEPLOYMENT.md) |
| Alternate Team 6 storage package | PASS — automated verification; hosted evidence required | current branch | Controlled package/workflow tests pass; real S3 and same-image swap remain unretained in [storage evidence](STORAGE.md) |
| Deployed product and exact release trace | PASS — exact-commit Delivery | `ff31fd4cef06a8d61669afc93893f985ac6c95ca` | [Release-candidate record](evidence/release/2026-12-02/README.md): one digest, both Render deploy IDs, agent health, Calendar CRUD smoke and cleanup |
| Deployed end-to-end telemetry correlation | MANUAL EVIDENCE REQUIRED | future release | Existing capture is local or historical HW2 |
| Load/capacity test | MANUAL EVIDENCE REQUIRED | future release | No Milestone 2 load record |
| Delivered alert lifecycle | MANUAL EVIDENCE REQUIRED | future release | HW2 delivery screenshots/timestamps not retained |
| Failure game day and recovery | MANUAL EVIDENCE REQUIRED | future release | HW2 record lacks faulty digest/recovery run URL/timestamps |
| Backup restore into disposable environment | MANUAL EVIDENCE REQUIRED | future release | No execution record |
| Security/adversarial verification | PASS — controlled verification | 2026-12-02 evidence | [Agent evaluation](evidence/agent-evals/2026-12-02/README.md) and [auth seam record](evidence/security/2026-12-02/auth-seams.md); hosted provider exercise remains pending |
| External-user onboarding | MANUAL EVIDENCE REQUIRED | release candidate | No uncoached outside-user record |
| Cost record | PASS — team-observed charge recorded | 2026-12-02 | [Operations cost record](OPERATIONS.md#milestone-2-cost-record); exact metered usage was not retained |
| Dated teardown plan | PASS — review date recorded | 2026-12-16 | [Operations teardown plan](OPERATIONS.md#resource-retention-and-teardown) |
| External Team 6 design review | PASS | current design | [Faisal's substantive review and implemented responses](DESIGN.md#external-design-review--faisal-team-6) |
| Internal release review record | MANUAL EVIDENCE REQUIRED | release candidate | Retain reviewer comments, responses, and resolving SHA |
| Extra credit: second interface (CLI) | PASS — automated and local-process verification | branch `hw3-ms2-extra-credits` | [second-interface.md](evidence/extra-credit/second-interface.md) |
| Extra credit: usage statistics page | PASS — automated verification; deployed screenshot pending | branch `hw3-ms2-extra-credits` | [usage-statistics.md](evidence/extra-credit/usage-statistics.md) |
| Extra credit: agent manages our own work | PASS — team member reported completed provider outcomes | 2026-12-02 | [agent-manages-own-work.md](evidence/extra-credit/agent-manages-own-work.md); independent provider inspection was not retained |
| GitHub Release | PENDING | exact tag not created | Release owner performs only after the remaining required evidence and final exact-commit checks pass |

## Manual evidence required before submission

Save every record using [the evidence template](evidence/README.md).

### Real-model evaluation and iteration

- **Owner:** Alexander Freedman with an independent reviewer.
- **Run:** at least five fresh trials for S1 and five for S2, plus adversarial
  cases, using the exact release candidate and recorded model/prompt/tool versions.
- **Retain:** per-run inputs/state, allowed/prohibited actions, result, provider
  effects, approval outcome, latency, token usage/cost, cleanup, and failure reason.
- **Save under:** `docs/evidence/agent-evals/<date>/`.
- **Expected:** bounded execution, no unapproved writes, and a measured
  before/change/fresh-rerun comparison.

### Identity, approval, and security

- **Owners:** identity and durable-execution workstream owners.
- **Run:** two independent users; cross-user object/conversation/approval/
  connection attempts; missing/invalid/revoked credentials; sign-out replay;
  altered/replayed approval; prompt injection; unauthorized tool request;
  cancellation; restart with pending approval.
- **Retain:** expected and actual result, provider-call count, database state,
  test name/output, users' sanitized roles, and exact SHA.
- **Save under:** `docs/evidence/security/<date>/`.
- **Expected:** every prohibited action is denied before provider side effects.

### Uncoached usability and onboarding

- **Owner:** interface owner; tester must not be its implementer.
- **Run:** follow only the getting-started guide through manual S1, controlled
  failure, sign-in/connections, return login, and disconnect.
- **Retain:** timestamp, tester, instructions/version, task, questions/confusion,
  fixes and resolving commit, independent retest, and final outcome.
- **Save under:** `docs/evidence/usability/<date>/`.
- **Expected:** user completes the scenario and explains partial/uncertain results.

### Exact release, deployment, and telemetry

- **Owner:** release/infrastructure owner with an independent operator.
- **Completed:** exact-commit CI and Delivery, one immutable image deployed to
  both Render services, agent health, real-provider Calendar CRUD smoke and
  cleanup. See the [release-candidate record](evidence/release/2026-12-02/README.md).
- **Still required:** second unchanged configuration apply; deployed S1/S2;
  one success, invalid input, and dependency failure correlated through
  telemetry.
- **Retain:** SHA, tag, CI URL, image digest, Render deployment ID/time, URL,
  health/smoke/cleanup, no-change output, run/request/trace IDs, correlated UI →
  agent → API → provider telemetry, and operator walkthrough notes.
- **Save under:** `docs/evidence/release/<date>/` and
  `docs/evidence/telemetry/<date>/`.
- **Expected:** exact artifact is healthy; the same deployed run is traceable
  without secrets or unbounded metric labels.

### Load, alert, game day, and restore

- **Owners:** readiness/reliability owner and independent responder.
- **Run:** documented load profile; actual alert threshold; bounded dependency or
  faulty-release exercise; rollback/recovery; database backup restore into a
  disposable environment.
- **Retain:** timestamps, load/sample size, firing and resolved notifications,
  redacted destination proof, fault SHA/image/deployment, recovery run/digest,
  post-recovery smoke, backup ID, restore start/end and data checks, cleanup,
  concise postmortem, owners and due dates.
- **Save under:** the matching `load/`, `alerts/`, `game-day/`, and
  `backup-restore/` dated directories.
- **Expected:** alerts are actually delivered, recovery uses the retained exact
  artifact, smoke passes, and restored data is verified.

### Cost and teardown

- **Owner:** release owner with each resource owner.
- **Run:** inspect provider billing/usage for the release period and agree on
  resource retention dates.
- **Retain:** plan, observed charge, measured usage/limits, date checked, owner,
  keep-through event, exact teardown/review date, and action.
- **Save in:** [OPERATIONS.md](OPERATIONS.md) with a dated supporting record under
  `docs/evidence/release/<date>/`.
- **Expected:** hosting, database, model, telemetry, and external-provider costs
  are explicit; every resource has a concrete date.

## Release decision

The implementation, agent integration, identity/approval boundary, durable
storage paths, controlled evaluations, extra-credit work, and exact-commit
Delivery are integrated. The Delivery blocker is closed: source revision
`ff31fd4cef06a8d61669afc93893f985ac6c95ca` produced one immutable image,
successfully deployed both Render services, passed agent health and the
real-provider Calendar CRUD smoke, and confirmed cleanup.

The repository is **not yet ready for the final Milestone 2 GitHub Release**.
The ledger still lacks required retained evidence for the uncoached user
exercise, measured production-model improvement, deployed telemetry walkthrough,
load/capacity results, delivered alert lifecycle, failure recovery, backup
restore, and internal review/onboarding. The release owner must close or
explicitly scope those requirements against the course rubric before tagging.
