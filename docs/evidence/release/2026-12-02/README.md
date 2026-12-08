# Milestone 2 final Delivery

Date/time: 2026-12-02 23:23–23:26 EST (2026-12-03 04:23–04:26 UTC)
Performed by: protected GitHub Actions Delivery workflow
Commit: `2265f9de57b40047acf0568b2424a5abc750a270`
Release/tag: planned `v0.3.0` — tag intentionally not created yet
Environment: Render production
Deployment IDs: API `dep-dc8eul49v7es73901teg`; agent `dep-dc8eucmi0phs73cf8dkg`
CI run: [Delivery 47034869801, attempt 1](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47034869801)
Image: `ghcr.io/airbus-a330/ospsd-team-2@sha256:55c9fcbfac95fee26132aa61e1f36e8d23c9a7c2aa37a695a89e7814ea65dac0`

## Purpose

Retain the sanitized evidence from the successful final Milestone 2 continuous
delivery run and bind the tested source, immutable image, two Render services,
health verification, Calendar smoke, and cleanup to the release revision.

## Procedure

The protected workflow ran Build, Format, Tests, Infrastructure, image build and
container checks on the source SHA. It published the tested image once, resolved
its digest, deployed that digest to the agent and API services, required the
agent health check, then ran the canonical real-provider Calendar CRUD smoke and
cleanup against the API deployment.

The run's retained artifact was downloaded through the GitHub Actions API. The
artifact ID is `15684867693`, its name is `delivery-47034869801-1`, and its ZIP
SHA-256 is
`b5e588a979f3ce040cc65c62227f78370fe24ade963f1abfea8e5086e0203472`.

## Observed

- Every job and step in attempt 2 completed successfully.
- Both services used the same immutable image digest shown above.
- Agent deployment `dep-dc8eucmi0phs73cf8dkg` reached `live`; its health
  request returned HTTP 200 and `health: passed`.
- API deployment `dep-dc8eul49v7es73901teg` reached `live`. The smoke script's
  readiness gate and POST → GET → PUT → GET → DELETE → missing GET → repeated
  DELETE checks passed against the real Google Calendar path.
- Cleanup is `confirmed`; `reconciliation_required` is `false`.
- Render rejected the request-specific combined tag/digest reference with HTTP
  400 for each deployment. The workflow's documented one-time fallback to the
  canonical digest was accepted. This did not rebuild or change the artifact.

## Artifacts

- [API Delivery result](delivery.json) — SHA-256
  `b8a4c62cfe51edc7bfae4b02a3c48bf1f0baf55c3d16eeb5e969cb2a3c2c9c5f`
- [Agent Delivery result](agent-delivery.json) — SHA-256
  `fcd0b731efab4b52e0a481d3e5d7e0aef32c0275e3f62f9ea27cd9e35b734a62`
- The GitHub artifact also contains two generated Blueprint copies. They were
  inspected and contain the same digest, service configuration keys, and no
  secret values; they are reproducible from the versioned template and are not
  duplicated here.

## Result

PASS — exact-commit continuous delivery, both Render services, agent health,
real-provider Calendar CRUD smoke, and cleanup are verified.

## Limitations

This record proves the final revision's required CI/CD gates, two-service
deployment, service health, Calendar smoke, and cleanup. It does not replace
separate manual evidence for UI/agent user journeys, production-model
evaluation, load/capacity, alert delivery, failure rehearsal, database restore,
or external-user onboarding. Those remain documented evidence limits rather
than claims made by this record. The successful Calendar smoke does not exercise
Dropbox, S3, or Trello.
