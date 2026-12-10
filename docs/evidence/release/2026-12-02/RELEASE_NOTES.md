# v0.3.0 — HW3 Milestone 2: Kickoff Handoff

Kickoff Handoff composes Calendar, Cloud Storage, and Issue Tracker work behind
one authenticated product workflow. This release adds the web interface,
separate model-backed agent service, exact-action approval, owner-scoped
provider connections, durable run state, cancellation and replay protection,
and configuration-selected storage implementations.

## Verified release candidate

- Source: `2265f9de57b40047acf0568b2424a5abc750a270`
- Delivery: [run 47034869801](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47034869801)
- Image: `ghcr.io/airbus-a330/ospsd-team-2@sha256:55c9fcbfac95fee26132aa61e1f36e8d23c9a7c2aa37a695a89e7814ea65dac0`
- Both Render services reached `live` from that digest.
- Agent health returned HTTP 200.
- Real-provider Calendar CRUD smoke passed and cleanup was confirmed.

## Documentation

- [Getting started](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/INTERFACE.md#hosted-sign-in)
- [Design](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/DESIGN.md#hw3-milestone-2-kickoff-handoff-planning-design)
- [Readiness ledger](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/READINESS.md)
- [Retained Delivery evidence](https://github.com/Airbus-A330/OSPSD-Team-2/blob/hw3-ms2-submission/docs/evidence/release/2026-12-02/README.md)

## Known evidence limits

The retained Delivery record verifies deployment, agent health, Calendar CRUD,
and cleanup. It does not by itself verify the separate uncoached user exercise,
production-model improvement record, deployed telemetry walkthrough,
load/capacity test, delivered alert lifecycle, failure-recovery exercise,
database restore, or external onboarding. These are recorded as manual evidence
limits in the readiness ledger and are not represented as completed by this
release. The team reviewed those limits and approved the Milestone 2 release and
submission.
