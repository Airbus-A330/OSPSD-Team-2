# Kickoff Handoff MS3 Traction Report

**OSPSD Team 2, Calendar vertical**  
**Prepared by Nicolas Ollivier | December 6, 2026 (Eastern)**

During the December 2–6 UTC launch window, the Usage page recorded **4 accepted agent requests across 4 conversations** and **0 approved changes with confirmed execution (0/4)**. A capture taken after the window closed verified the totals. The Calendar export contains **109 requests**, including **108 matching deployment smoke-test traffic**. The number of explicit approval decisions is unknown. Both MS2 scenario targets remain unmeasured. [Retained evidence and windows](evidence/launch-week/README.md)

## Recorded product usage

The signed-in Usage page showed 4 accepted agent requests and 0 approved changes with successful execution at **02:41 UTC on December 7** (9:41 p.m. Eastern on December 6). Its November 24–December 7 view contained four conversation starts, all on December 3 or 6, with none on December 7 through capture. The app records each new conversation and its first accepted request with the same timestamp, so those four starts account for all four requests in the view. The post-close counts match the earlier snapshot. [Hosted Usage page](https://ospsd-team-2-5ogi.onrender.com/usage) · [Request and session recording](https://github.com/Airbus-A330/OSPSD-Team-2/blob/280503199cb5eba65ef66e03f27af58026508469/agent_service/store.py#L118-L155)

| UTC date | Conversations started |
| --- | ---: |
| December 2 | 0 |
| December 3 | 1 |
| December 4 | 0 |
| December 5 | 0 |
| December 6 | 3 |
| **Total observed** | **4** |

The Usage page counts timestamped agent activity across the deployment. Its approved-change count requires both explicit approval and successful execution. The page provides no count of approval decisions alone and no breakdown of external pilots, team activity, or demos. The aggregates also leave returning users, scenario attempts, abandonment, timing, and guardrail outcomes unknown. [Sanitized post-close Usage snapshot](evidence/launch-week/product-usage-post-close.json) · [Usage metric definitions](https://github.com/Airbus-A330/OSPSD-Team-2/blob/v0.3.0/docs/evidence/extra-credit/usage-statistics.md)

## Launch outcomes against the MS2 brief

| Scenario | MS2 success criterion | Launch result | December 2 controlled evaluation |
| --- | --- | --- | --- |
| S1. Set up a kickoff | At least 80% of initiated kickoffs produce one confirmed agenda, one Trello card, and one Calendar event within five minutes. | Unmeasured. Eligible attempts, confirmed completions, unique users, and timings are unavailable. | 5/5 reached a correct proposal awaiting approval. Provider execution was outside the evaluation. |
| S2. Check a prior kickoff | At least 90% of initiated checks return a correct per-step summary within 30 seconds. | Unmeasured. Eligible checks, correct summaries, unique users, and timings are unavailable. | 5/5 passed owned-run status checks in 10.670–12.961 seconds using controlled fixtures. |

The evaluation used a Hydrogen model through Antigravity with controlled provider fixtures. A comparable launch rate is unavailable. The brief treats any measured scenario rate based on fewer than five eligible attempts as inconclusive. [MS2 success criteria](https://github.com/Airbus-A330/OSPSD-Team-2/blob/v0.3.0/docs/HW3_MS2_PRODUCT_BRIEF.md#launch-measures-and-guardrails) · [Evaluation and attempt records](https://github.com/Airbus-A330/OSPSD-Team-2/blob/v0.3.0/docs/evidence/agent-evals/2026-12-02/README.md)

## What the hosted walkthrough established

A contributor who reported peer-reviewing for Team 2 reached a proposal with the expected time, Dropbox path, and Trello title. They stopped before approval and wrote, “I had to look up and paste a list ID outside the app.” They also reported that submitting a message reloaded the page and left the previous text in the input. The issue was open with no recorded disposition at review. [Hosted walkthrough #120](https://github.com/Airbus-A330/OSPSD-Team-2/issues/120) · [Peer review attribution](https://github.com/FaizalJnu/OSPSD-TEAM-6/issues/215)

On December 2, Nicolas reported finding the Dropbox agenda, Trello task, and Calendar work session that the agent made for Team 2’s release work. He also reported troubleshooting provider setup. The team record supplies neither a timed attempt nor independent provider verification, so it supports a qualitative example of internal use. [Internal use record](https://github.com/Airbus-A330/OSPSD-Team-2/blob/v0.3.0/docs/evidence/extra-credit/agent-manages-own-work.md)

## Calendar service telemetry

For December 2 at 00:00 to December 7 at 00:00 UTC (end exclusive), the public request-outcomes panel returned **109 rows with 109 distinct request IDs**, all for Calendar release `692597c`. The signed-in dashboard showed the same six Calendar panels. The request logs report operation, HTTP status, outcome, duration, release, request, and trace. They contain no kickoff, approval, or session identifiers. [Full-window public Grafana view](https://gianthamster2577.grafana.net/public-dashboards/94e9aa89613d4e1faea770e897d47f37?from=1796169600000&to=1796601600000&timezone=utc) · [Sanitized Calendar export](evidence/launch-week/calendar-requests.csv)

| UTC date | 2xx | 404 | 401 | Total |
| --- | ---: | ---: | ---: | ---: |
| December 2 | 10 | 8 | 0 | 18 |
| December 3 | 20 | 16 | 0 | 36 |
| December 4–5 | 0 | 0 | 0 | 0 |
| December 6 | 30 | 24 | 1 | 55 |
| **Total observed** | **60** | **48** | **1** | **109** |

The 60 successful responses and 48 not-found responses fall into 12 nine-request sequences matching the Calendar smoke test and its cleanup, including missing-resource checks. The classification comes from the sequence of operations and statuses. The remaining response was a Create HTTP 401 with an unidentified caller. These are service request counts. [Calendar smoke script](https://github.com/Airbus-A330/OSPSD-Team-2/blob/v0.3.0/scripts/smoke_calendar.py)

## Product findings and next steps

| Finding | Current disposition and next verification |
| --- | --- |
| Provider setup can interrupt the first kickoff. The tester had to find the Trello list ID outside the app. | Provider Connect navigation was fixed in [PR #114](https://github.com/Airbus-A330/OSPSD-Team-2/pull/114). The [workspace redesign](UI_WORKSPACE_REVIEW.md) gives setup its own Connections area. The board/list picker and clearer proposal destination labels remain open. Proposed disposition for [issue #120](https://github.com/Airbus-A330/OSPSD-Team-2/issues/120) is **planned**, subject to team triage. Verify with an uncoached first-time user who has never copied a list ID. |
| The tester reached a correct proposal, and chat submission still reloaded the page and kept the previous input. | The redesign preserves workspace navigation around Assistant and exposes exact review details. The in-place submission, pending feedback, and cleared input requested in [issue #120](https://github.com/Airbus-A330/OSPSD-Team-2/issues/120) remain open. Proposed disposition is **planned**. Verify that a first request and follow-up reach a reviewable proposal without losing context. |
| Existing aggregates show activity and the Calendar smoke test verifies a service path. | Before another launch, export scenario attempts, terminal outcomes, approval decisions, and repeat-session counts for the reporting window. Validate the export with an approved test run and distinguish team activity, demos, and outside pilots. |

## Evidence needed to score the MS2 targets

- Use the complete December 2–6 UTC window and timestamped production run, session, approval, and provider outcome records. Count each initiated S1 run once and the first S2 check of a given run per user session. Deduplicate clarifications and repeat clicks. Include failures, refusals, cancellations, and abandonment in the denominators. Exclude labeled demos and controlled tests and count uncertain effects separately.
- Report attempts, unique users, and timed completions for each scenario. For S1, check all three provider records and the five-minute limit. For S2, check the summary against durable outcomes and available provider evidence within 30 seconds.
- Count distinct users with at least two eligible sessions, requests explicitly approved, and approved requests that completed execution. Preserve missing and untimestamped evidence as unknown. Apply the MS2 rollout pause if a guardrail violation is confirmed.

### Additional qualitative discovery

In an optional interview, a Team 6 member described collecting unresolved PRs and issues, coordinating through WhatsApp, meeting in Google Meet, and reviewing work in GitHub. The team introduced a shared changelog so members could find changes without reconstructing them from commits and messages.

The participant wanted a useful plan to show all deliverables, who owned each one, when it was due, and which approvals were outstanding. This supports the broader coordination problem in the product brief. One interview establishes neither provider or interface preference nor adoption, frequency, or launch usage. [Team 6 interview and analysis](evidence/launch-week/team-6-interview.md)

### Post-launch improvements and verification

The findings table records what was open during launch. The workspace now supports Trello board and list discovery with a manual ID fallback, and submits Assistant messages asynchronously with in-place updates and progress feedback. Proposal details show available destination names. Follow-up changes retained conversation history, added an explicit way to revise a pending kickoff, and preserved earlier details when the user answered a year-only clarification. [Destination discovery and inline chat](https://github.com/Airbus-A330/OSPSD-Team-2/pull/133) · [Approval details](https://github.com/Airbus-A330/OSPSD-Team-2/pull/134) · [Conversation history](https://github.com/Airbus-A330/OSPSD-Team-2/pull/132) · [Proposal revisions](https://github.com/Airbus-A330/OSPSD-Team-2/pull/136) · [Clarification fix](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141)

The December 8 hosted verification recorded a successful three-provider kickoff and a successful retest of the year-only clarification. Independent reports also describe three provider outputs after approval, including a revised-time kickoff without observed duplicates. These observations fall outside the December 2–6 UTC reporting window and do not contribute to its counts or scenario success rates. [December 8 verification record](evidence/verification/2026-12-08/README.md)
