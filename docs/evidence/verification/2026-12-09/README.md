# HW3 final closure assessment

December 9, 2026 · Team 2 · Calendar vertical · Kickoff Handoff

The [archived MS2 ledger](../../../READINESS_HISTORY.md) preserves the historical v0.3.0 assessment. The [current readiness record](../../../READINESS.md) summarizes the pilot decision. The category mapping below uses the supplied *HW3 Grading Rubric Fall ’26*, pages 1–4, and the supplied assignment instructions. The rubric PDF provides the category overview. Detailed scoring tabs were unavailable.

## Release and deployment identity

The [v0.4.0 release](https://github.com/Airbus-A330/OSPSD-Team-2/releases/tag/v0.4.0) records the final commit and matching Delivery. The previous application deployment at `b9d3d43c3a0a1b9d1cfa436ef79df2d03ff72afe` passed [Delivery 48406095306](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48406095306). The [sanitized archive](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48406095306/artifacts/16336373147) confirmed both Render deployments used `sha256:ada1e68fa4ee60c87ead024228916ff867cba5434c09683ec80f2020ce9040c8`. Web/API deployment `dep-dccs93d6e07s73fnngig` passed real Calendar CRUD and cleanup. Agent deployment `dep-dccs8qqfngtc73fa8pqg` passed health.

## Automated verification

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

During final documentation reconciliation, the same formatting, linting, typing, compilation, and import checks passed. The rerun produced 1,478 passing regression tests and the same three opt-in live skips in 56.11 seconds, plus 76 passing conformance tests in 2.57 seconds.

## Functional and security verification

- [Independent hosted walkthroughs](../2026-12-08/README.md) verified the three provider outputs and recorded approval and duplicate-prevention observations. The same evidence separates local Google sign-in and logout from hosted identity.
- The hosted home page, `/healthz`, and `/readyz` returned HTTP 200 on December 9. The hosted picker returned HTTP 401 for a signed-out browser. The [signed-in hosting test](../../../../tests/test_hosting.py) passed with controlled provider dependencies. The [destination API tests](../../../../tests/integration/test_destination_names.py) cover ownership and lookup.
- [Controlled security results](../../security/2026-12-02/auth-seams.md) and [owner-isolation integration tests](../../../../tests/integration/test_owned_approval_flow.py) verify account boundaries, connection revision, exact approval, and replay denial. [Approval-store tests](../../../../tests/test_approvals.py) cover cancellation and restart.
- Five repetitions of both first-send recovery tests passed. Controlled loss of a response produces actionable feedback and disables approval until status is reconciled. The approval tests independently prove that execution needs authorization and that attempts cannot replay a completed action.
- [PR #141](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141) corrected the order and retention of conversation turns. The team reproduced the repeated year question before the change, then verified the deployed reply retained previous details. [Real-model evidence](../../agent-evals/2026-12-02/README.md) records 35 trials across the seven controlled scenarios. The hosted clarification retest and deterministic regression support the change. A measured before-and-after model evaluation with fresh wording was not retained.

## Operational exercises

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
| [#120 Trello picker and chat reload](https://github.com/Airbus-A330/OSPSD-Team-2/issues/120) | **Fixed.** Named discovery and inline chat in [#133](https://github.com/Airbus-A330/OSPSD-Team-2/pull/133), with hosted forwarding in [#145](https://github.com/Airbus-A330/OSPSD-Team-2/pull/145). Signed-in and signed-out regressions passed. |
| [#123 Calendar package](https://github.com/Airbus-A330/OSPSD-Team-2/issues/123) | **Fixed.** [#131](https://github.com/Airbus-A330/OSPSD-Team-2/pull/131) publishes the standalone package, which CI installs as a Git consumer. |
| [#124 Personal Google account](https://github.com/Airbus-A330/OSPSD-Team-2/issues/124) | **Planned.** The NYU-only barrier changed and Google displayed the unverified-app screen. Complete the consent and write/read-back exercise with an enrolled personal test account. |
| [#125 Unusable clarification response](https://github.com/Airbus-A330/OSPSD-Team-2/issues/125) | **Fixed** for retention of clarification details through [#130](https://github.com/Airbus-A330/OSPSD-Team-2/pull/130) and [#141](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141). The reporter verified a successful retry with approval. **Planned** for intermittent unusable responses. |
| [#126 Conversation history and edits](https://github.com/Airbus-A330/OSPSD-Team-2/issues/126) | **Fixed.** [#132](https://github.com/Airbus-A330/OSPSD-Team-2/pull/132) and [#136](https://github.com/Airbus-A330/OSPSD-Team-2/pull/136) add retained history and exact proposal revisions, with controlled tests. |
| [#127 First-run polish](https://github.com/Airbus-A330/OSPSD-Team-2/issues/127) | **Fixed.** [#135](https://github.com/Airbus-A330/OSPSD-Team-2/pull/135) addresses sign-in presentation, Dropbox return, and kickoff naming with application and CI coverage. |
| [#128 Time-only proposal revisions](https://github.com/Airbus-A330/OSPSD-Team-2/issues/128) | **Fixed** through the edit path in [#136](https://github.com/Airbus-A330/OSPSD-Team-2/pull/136) and verified in controlled tests. The reporter's earlier hosted run verified three outputs after repeating the complete request. |
| [#129 Setup and approval details](https://github.com/Airbus-A330/OSPSD-Team-2/issues/129) | **Fixed** in [#134](https://github.com/Airbus-A330/OSPSD-Team-2/pull/134), with controlled interface coverage. |
| [#137 Year-only reply and first send](https://github.com/Airbus-A330/OSPSD-Team-2/issues/137) | **Fixed** for year-only clarification in [#141](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141), with a hosted retest. **Planned** for the intermittent hosted first-send symptom. |
| [#143 Uncertain Trello step](https://github.com/Airbus-A330/OSPSD-Team-2/issues/143) | **Fixed** for the picker route in [#145](https://github.com/Airbus-A330/OSPSD-Team-2/pull/145), with hosted-role regression coverage. **Planned** for the specific uncertain write, which needs a signed-in disposable-board retest and provider read-back. |
| [#144 Setup and first-send UX](https://github.com/Airbus-A330/OSPSD-Team-2/issues/144) | **Fixed** for the picker route and year-only context retention. **Planned** for intermittent unusable responses, overlong clarification, and storage-choice, navigation, and refresh confusion. |

## Assignment evidence mapping

Milestone 1 verification includes a deployed swap and a controlled failure (instructions pp. 7–8). Agent evaluation calls for at least five real-model runs per key scenario and a measured iteration with fresh cases (pp. 22–23). Authentication and readiness call for a full outside-user walkthrough, a representative workload, alert delivery and clearance, release recovery, and backup restoration (pp. 29, 32–39). Earlier evidence is reusable where the scope matches. MS3 launch, feedback, traction, retrospective, and live demo are covered on pp. 48–49.

| Category | Implementation and verification | Status |
| --- | --- | --- |
| 1. Compose the three services through shared contracts | [Design](../../../DESIGN.md), [MS1 deployment](../../../HW3_DEPLOYMENT.md), and [hosted outcomes](../2026-12-08/README.md) cover imported contracts and Calendar, Storage, and Issue Tracker outputs. | Verified complete within documented scope |
| 2. Failure behavior and implementation replacement | [Workflow tests](../../../../tests/test_project_kickoff_workflow.py) cover partial success and no automatic retry. [Storage guide](../../../STORAGE.md) documents both selectors. A complete hosted alternate-storage run and cleanup require an authorized Team 6 bucket. | Verified complete within controlled scope |
| 3. Composition design | [Design](../../../DESIGN.md) documents boundaries, workflow, decisions, and evidence. [Design history](../../../DESIGN_HISTORY.md) retains earlier decisions. | Historical evidence retained |
| 4. Deploy and hand off | [Deployment guide](../../../HW3_DEPLOYMENT.md), hosted walkthroughs, immutable-image pipeline, and passed Calendar smoke for the published revision. | Verified complete within documented scope |
| 5. Product definition and plan | [Product brief](../../../HW3_MS2_PRODUCT_BRIEF.md) specifies audience, scenarios, success criteria, risk, and plan. | Verified complete |
| 6. Usable client | [Interface guide](../../../INTERFACE.md), controlled Manual Kickoff, and independent Assistant walkthroughs establish usable paths. A current uncoached manual recovery walkthrough remains unrecorded. | Verified complete within documented scope |
| 7. Agent behavior and execution | [Agent design](../../../AGENT.md), controlled authoritative approval, and hosted writes after review. | Verified complete within documented scope |
| 8. Real-model tests and measured improvement | [35 real-model trials](../../agent-evals/2026-12-02/README.md), controlled regressions, and a qualitative hosted clarification before/after. A measured rerun with fresh cases is not retained. | Repeated trials verified; measured iteration evidence limited |
| 9. Identity, isolation, and containment | [Controlled security](../../security/2026-12-02/auth-seams.md), [local real Google sign-in and logout](../../security/2026-12-02/google-signin.md), and the automated replay, isolation, and cancellation tests. A two-account hosted credential lifecycle exercise requires authorized accounts and disposable targets. | Verified complete within controlled scope |
| 10. Operational readiness | CI, Delivery, bounded workload, controlled SQLite restore, and historical alert/recovery are retained. Hosted correlated traces, production-like load, and PostgreSQL backup restore require authorized infrastructure or a disposable database environment. | Verified complete within documented scope |
| 11. Engineering judgment | [Design](../../../DESIGN.md), [decisions](../../../DECISIONS.md), and peer review document exact approval, provider boundaries, and tradeoffs. | Verified complete within documented scope |
| 12. Launch and peer use | [Launch announcement](https://nyu-cwf8604.slack.com/archives/C0C13TUUZJ5/p1796517794053969), peer walkthroughs, and the [launch report](../../../HW3_MS3_TRACTION_REPORT.md). | Verified complete within documented scope |
| 13. Respond to feedback and release | Issue dispositions above, reviewed fixes, [Final Submission PR](https://github.com/Airbus-A330/OSPSD-Team-2/pull/142), and the [v0.4.0 release record](https://github.com/Airbus-A330/OSPSD-Team-2/releases/tag/v0.4.0). | Dispositions and release linked |
| 14. Traction and retrospective | [Traction](../../../HW3_MS3_TRACTION_REPORT.md), [retrospective](../../../HW3_MS3_RETROSPECTIVE.md), and [Team 6 interview](../../launch-week/team-6-interview.md) distinguish launch counts, qualitative discovery, and later observations. Scenario rates and return visits remain unmeasured. | Verified complete within measured scope |
| 15. Demo Day | [Three-minute plan](../../../HW3_MS3_DEMO_DAY.md) and the [replacement recording](../../demo-day/README.md). | Ready for live demonstration; event outcome separate |

## Pursued extensions

| Extension | Evidence and boundary |
| --- | --- |
| A second interface | [CLI evidence](../../extra-credit/second-interface.md) includes a historical local-process smoke and controlled authenticated flow through the same backend. Current CLI tests are included in the regression suite. |
| Your agent manages your own work | [Nicolas’s December 2 record](../../extra-credit/agent-manages-own-work.md) describes real team work and the manual intervention needed. |
| Usage statistics page | [Hosted aggregate capture](../../launch-week/product-usage-post-close.json) and [metric definitions](../../extra-credit/usage-statistics.md). The live presentation is event evidence. |
| Unit economics | [Cost model, price hypothesis, and dominant cost decision](../../../HW3_MS3_UNIT_ECONOMICS.md). Presentation is event evidence. |

## Operating constraints

| Scope | Impact, mitigation, and ownership |
| --- | --- |
| Personal account onboarding | Calendar consent can block kickoff before any write. Use an eligible Google account enrolled when required. Dorien owns a consent, write/read-back, and disconnect retest when an authorized personal account is available. Prior independent completions do not establish the return-and-disconnect portion of the outside-user exercise. |
| Trello write uncertainty and alternate storage | Refresh the recorded outcome and inspect the exact target before issuing another write. The controlled Teams 3/6 selection works. Maksym and Leon own a disposable hosted Trello and alternate-storage walkthrough with direct provider read-back and cleanup when access is available. |
| Intermittent first send | The user may need to reconcile the run before submitting again. Alexander owns follow-up diagnosis on the next reproducible hosted case, with sanitized timing and run evidence. |
| Capacity and recovery | The controlled picker load and SQLite approval restore establish a local baseline. Leon and Nicolas own a representative agent-workload measurement and a disposable PostgreSQL restore before any expansion that relies on those capacity or recovery claims. Existing [alert and recovery evidence](../../../reliability/game-day.md) applies to the Calendar failure exercised. |
