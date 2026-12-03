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
retained record. The release candidate's exact Delivery trace is retained below;
the GitHub tag and Release remain intentionally uncreated. Before Brightspace
submission, close the remaining manual evidence gates in the readiness ledger
and verify that course staff can open each intended link and sign in as ordinary
users.

## Release candidate

| Item | Verified value |
| --- | --- |
| Source commit | [`ff31fd4cef06a8d61669afc93893f985ac6c95ca`](https://github.com/Airbus-A330/OSPSD-Team-2/commit/ff31fd4cef06a8d61669afc93893f985ac6c95ca) |
| Exact-commit CI / Delivery | [Run 47029009871, attempt 2](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47029009871/attempts/2) |
| Immutable image | `ghcr.io/airbus-a330/ospsd-team-2@sha256:1d947d9f9ae9601bfa74fca9a39223381ed6dd99afe14ad81830749e335919ef` |
| API Render deployment | `dep-dc8eeoa9lscs7380k7bg` — live; Calendar CRUD smoke passed; cleanup confirmed |
| Agent Render deployment | `dep-dc8eefvavr4c73bg238g` — live; health HTTP 200 |
| Retained evidence | [2026-12-02 release-candidate Delivery](evidence/release/2026-12-02/README.md) |
| Tag / GitHub Release | Not created; final human release step |

## Deployed product

[Open Kickoff Handoff](https://ospsd-team-2-5ogi.onrender.com/) · [Getting started](INTERFACE.md#hosted-sign-in)

## Brightspace submission links

- Repository: <https://github.com/Airbus-A330/OSPSD-Team-2>
- Deployed product: <https://ospsd-team-2-5ogi.onrender.com/>
- Getting started: [Hosted sign-in](INTERFACE.md#hosted-sign-in)
- Design: [Milestone 2 design](DESIGN.md#hw3-milestone-2-kickoff-handoff-planning-design)
- Readiness and evidence: [Readiness ledger](READINESS.md)
- Release-candidate Delivery: [retained record](evidence/release/2026-12-02/README.md)
- GitHub Release: add the final Release URL only after it is created for the
  verified commit; do not submit a draft or guessed URL.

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
