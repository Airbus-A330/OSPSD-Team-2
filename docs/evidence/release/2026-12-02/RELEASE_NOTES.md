# v0.3.0 — HW3 Milestone 2: Kickoff Handoff

Kickoff Handoff composes Calendar, Cloud Storage, and Issue Tracker work behind
one authenticated product workflow. This release adds the web interface,
separate model-backed agent service, exact-action approval, owner-scoped
provider connections, durable run state, cancellation and replay protection,
and configuration-selected storage implementations.

## Verified release candidate

- Source: `ff31fd4cef06a8d61669afc93893f985ac6c95ca`
- Delivery: [run 47029009871, attempt 2](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47029009871/attempts/2)
- Image: `ghcr.io/airbus-a330/ospsd-team-2@sha256:1d947d9f9ae9601bfa74fca9a39223381ed6dd99afe14ad81830749e335919ef`
- Both Render services reached `live` from that digest.
- Agent health returned HTTP 200.
- Real-provider Calendar CRUD smoke passed and cleanup was confirmed.

## Documentation

- [Getting started](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/INTERFACE.md#hosted-sign-in)
- [Design](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/DESIGN.md#hw3-milestone-2-kickoff-handoff-planning-design)
- [Readiness ledger](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/READINESS.md)
- [Retained Delivery evidence](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/evidence/release/2026-12-02/README.md)

## Evidence limits

The retained Delivery record verifies deployment, agent health, Calendar CRUD,
and cleanup. It does not by itself verify the separate uncoached user exercise,
production-model improvement record, deployed telemetry walkthrough,
load/capacity test, delivered alert lifecycle, failure-recovery exercise,
database restore, or external onboarding/review. Do not publish this draft until
the readiness ledger's required release gates are closed or the approved launch
decision explicitly records their restrictions.
