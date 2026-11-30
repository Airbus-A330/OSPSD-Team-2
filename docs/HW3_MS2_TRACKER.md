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
| [#95 Agent service](https://github.com/Airbus-A330/OSPSD-Team-2/issues/95) | Alexander Freedman | S1, S2 | Open; [PR #99](https://github.com/Airbus-A330/OSPSD-Team-2/pull/99) | #93 scenarios; #96 verified identity context; #97 durable state and execution. Scripted model and controlled API support independent work. Live evaluation requires credentials. | Proposes S1, answers S2 from owned status, obeys budgets/cancellation, and records at least five real-model trials per scenario plus adversarial and before/after evidence. |
| [#96 Identity and connections](https://github.com/Airbus-A330/OSPSD-Team-2/issues/96) | Dorien Zhang | S1, S2; isolation | Open; implementation status unconfirmed | Real account registration and provider consent/scopes gate live verification. Coordinate identity and connection ownership with #94, #95 and #97. | Two independently authenticated accounts with separate connections cannot access each other's resources or run data. |
| [#97 Durable execution](https://github.com/Airbus-A330/OSPSD-Team-2/issues/97) | Maksym Yemelianenko | S1, S2; approval, cancellation and replay protection | In progress: durable approval API, kickoff dispatcher, per-step cancellation/progress and execution budgets tested with controlled providers; real auth, agent/run integration and production bypass protection pending | Coordinate immutable action artifacts with #95 and verified identity with #96. Controlled identities and providers support independent tests. | Prove restart recovery, exact approval, atomic execution claim, zero replay, cancellation and preserved per-step outcomes. |
| [#98 Readiness and release](https://github.com/Airbus-A330/OSPSD-Team-2/issues/98) | Xingjian “Leon” Liu | S1, S2; launch readiness | Open; release evidence pending | Integrated #94–#97, live credentials, exact-commit CI, operational evidence and external review. | Record release/deployment traceability, scenario smoke tests, alert delivery and dependency-failure rehearsal with owned follow-ups. |

Build one thin S1 path through the interface, agent, identity, execution
and deployment before expanding coverage. Add S2 using the same durable
outcomes. Treat any guardrail failure or unverified identity/approval
boundary as a launch blocker. Review #99 and #100 against the chosen
scenarios and agree on shared integration seams before merging.

## #97 local implementation acceptance ledger

This is local implementation status, not deployed/real-user evidence. The isolated
approval API requires injected identity and an authorized action dispatcher. It is
not yet wired into the default API, interface, or unmerged agent service.

| Issue acceptance criterion | Status and evidence/remaining work |
| --- | --- |
| DB conversations/runs/proposals/approvals/outcomes | PARTIAL — proposal/approval/outcome ledger implemented; integrate #95 conversation/run state |
| No authoritative in-memory approval/execution state | PARTIAL — ledger durable; complete agent/API wiring |
| Every write creates a structured proposal | PARTIAL — approval-only API does; legacy paths remain unprotected |
| Approval bound to authenticated owner and exact proposal | PARTIAL — exact owner/digest checks tested; real credential verifier supplied by #96 |
| Altering proposal invalidates approval | PASS in ledger — superseding and every changed action field tested |
| Expired approvals rejected | PASS in ledger/approval API server-time checks |
| Replayed approvals rejected | PASS in ledger/HTTP restart and concurrent-claim checks |
| Cross-user proposal/approval IDs rejected | PASS with controlled identities through real HTTP/SQLite |
| Authorization/approval rechecked before execution | PARTIAL — HTTP callback/claim tested; real provider authorization pending |
| Pending approval survives restart without executing | PASS for ledger/isolated API; agent integration pending |
| Completed writes not replayed after restart | PARTIAL — controlled dispatcher restart test; real integrated execution pending |
| Cancellation stops future work and preserves effects | PARTIAL — guarded real workflow stops between mutations and retains durable references; agent-loop integration pending |
| Step/retry/time/model-usage limits | PARTIAL — durable step/time/retry/token/cost ledger implemented and enforced at workflow checkpoints; #95 must connect actual model usage |
| Exhaustion stops safely with documented outcome | PASS at execution boundary — persisted halt reason, concurrency, restart, usage and deadline tests; model-loop integration remains pending |
| Scripted-model safety tests in CI | PARTIAL — default pytest includes HTTP/ledger tests; #95 scripted-model integration pending |
| Unapproved model write makes zero provider calls | PARTIAL — zero controlled dispatcher calls for unapproved HTTP writes; scripted-model path pending |
| Injection cannot change authority/tools/approval | PARTIAL — unknown tools/owner fields rejected and injected proposed text grants no approval; model/retrieval path pending |
| Uncertain outcomes distinct from success/failure | PASS for ledger/isolated API — partial references and lost response tests |
| Executable real-model adversarial cases | PENDING EXTERNAL VERIFICATION — evaluation harness integration and live credentials still needed |
| DESIGN documents persistence/approval/cancellation/safety | PARTIAL — implemented boundary and remaining integration explicitly documented |

Integration handoff: #96 supplies `identity(Request) -> stable user ID` (or raises
PermissionError), `permission(owner, connection_set_id)` (or raises PermissionError),
and `workflow(owner, connection_set_id)` returning a context-managed per-user
ProjectKickoffWorkflow. The existing `KickoffActions` composes the latter two;
#96 need not implement another action registry. Never pass shared-account provider
composition as the resolver. #95 attaches proposals to owned conversations/runs,
propagates cancellation and charges actual model usage; do not create a second
conversation store or a competing model loop. Step/token/cost/retry accounting and
halt state are already persisted by #97. The interface must use
explicit digest approval, not a conversational yes. The agent proposal digest
currently covers method/target/changes, while the execution digest additionally
binds the registered tool and connection reference. Register the agent's proposal
as a fresh API proposal and display its returned digest; never silently reuse the
agent's draft digest or treat its proposal ID as execution authorization. Production must route writes
through this boundary and close the legacy shared-account bypass. Do not mark #97
or launch readiness complete until these integration and evidence gaps are closed.
