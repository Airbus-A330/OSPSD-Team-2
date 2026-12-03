# HW3 Milestone 2 submission index

**Team 2 · Calendar · Kickoff Handoff**

Team members and roles are in the [repository README](../README.md#team-members-and-operation-ownership).

| Planning artifact | Record |
| --- | --- |
| Product definition and key scenarios | [Product brief](HW3_MS2_PRODUCT_BRIEF.md) |
| Discovery and linked team observations | [User, problem and evidence](HW3_MS2_PRODUCT_BRIEF.md#user-problem-and-evidence) |
| Assumption test and resulting decision | [Ranked assumptions and experiment](HW3_MS2_PRODUCT_BRIEF.md#ranked-assumptions-and-experiment) |
| Ownership, dependencies, status and outcomes | [Milestone 2 tracker](HW3_MS2_TRACKER.md) |
| Technical plan | [Milestone 2 design](DESIGN.md#hw3-milestone-2-kickoff-handoff-planning-design) |
| Requirement and evidence status | [Milestone 2 readiness ledger](READINESS.md) |
| Evidence record format and locations | [Evidence index](evidence/README.md) |

The release owner uses [READINESS.md](READINESS.md) for the submission evidence
handoff. A requirement changes to `PASS` only when it links to the matching
retained record. Before Brightspace submission, add the exact GitHub Release and
commit, deployed product and getting-started page, reproducible tests, real-model
and safety evaluations, and operational evidence. Verify that course staff can
open each intended link and sign in as ordinary users.

## Deployed product

[Open Kickoff Handoff](https://ospsd-team-2-5ogi.onrender.com/) · [Getting started](INTERFACE.md#hosted-sign-in)

## Extra Credits Claimed

Summary and verification status: [extra-credit evidence index](evidence/extra-credit/README.md).

### Second Interface

**IMPLEMENTED.** A terminal client (`interface/cli.py`) uses the same API and
agent endpoints as the web interface. The API service did not change for it.
Guide: [Terminal Interface](INTERFACE.md#terminal-interface).
Evidence: [second-interface.md](evidence/extra-credit/second-interface.md).

### Your Agent Manages Your Own Work

**COMPLETED — execution and outcomes reported by Nicolas Ollivier.** On December
2, 2026, Kickoff Handoff created the Team 2 release-planning document, Trello
task, and Calendar work session described in the evidence record. Nicolas
confirmed that all three resulting records exist; no independent provider
inspection or quantitative time-saving claim is implied.
Evidence: [agent-manages-own-work.md](evidence/extra-credit/agent-manages-own-work.md).

### Usage Statistics Page

**IMPLEMENTED.** The page is `/usage` on the web interface and the API endpoint is
`GET /usage/summary`. Both use aggregate counts derived from authoritative run and
approval state. The deployed screenshot and launch-week numbers are pending.
Guide: [Usage Statistics Page](INTERFACE.md#usage-statistics-page).
Evidence: [usage-statistics.md](evidence/extra-credit/usage-statistics.md).
