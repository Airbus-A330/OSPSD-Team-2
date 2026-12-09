# Kickoff Handoff — HW3 Milestone 3 release notes

Kickoff Handoff lets student team leads review and approve a Calendar event, shared agenda, and Trello follow-up in one workspace. These notes cover changes since the [v0.3.0 release](https://github.com/Airbus-A330/OSPSD-Team-2/releases/tag/v0.3.0).

## What changed

- The responsive landing screen makes Google sign-in easier to find. The signed-in workspace separates Assistant, Manual Kickoff, Connections, and Usage. First-run guidance explains provider setup and the return from Dropbox setup. [Workspace overview](UI_WORKSPACE_REVIEW.md) · [First-run improvements](https://github.com/Airbus-A330/OSPSD-Team-2/pull/135)
- Connections supports Trello board and list selection by name, with manual list ID entry as a fallback. Users can select connected Dropbox or Team 6 Google Cloud Storage for the kickoff document. Proposal details show the selected destinations and exact changes before approval. [Interface guide](INTERFACE.md) · [Trello destination discovery](https://github.com/Airbus-A330/OSPSD-Team-2/pull/133) · [Storage selection](https://github.com/Airbus-A330/OSPSD-Team-2/pull/116)
- The hosted web process now forwards destination lookups to the signed-in workspace. Regression coverage exercises authorized board and list lookup and signed-out rejection. [Hosted routing fix](https://github.com/Airbus-A330/OSPSD-Team-2/pull/145) · [Hosting tests](../tests/test_hosting.py)
- Assistant submits messages in place, shows progress, and retains prior details through clarification. Users can revise a pending kickoff and approve the updated proposal. Manual Kickoff uses the same authoritative approval path without a model call. Approval gates provider writes, and status refresh reads the recorded outcomes without repeating them. [Proposal revisions](https://github.com/Airbus-A330/OSPSD-Team-2/pull/136) · [Clarification fix](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141) · [Manual approval integration test](../tests/integration/test_manual_workspace.py)
- The standalone Calendar package supports time-window listing for consumers. The MS3 submission branch uses the existing Delivery pipeline, including agent health and Calendar CRUD and cleanup gates. [Calendar package integration](https://github.com/Airbus-A330/OSPSD-Team-2/pull/131) · [MS3 Delivery changes](https://github.com/Airbus-A330/OSPSD-Team-2/pull/139) · [Verification record](evidence/verification/2026-12-08/README.md)
- The runtime dependency refresh addresses the advisories found in the closure audit. The patched lock passed the runtime and full dependency audits, 1,478 local regression tests, and 76 conformance tests. The three opt-in live provider cases remain separate from the local regression suite. [Local check record](evidence/verification/2026-12-09/README.md#local-checks-and-security)

## Demonstration and launch findings

The team is presenting live at Demo Day. The [replacement recording](evidence/demo-day/kickoff-handoff-controlled-backup.mp4) is supplementary and available as a fallback. The [December 8 verification record](evidence/verification/2026-12-08/README.md) contains separate hosted provider observations. The [December 9 closure assessment](evidence/verification/2026-12-09/README.md) records the new regression checks, release evidence, and limits. [Live run of show](HW3_MS3_DEMO_DAY.md) · [Recording notes](evidence/demo-day/README.md) · [Extra-credit evidence](evidence/extra-credit/README.md)

Launch-week evidence covers December 2–6 UTC. Later hosted verification and the Team 6 discovery interview provide separate product evidence. [Traction report](HW3_MS3_TRACTION_REPORT.md) · [Team 6 interview](evidence/launch-week/team-6-interview.md) · [Retrospective](HW3_MS3_RETROSPECTIVE.md)

## Known limits

- Completing Calendar authorization and creating an event through a personal Gmail account remain unconfirmed.
- The intermittent initial Assistant request error has no confirmed resolution. The separate year-only clarification defect was fixed and retested.
- The hosted routing fix addresses the picker’s missing route. The reported uncertain Trello write still needs verification against the affected setup.
- The launch data cannot establish scenario-specific completion, abandonment, or returning-user rates.
