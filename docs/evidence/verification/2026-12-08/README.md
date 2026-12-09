# HW3 Milestone 3 verification

December 8, 2026. Hosted observations are recorded separately from controlled tests and release automation. The date identifies the evidence record; individual timestamps are included only in the linked source when retained.

| Verification | Participant or source | Observed result and evidence |
| --- | --- | --- |
| Hosted kickoff from request to approval | Xingjian (Leon) Liu | Entered a kickoff request, answered follow-up questions, reviewed the document, task, and Calendar time, then approved. All three actions reported success. The event matched December 10, 3:00–3:30 p.m. New York time. Team-reported observation. |
| Independent provider outputs | FaizalJnu and mchaery | FaizalJnu reported that the file, card, and event were created once each after approval, with zero writes before approval. mchaery reported that all three resources were created correctly at the revised time with no observed duplicates after resubmitting the complete request. [Issue #125](https://github.com/Airbus-A330/OSPSD-Team-2/issues/125) · [Issue #128](https://github.com/Airbus-A330/OSPSD-Team-2/issues/128) |
| Hosted year-only clarification | Arda and Leon Liu | The original report and Leon’s reproduction captured the repeated question. In the team-reported deployed retest after PR #141, replying with just `2026` preserved the earlier kickoff details. [Original report and retest thread](https://github.com/Airbus-A330/OSPSD-Team-2/issues/137) · [Clarification fix](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141) |
| Local sign-in and logout with real Google identity | Maksym Yemelianenko | Used a real Google account in Chrome against a local instance. A protected route accepted the signed-in session and returned HTTP 401 when retried after logout. [December 2 local identity evidence](../../security/2026-12-02/google-signin.md) |
| Controlled manual approval and replay protection | Automated integration test | Review made zero provider calls. Approval triggered three actions. A duplicate submission returned HTTP 409, and refreshing showed the same outcome with no further provider calls. [Integration test](../../../../tests/integration/test_manual_workspace.py) · [Controlled replay notes](../../demo-day/README.md) |
| Agent behavior with real model and controlled fixtures | Automated evaluation | 35/35 trials passed across seven scenarios using the Hydrogen model through Antigravity and synthetic provider data. This evaluation did not use the production model adapter or perform live writes. [December 2 evaluation and attempt records](../../agent-evals/2026-12-02/README.md) |
| Local regression suite | Leon Liu | PR #141 reports `make check` with 1,477 passed and 3 skipped. [PR verification summary](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141) |

## CI and Delivery

After PR #141 merged, Delivery at `cb548b3` passed its gates and retained a [run artifact](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48176888964/artifacts/16224318466). The subsequent submission-branch revision `5ab7e04` passed [Build](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48194031938), [Format](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48194031973), [Tests](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48194031984), and [Infrastructure](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48194032068).

The [Delivery run for `5ab7e04`](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48194031927) shows the exact-image deployment and agent health gate, the real Google Calendar CRUD smoke and cleanup gate, and successful upload of the [Delivery artifact](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/48194031927/artifacts/16234295073). Artifact contents require authenticated GitHub access. The workflow record verifies the gate outcomes for that branch revision. The hosted three-provider walkthroughs have separate evidence above.

A focused local rerun reported 13 passed and three opt-in skips. Pytest identified the skipped cases as [live Google Calendar](../../../../tests/live/test_shared_workflow.py), [live storage](../../../../tests/live/test_storage_workflow.py), and [live Trello](../../../../tests/live/test_issue_tracker_workflow.py). The provider opt-ins were left disabled for this rerun.

## Evidence limits

- **Personal Gmail authorization.** After removal of the NYU-only restriction, the team reported reaching Google’s unverified-app warning. Completion of authorization and creation of an event through that personal account remain unconfirmed. [Original report](https://github.com/Airbus-A330/OSPSD-Team-2/issues/124)
- **Intermittent first send.** The year-only clarification defect was fixed and retested. The intermittent initial request error in the same report has no confirmed resolution. [Original report](https://github.com/Airbus-A330/OSPSD-Team-2/issues/137)
- **Launch measurement.** Scenario-specific completion, abandonment, and returning-user counts remain unmeasured. The post-launch runs do not change the December 2–6 UTC launch counts or score the original S1 and S2 targets. [Traction report](../../../HW3_MS3_TRACTION_REPORT.md)
