# HW3 Milestone 2 implementation tracker

This repository tracker links the [product scenarios](HW3_MS2_PRODUCT_BRIEF.md#s1--set-up-a-kickoff)
to their owning issues. Status below reflects the integrated December 2, 2026 branch.
Issue owners update the linked issue as work changes and revise this tracker
when a milestone, blocker, dependency or scope changes. Nicolas maintains the
planning links and records consequential changes with a reason.

| Issue | Owner | Scenario or capability | Current status | Dependencies and gates | Verifiable outcome |
| --- | --- | --- | --- | --- | --- |
| [#93 Product and plan](https://github.com/Airbus-A330/OSPSD-Team-2/issues/93) | Nicolas Ollivier | S1, S2 | Plan reviewed; Kickoff Handoff selected | Continue discovery and revisit the segment if the evidence contradicts the documented assumptions | Linked brief, assumption evidence, scoped tracker and updated design reviewed. |
| [#94 Interface](https://github.com/Airbus-A330/OSPSD-Team-2/issues/94) | Yasmin Hassoobh | S1, S2 | Integrated web interface and controlled usability/error coverage | Final hosted walkthrough evidence remains a release task | Manual and agent-assisted S1, exact approval display, status refresh and actionable failures are implemented. |
| [#95 Agent service](https://github.com/Airbus-A330/OSPSD-Team-2/issues/95) | Alexander Freedman | S1, S2 | Integrated agent/model/tool boundary; controlled evaluation retained | Production OpenAI and hosted evidence remain release tasks | S1 proposal, owned S2 status, bounded execution and adversarial cases are implemented; controlled model record is 35/35. |
| [#96 Identity and connections](https://github.com/Airbus-A330/OSPSD-Team-2/issues/96) | Dorien Zhang | S1, S2; isolation | Integrated sign-in, encrypted per-user connections and isolation controls | Hosted two-user/provider exercise remains a release task | Controlled cross-user, rotation, revocation and logout verification is retained. |
| [#97 Durable execution](https://github.com/Airbus-A330/OSPSD-Team-2/issues/97) | Maksym Yemelianenko | S1, S2; approval, cancellation and replay protection | Integrated durable state and exact-action approval | Final hosted restart/provider verification remains a release task | Restart recovery, exact consent, atomic claim, no replay, cancellation and per-step outcomes are tested. |
| [#98 Readiness and release](https://github.com/Airbus-A330/OSPSD-Team-2/issues/98) | Xingjian “Leon” Liu | S1, S2; launch readiness | Exact-commit Delivery passed; final manual evidence and GitHub Release remain | Integrated #94–#97 and [retained the successful Delivery trace](evidence/release/2026-12-02/README.md); close remaining operational, user, model and review evidence gates before release. | Source `ff31fd4…`, one immutable digest, both live Render deployments, agent health, Calendar CRUD smoke and cleanup are recorded. |
| Extra credit | Implementation pass, reviewed by team | Second interface; usage statistics; agent manages our own work | CLI and usage page pass automated checks; EC2 completed on 2026-12-02 | Usage screenshot and launch-week counts still require the final deployment | [Extra-credit evidence](evidence/extra-credit/README.md), including Nicolas's reported three-provider EC2 outcome. |

Build one thin S1 path through the interface, agent, identity, execution
and deployment before expanding coverage. Add S2 using the same durable
outcomes. Treat any guardrail failure or unverified identity/approval
boundary as a launch blocker. Review #99 and #100 against the chosen
scenarios and agree on shared integration seams before merging.

2026-12-02: Added the extra-credit row. The CLI and usage page reuse the
existing clients, identity and approval path; usage timestamps were added to
the existing run and approval stores rather than to a new database.
