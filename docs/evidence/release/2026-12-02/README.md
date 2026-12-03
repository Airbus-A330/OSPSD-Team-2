# Milestone 2 release-candidate Delivery

Date/time: 2026-12-02 22:37–22:52 EST (2026-12-03 03:37–03:52 UTC)
Performed by: protected GitHub Actions Delivery workflow
Commit: `ff31fd4cef06a8d61669afc93893f985ac6c95ca`
Release/tag: NOT APPLICABLE — tag intentionally not created yet
Environment: Render production
Deployment IDs: API `dep-dc8eeoa9lscs7380k7bg`; agent `dep-dc8eefvavr4c73bg238g`
CI run: [Delivery 47029009871, attempt 2](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47029009871/attempts/2)
Image: `ghcr.io/airbus-a330/ospsd-team-2@sha256:1d947d9f9ae9601bfa74fca9a39223381ed6dd99afe14ad81830749e335919ef`

## Purpose

Retain the sanitized evidence from the successful Milestone 2 continuous
delivery run and bind the tested source, immutable image, two Render services,
health verification, Calendar smoke, and cleanup to one release candidate.

## Procedure

The protected workflow ran Build, Format, Tests, Infrastructure, image build and
container checks on the source SHA. It published the tested image once, resolved
its digest, deployed that digest to the agent and API services, required the
agent health check, then ran the canonical real-provider Calendar CRUD smoke and
cleanup against the API deployment.

The run's retained artifact was downloaded through the GitHub Actions API. The
artifact ID is `15683922547`, its name is `delivery-47029009871-2`, and its ZIP
SHA-256 is
`6c54303793699970061acd7df0deeb06946754d75fda017af77874348f27b59c`.

## Observed

- Every job and step in attempt 2 completed successfully.
- Both services used the same immutable image digest shown above.
- Agent deployment `dep-dc8eefvavr4c73bg238g` reached `live`; its health
  request returned HTTP 200 and `health: passed`.
- API deployment `dep-dc8eeoa9lscs7380k7bg` reached `live`. The smoke script's
  readiness gate and POST → GET → PUT → GET → DELETE → missing GET → repeated
  DELETE checks passed against the real Google Calendar path.
- Cleanup is `confirmed`; `reconciliation_required` is `false`.
- Render rejected the request-specific combined tag/digest reference with HTTP
  400 for each deployment. The workflow's documented one-time fallback to the
  canonical digest was accepted. This did not rebuild or change the artifact.

## Artifacts

- [API Delivery result](delivery.json) — SHA-256
  `f0a36ad694248abf51300e7a55000d45e6a31e451d2f1c551cf354f58e1e7cf7`
- [Agent Delivery result](agent-delivery.json) — SHA-256
  `11725103aeddbf45aa635cd07098781af83d6ba26fa74f3335b80d7297a5c892`
- The GitHub artifact also contains two generated Blueprint copies. They were
  inspected and contain the same digest, service configuration keys, and no
  secret values; they are reproducible from the versioned template and are not
  duplicated here.

## Result

PASS — exact-commit continuous delivery, both Render services, agent health,
real-provider Calendar CRUD smoke, and cleanup are verified.

## Limitations

This record does not prove the separate UI/agent end-to-end user journey,
production-model evaluations, load/capacity results, alert delivery, failure
rehearsal, database restore, external-user onboarding, or final GitHub Release.
Those requirements need their own retained records. The successful Calendar
smoke does not exercise Dropbox, S3, or Trello.
