# HW3 final closure assessment

December 9, 2026 · Team 2 · Calendar vertical · Kickoff Handoff

The [MS2 readiness ledger](../../../READINESS.md) preserves the evidence available at its deadline and release revision `2265f9de57b40047acf0568b2424a5abc750a270`. This assessment covers MS3. The [assignment category coverage](#assignment-category-coverage) follows the supplied closure brief. It does not assign a numerical grade.

## Deployment and hosted verification

- The published branch revision `cff254f45de97f901ca4255aa5130596c1bdae97` passed all four CI gates and [Delivery run 48403467007](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48403467007). GitHub shows a tested image published by digest, agent health, real Google Calendar CRUD and cleanup, and a [retained Delivery archive](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48403467007/artifacts/16333841932). The archive download requires authenticated GitHub access. The digest and Render deployment IDs were not independently read from its contents.
- On December 9, the hosted home page, `/healthz`, and `/readyz` returned HTTP 200. A signed-out browser session received HTTP 401 from the hosted Trello boards route after visiting the home page. The controlled signed-in regression verifies successful board and list lookup. [Hosting tests](../../../../tests/test_hosting.py) · [Destination ownership and provider-boundary tests](../../../../tests/integration/test_destination_names.py)
- [December 8 verification](../2026-12-08/README.md) records independent hosted three-provider outcomes, a team-reported year-only clarification retest, local Google identity testing, controlled duplicate prevention, and real-model evaluation. Delivery's real Calendar smoke covers Calendar. The three-provider workflow has separate walkthrough evidence.
- Local closure changes require their own exact-revision CI and Delivery before attributing the public deployment to the final tag target.

## Local checks and security

The tested dependency revision is `d8f8391`. On Windows, Python 3.12.14 and uv 0.13.12 completed the following checks with exit code 0:

| Command | Result |
| --- | --- |
| `uv sync --locked` | Patched lock installed. |
| `uv run --locked ruff format --check .`, `uv run --locked ruff check .`, `uv run --locked mypy .` | Passed. Ruff checked 155 files for formatting and mypy checked 155 source files. |
| `uv run --locked python -m pytest -q -rs` | 1,478 passed and 3 skipped in 47.69 s. The skipped tests require opt-in live Trello, Google Calendar, and storage credentials. Five deprecation warnings were reported. |
| `uv run --locked python -m pytest -q tests/integration/test_shared_conformance.py` | 76 passed in 2.68 s. |
| Five runs of the [inline composer](../../../../interface/tests/test_destination_picker.py) and [lost-decision recovery](../../../../interface/tests/test_web.py) cases | 10 case executions passed. Controlled timeouts produce sanitized recovery feedback and disable approval until status is reconciled. The exercise does not reproduce the intermittent hosted incident. |
| `uv run --locked python -m compileall -q app agent_service interface` and `uv run --locked python -c "import app.main, agent_service.main, interface.web"` | All service entrypoints compiled and imported. |
| `uv audit --locked --no-dev --python-platform linux`, then `uv audit --locked` | No known advisories reported among 74 Linux runtime packages and 84 packages in the full local audit. |

The initial Linux runtime audit returned exit code 1 with 11 advisories across certifi, OAuthLib, pyasn1, and Starlette. The security commit updates those packages and advances the direct FastAPI pin to allow the patched Starlette version. The product contract and provider package revisions are unchanged. Local Docker and PostgreSQL CI jobs were unavailable on this workstation, so the public run above remains the evidence for those gates on the previously published revision.

## Controlled operational exercises

Reproduce on Windows with locked dependencies:

```powershell
Get-Content -Raw -Encoding utf8 docs/evidence/verification/2026-12-09/closure-probe.py.txt | uv run --locked python -
```

[Retained probe source](closure-probe.py.txt). The December 9 rerun on the patched dependencies exited 0 on Windows with Python 3.12.14 and uv 0.13.12.

| Exercise | Evidence and scope |
| --- | --- |
| Bounded picker workload | 21:07:37.377–21:07:37.932 UTC. Four concurrent in-process clients made 200 read-only requests to the hosted ASGI app with a controlled account. All returned HTTP 200. Observed 360.3 requests/s, median 6.18 ms, p95 11.29 ms, maximum 18.1 ms. CPU and memory were outside the sample. Use these values as a routing baseline only. Render, network latency, OAuth, model calls, and provider calls need separate measurement. |
| Backup and restore | 21:07:37.317–21:07:37.351 UTC. Python's SQLite backup API copied a disposable source into a separate database. Integrity check passed, two approval rows survived, and the application store read the pending state and confirmed outcome. It refused both a pending unapproved claim and replay of a completed claim. No external providers were used. Production uses PostgreSQL and requires a separate PostgreSQL restore exercise. |
| Recovery and alerting | The [HW2 game day](../../../reliability/game-day.md), [alerting record](../../../reliability/alerting.md), and [postmortem](../../../reliability/postmortem.md) retain the reported fault detection, delivered firing and resolved notifications, recovery, and follow-up. Exact delivered-message artifacts and a comparable MS3 incident exercise are unavailable. |
| Telemetry | The [launch Calendar export](../../launch-week/calendar-requests.csv) supports operation-level monitoring. The [local telemetry record](../../telemetry-local/README.md) shows controlled correlation. A single hosted trace connecting an interface request, agent, approval, API, and all three providers was not retained. |
| Cost and teardown | The [unit economics](../../../HW3_MS3_UNIT_ECONOMICS.md) separates observed pilot charges from estimates. Launch-week invoices and token metering are unavailable. [Operations](../../../OPERATIONS.md#resource-retention-and-teardown) names owners and records the December 16 retention review after grading. |

## Peer-feedback dispositions

The GitHub issues may be closed administratively. The scopes below reflect what the implementation and evidence establish.

| Feedback | Disposition and verification |
| --- | --- |
| [#120 Trello picker and chat reload](https://github.com/Airbus-A330/OSPSD-Team-2/issues/120) | Fixed in the application. Named destination discovery and inline chat landed in [#133](https://github.com/Airbus-A330/OSPSD-Team-2/pull/133), and the hosted forwarding fix landed in [#145](https://github.com/Airbus-A330/OSPSD-Team-2/pull/145). Controlled signed-in and signed-out regressions passed. |
| [#123 Calendar package](https://github.com/Airbus-A330/OSPSD-Team-2/issues/123) | Implemented in [#131](https://github.com/Airbus-A330/OSPSD-Team-2/pull/131). CI installs the standalone package as a Git consumer. |
| [#124 Personal Google account](https://github.com/Airbus-A330/OSPSD-Team-2/issues/124) | Partial. The team reached Google's unverified-app screen after removing the NYU-only barrier. Full consent, an event write, provider read-back, and cleanup need an authorized personal account and valid OAuth publishing or test-user configuration. |
| [#125 Unusable clarification response](https://github.com/Airbus-A330/OSPSD-Team-2/issues/125) | Follow-up context improved in [#130](https://github.com/Airbus-A330/OSPSD-Team-2/pull/130) and [#141](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141). The reporter documented a successful retry with no writes before approval. The generic intermittent model failure remains a separate symptom. |
| [#126 Conversation history and edits](https://github.com/Airbus-A330/OSPSD-Team-2/issues/126) | Implemented through [#132](https://github.com/Airbus-A330/OSPSD-Team-2/pull/132) and [#136](https://github.com/Airbus-A330/OSPSD-Team-2/pull/136). Controlled interface and approval tests exercise history and revisions. |
| [#127 First-run polish](https://github.com/Airbus-A330/OSPSD-Team-2/issues/127) | Implemented in [#135](https://github.com/Airbus-A330/OSPSD-Team-2/pull/135). Sign-in presentation, Dropbox return, and kickoff naming have application and CI coverage. |
| [#128 Time-only proposal revisions](https://github.com/Airbus-A330/OSPSD-Team-2/issues/128) | The workspace supports a pending proposal edit through [#136](https://github.com/Airbus-A330/OSPSD-Team-2/pull/136). The original reporter verified three outputs without duplicates after repeating the full request. That observation predates verification of the new edit UI. |
| [#129 Setup and approval details](https://github.com/Airbus-A330/OSPSD-Team-2/issues/129) | Implemented in [#134](https://github.com/Airbus-A330/OSPSD-Team-2/pull/134) with controlled interface coverage. |
| [#137 Year-only reply and first send](https://github.com/Airbus-A330/OSPSD-Team-2/issues/137) | [#141](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141) fixed and retested the year-only reply. Local timeout coverage proves safe error rendering. The intermittent hosted first-send error has no confirmed cause or fix. |
| [#143 Uncertain Trello step](https://github.com/Airbus-A330/OSPSD-Team-2/issues/143) | [#145](https://github.com/Airbus-A330/OSPSD-Team-2/pull/145) fixed the picker route and was [reviewed before merge](https://github.com/Airbus-A330/OSPSD-Team-2/pull/145#pullrequestreview-6255316082). A hosted signed-in retest with a disposable board and a full kickoff is needed to resolve the reported write outcome. |
| [#144 Setup and First Send UX](https://github.com/Airbus-A330/OSPSD-Team-2/issues/144) | Picker routing fixed and clarification context improved. The intermittent unusable response and the reported storage-choice, navigation, and refresh confusion remain follow-up items. The route fix leaves those behaviors unchanged. |

## Assignment category coverage

| Category | Implementation and verification | Status |
| --- | --- | --- |
| 1. Compose the three services through shared contracts | [Design](../../../DESIGN.md), [MS1 deployment](../../../HW3_DEPLOYMENT.md), and [hosted outcomes](../2026-12-08/README.md) cover imported contracts and Calendar, Storage, and Issue Tracker outputs. | Verified complete within documented scope |
| 2. Failure behavior and implementation replacement | [Workflow tests](../../../../tests/test_project_kickoff_workflow.py) cover partial success and no automatic retry. [Storage guide](../../../STORAGE.md) documents both selectors. A complete hosted alternate-storage run and cleanup require an authorized Team 6 bucket. | Verified complete within controlled scope |
| 3. Composition design | [Design](../../../DESIGN.md) documents boundaries, workflow, decisions, and evidence. [Design history](../../../DESIGN_HISTORY.md) retains earlier decisions. | Historical evidence retained |
| 4. Deploy and hand off | [Deployment guide](../../../HW3_DEPLOYMENT.md), hosted walkthroughs, immutable-image pipeline, and passed Calendar smoke for the published revision. | Verified complete within documented scope |
| 5. Product definition and plan | [Product brief](../../../HW3_MS2_PRODUCT_BRIEF.md) specifies audience, scenarios, success criteria, risk, and plan. | Verified complete |
| 6. Usable client | [Interface guide](../../../INTERFACE.md), controlled Manual Kickoff, and independent Assistant walkthroughs establish usable paths. A current uncoached manual recovery walkthrough remains unrecorded. | Verified complete within documented scope |
| 7. Agent behavior and execution | [Agent design](../../../AGENT.md), controlled authoritative approval, and hosted writes after review. | Verified complete within documented scope |
| 8. Real-model tests and measured improvement | [35 real-model trials](../../agent-evals/2026-12-02/README.md), controlled regressions, and a qualitative hosted before/after. A measured fresh production-model rerun needs an authorized model budget. | Historical evidence retained |
| 9. Identity, isolation, and containment | [Controlled security](../../security/2026-12-02/auth-seams.md), [local real Google sign-in and logout](../../security/2026-12-02/google-signin.md), and the automated replay, isolation, and cancellation tests. A two-account hosted credential lifecycle exercise requires authorized accounts and disposable targets. | Verified complete within controlled scope |
| 10. Operational readiness | CI, Delivery, bounded workload, controlled SQLite restore, and historical alert/recovery are retained. Hosted correlated traces, production-like load, and PostgreSQL backup restore require authorized infrastructure or a disposable database environment. | Verified complete within documented scope |
| 11. Engineering judgment | [Design](../../../DESIGN.md), [decisions](../../../DECISIONS.md), and peer review document exact approval, provider boundaries, and tradeoffs. | Verified complete within documented scope |
| 12. Launch and peer use | [Launch announcement](https://nyu-cwf8604.slack.com/archives/C0C13TUUZJ5/p1796517794053969), peer walkthroughs, and the [launch report](../../../HW3_MS3_TRACTION_REPORT.md). | Verified complete within documented scope |
| 13. Respond to feedback and release | Issue dispositions above, reviewed fixes, and [Final Submission PR](https://github.com/Airbus-A330/OSPSD-Team-2/pull/142). Exact-revision remote verification is required after pushing the closure commits. | Verified complete within documented scope |
| 14. Traction and retrospective | [Traction](../../../HW3_MS3_TRACTION_REPORT.md), [retrospective](../../../HW3_MS3_RETROSPECTIVE.md), and [Team 6 interview](../../launch-week/team-6-interview.md) distinguish launch counts, qualitative discovery, and later observations. Scenario rates and return visits remain unmeasured. | Verified complete within measured scope |
| 15. Demo Day | [Three-minute plan](../../../HW3_MS3_DEMO_DAY.md) and the [replacement recording](../../demo-day/README.md). | Ready for live demonstration; event outcome separate |

## Pursued extensions

| Extension | Evidence and boundary |
| --- | --- |
| A second interface | [CLI evidence](../../extra-credit/second-interface.md) includes a historical local-process smoke and controlled authenticated flow through the same backend. Current CLI tests are included in the regression suite. |
| Your agent manages your own work | [Nicolas’s December 2 record](../../extra-credit/agent-manages-own-work.md) describes real team work and the manual intervention needed. |
| Usage statistics page | [Hosted aggregate capture](../../launch-week/product-usage-post-close.json) and [metric definitions](../../extra-credit/usage-statistics.md). The live presentation is event evidence. |
| Unit economics | [Cost model, price hypothesis, and dominant cost decision](../../../HW3_MS3_UNIT_ECONOMICS.md). Presentation is event evidence. |
| Automated deployment gates | [Delivery](../../../DELIVERY.md) and the published run verify image checks, agent health, and real Calendar CRUD and cleanup. They do not establish an automated three-provider product scenario or a faulty MS3 release caught by that gate. |
| Blameless postmortem | [Historical HW2 exercise](../../../reliability/postmortem.md). No separate HW3 incident or bonus is claimed from that record. |
