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
| Requirement and evidence status | [Milestone 2 readiness ledger](READINESS_HISTORY.md) |
| Evidence record format and locations | [Evidence index](evidence/README.md) |

This is the historical MS2 submission index. The team reviewed the evidence in
the [MS2 readiness ledger](READINESS_HISTORY.md) and published v0.3.0. The
exact-revision Delivery trace is retained below.

## Final release revision

| Item | Verified value |
| --- | --- |
| Source commit | [`2265f9de57b40047acf0568b2424a5abc750a270`](https://github.com/Airbus-A330/OSPSD-Team-2/commit/2265f9de57b40047acf0568b2424a5abc750a270) |
| Exact-commit CI / Delivery | [Run 47034869801](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47034869801) |
| Immutable image | `ghcr.io/airbus-a330/ospsd-team-2@sha256:55c9fcbfac95fee26132aa61e1f36e8d23c9a7c2aa37a695a89e7814ea65dac0` |
| API Render deployment | `dep-dc8eul49v7es73901teg` — live; Calendar CRUD smoke passed; cleanup confirmed |
| Agent Render deployment | `dep-dc8eucmi0phs73cf8dkg` — live; health HTTP 200 |
| Retained evidence | [2026-12-02 final Delivery](evidence/release/2026-12-02/README.md) |
| Tag / GitHub Release | [v0.3.0](https://github.com/Airbus-A330/OSPSD-Team-2/releases/tag/v0.3.0) |

## Deployed product

[Open Kickoff Handoff](https://ospsd-team-2-5ogi.onrender.com/) · [Getting started](INTERFACE.md#hosted-sign-in)

## Brightspace submission links

- Repository: <https://github.com/Airbus-A330/OSPSD-Team-2>
- Deployed product: <https://ospsd-team-2-5ogi.onrender.com/>
- Getting started: [Hosted sign-in](INTERFACE.md#hosted-sign-in)
- Design: [Milestone 2 design](DESIGN.md#hw3-milestone-2-kickoff-handoff-planning-design)
- Readiness and evidence: [Archived MS2 readiness ledger](READINESS_HISTORY.md)
- Final Delivery: [retained record](evidence/release/2026-12-02/README.md)
- GitHub Release: [v0.3.0](https://github.com/Airbus-A330/OSPSD-Team-2/releases/tag/v0.3.0)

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
approval state. The subsequent [MS3 traction report](HW3_MS3_TRACTION_REPORT.md)
links the hosted launch-week capture.
Guide: [Usage Statistics Page](INTERFACE.md#usage-statistics-page).
Evidence: [usage-statistics.md](evidence/extra-credit/usage-statistics.md).
