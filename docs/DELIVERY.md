# Delivery and rollback

MS2 Delivery updates the existing API and agent services by digest. See
[MS2 runtime settings](HW3_DEPLOYMENT.md#ms2-release-configuration).

Retained HW2 evidence records an immutable
deployment with real-provider smoke/cleanup and a bounded faulty-release recovery
using the same Delivery path. Public contract unchanged; no dependency changes.
Use the existing [Dockerfile](../Dockerfile), [Blueprint](../infra/render.template.yaml),
and [deployment setup](DEPLOYMENT.md).

Leon Liu owns the direct Render account. Leon and Dorien Zhang integrated the
protected GitHub Actions/CD path so routine team deployments do not require
sharing Leon's provider credentials.

## One-time external setup

Leon Liu is the Render account owner. Platform state is protected by Render;
versioned configuration, artifact identity, and routine deployment changes are
shared through the protected GitHub/CD path described in
[DEPLOYMENT.md](DEPLOYMENT.md). The existing image-backed service is provisioned
from that Blueprint. Its image repository must be
`ghcr.io/airbus-a330/ospsd-team-2`: Render requires deploy requests to match the
configured repository. Keep Blueprint Auto Sync **off**. Delivery deploys a
digest to that same service through the Render API; it does not create resources
or change runtime configuration. Before any later Blueprint sync, regenerate
the applied Blueprint with the latest successful digest to avoid reinstating an
obsolete image. Retain each generated Blueprint as the image-selection record.

Repository administrators must establish these protections before delivery:

1. Protect `hw3-ms1-submission` and `hw3-ms2-submission`: require a teammate approval, current Build,
   Format, Tests and Infrastructure checks, and an up-to-date branch. Restrict
   direct pushes and bypasses. YAML alone cannot require reviewed merges.
2. Create GitHub environments `production` and `disposable`, restricted to the
   two deployment branches. Set required reviewers according to team policy. Reviewer
   gates may pause delivery but require no developer deployment commands.
3. Set `RENDER_SERVICE_ID`, `CALENDAR_BASE_URL` and protected `RENDER_API_KEY`. Use a separate authorized service and disposable test calendar for the disposable environment.
4. For the MS2 bootstrap or explicit manual rollback, set protected `MS2_SMOKE_SESSION_TOKEN` to a fresh application session for the dedicated user with a live Calendar connection. The session and connection must survive the deploy. MS1 uses its existing `CALENDAR_API_TOKEN`. Store provider secrets only in protected runtime configuration. Check environment and credential compatibility before rolling back to a different authentication contract.
5. Use a dedicated Render automation identity limited to Team 2's deployment
   workspace/resources. Render keys inherit owner access; they are **not**
   service-scoped. Do not use a personal key with unrelated workspaces. Record
   actual owner/scope, resolve unavailable finer permissions with Leon,
   and revoke/rotate after the exercise. Code only reads service/deployment data
   and creates deployments;
   it needs no resource deletion or runtime configuration updates.
6. GHCR publishing uses short-lived `GITHUB_TOKEN` with `packages: write` only
   in the artifact job. Other jobs receive only `contents: read`. Associate the
   package with this repository and allow Actions publishing. An owner must
   make the first secret-free package public, or separately configure a
   read-only registry pull credential in Render before first deployment.
7. Retain current, previous known-good and exercise digests and their SHA tags
   through submission review; exclude them from registry garbage collection.

PR jobs have no deployment environments/secrets and use `pull_request`, never
`pull_request_target`. Delivery triggers only on deployment-branch pushes or
authorized dispatch on either deployment branch; other refs skip all jobs. Store credentials
as environment secrets, never repository-wide secrets. Branch/environment
protections also prevent unreviewed workflow changes from obtaining them.

## MS2 branch and shared service

Pushes to either `hw3-ms1-submission` or `hw3-ms2-submission` use the same
protected `production` environment and its existing Render service. Both branches
share the `calendar-delivery` concurrency group. They are not separate live
environments: the next successful deployment replaces the currently served image.
Coordinate merges across both branches while collecting same-image swap evidence.
The feature PR itself does not deploy; merging this workflow change into MS2
triggers checks, image publication and deployment for that merge commit.

Before merging, an administrator must confirm that the GitHub `production`
environment's deployment-branch policy allows `hw3-ms2-submission` as well as MS1
(and likewise `disposable` if dispatching there). Keep existing reviewer gates,
secrets and service variables. This workflow change does not edit platform policy.
A blocked environment requires that configuration change, not removing protection.

The shared Dockerfile packages the API, agent, and web interface. `SERVICE_ROLE`
selects the process from the same immutable image. MS2 Delivery deploys the
agent service first and requires its `/healthz` response, then deploys the API/web
service and requires `/readyz`, Calendar CRUD smoke, and cleanup. The successful
release-candidate run used one digest for both Render deployment IDs; see the
[retained record](evidence/release/2026-12-02/README.md).

Calendar smoke does not certify the full authenticated UI → agent → API journey
or the three-provider workflow. Those require their separate evidence records.
For a configuration-only Team 3/Team 6 storage comparison, retain the same image
digest across the configuration change and clean each exact provider record.

## Unattended MS2 Calendar smoke on production

The protected Delivery job can exchange its GitHub OIDC assertion for a
15-minute Calendar-only application session. The web login remains valid for
one hour. Google Calendar authorization for the test identity is separate from
both sessions.

1. **Provision the account.** Use a dedicated Google testing account. Create an empty secondary Google Calendar owned by that account. Copy its **Calendar ID** from Google Calendar → Settings → the test calendar → Integrate calendar. On the [production site](https://ospsd-team-2-5ogi.onrender.com/), sign in with that account, connect Calendar with the same account and confirm `calendar · connected`.
2. **Bind the account on Render.** On the API/web service, set `MS2_SMOKE_USER_ID` to the dedicated account's internal 32-character user ID. A database operator can look it up using the verified Google subject for that sign-in with a parameterized read of `SELECT user_id FROM users WHERE google_subject = $1`. Set `MS2_SMOKE_CALENDAR_ID` to the full secondary ID ending in `@group.calendar.google.com`. Set `MS2_SMOKE_OIDC_ENABLED=1`. Keep the settings off the agent service. Session exchange defaults to disabled.
3. **Bootstrap and protect the release.** Use the existing manual Delivery path with a fresh dedicated session to deploy the first compatible image. Require review on changes to the submission branch and its workflow, and restrict the GitHub `production` deployment environment as described above. In that environment only, set the Actions **variable** `MS2_SMOKE_AUTH_MODE=oidc`. Leave `disposable` in manual mode.
4. **Prove the cutover.** Run two independent production Deliveries of a reviewed, compatible digest. For each, retain both service deployment IDs and the digest, plus the API evidence with `smoke_auth=oidc`, `smoke=passed`, `cleanup=confirmed` and `session_revocation=confirmed`. Only then remove `MS2_SMOKE_SESSION_TOKEN`. A PR check exercises controlled boundaries. These two protected runs establish production acceptance.
5. **Recover or roll back.** A failure at `github_oidc` means the runner could not obtain the assertion. At `ci_session_exchange`, check the API revision and feature setting (404), trust claims (401), reused assertion (403) or identity/connection/key availability (503). At `calendar_smoke`, check the test account's connection and write access to the configured calendar. Inspect event cleanup before retrying. For a rollback to an older digest, explicitly select `MS2_SMOKE_AUTH_MODE=manual` and issue a fresh dedicated session before dispatch. To disable outstanding CI access immediately, turn off the Render feature setting and apply it.

Only the deploy job may request an assertion. The API accepts GitHub's RS256
signature for the production audience, repository ID, MS2 branch, Delivery
workflow, environment and allowed trigger. The server selects the user and
calendar. Each assertion is redeemable once across API instances. Its session
permits create, get by ID, replace and delete on the disposable calendar.
GitHub masks both credentials. Delivery retains the run ID, attempt and source
revision in its evidence. OIDC mode fails closed on exchange or revocation failure.

**Google authorization lifetime.** The provider requests offline access at
consent and refreshes expired Google access tokens using the test account's
encrypted connection. The Google project owner should check the consent screen's
audience and publishing status before cutover. For an external project in
Testing, Google's refresh token for Calendar scopes normally expires after seven
days. If consent expires or is revoked, sign in as the dedicated account and
choose **Calendar → Reconnect**. OIDC removes the per-run browser login. Google
can still require renewed consent. [Google OAuth expiration rules](https://developers.google.com/identity/protocols/oauth2#expiration)

## Normal release and failure behavior

[Delivery](../.github/workflows/delivery.yml) calls the same Build, Format,
Tests and Infrastructure workflows on the exact merged SHA. All must pass
before building. Tests explicitly runs the tagged shared conformance suite
through controlled Python and HTTP implementations. Infrastructure schema
validation runs on every PR, including all infrastructure changes, avoiding
pending required checks from path filters. This does not apply IaC or replace
Render's workspace-aware bootstrap validation/change preview.

The artifact job builds the existing linux/amd64 image **once**, tagged with
the source SHA, then runs `make container-check` against it. It pushes that same
image and resolves its registry digest. Deploy receives the digest; Render
pulls it without rebuilding. Runtime secrets/config stay outside the image.
A rerun can yield a different digest for the same SHA; retained **digests** are
authoritative for rollback. Never rebuild a known-good release to restore it.

The script sends `imageUrl` to Render's [create-deploy API](https://api-docs.render.com/reference/create-deploy).
It accepts `201 Created` and `202 Queued`. Requests first use a unique
`delivery-<UUID>` tag on the digest-qualified reference, for example
`registry/repository:delivery-<UUID>@sha256:<digest>`. The digest still selects
the same published bytes; this does not build/publish a second image or require
creating that tag in the registry. If Render rejects that combined reference
shape (for example with `400`/`422`), the script retries once with the canonical
digest-only reference.

When the response includes an ID, the script monitors it directly. An empty or
ID-less `202` instead triggers bounded discovery through Render's paginated
[deployment list](https://api-docs.render.com/reference/list-deploys), matching
only the exact request-specific `image.ref`. Discovery and ID polling share the
same 15-minute deadline. The script never resubmits the POST, selects the latest
deployment, or treats an older/concurrent deployment of the same digest as its
own. It checks every page before selecting a unique match. Multiple matching
IDs fail as ambiguous; a missing match waits until the deadline.

Render must preserve the full submitted image reference in `image.ref` for
ID-less discovery. Missing/normalized metadata is not sufficient proof of
identity. If discovery fails or the acknowledgment is lost, inspect Render
before retrying: the accepted request can still proceed independently. Evidence
retains `request_image`, `deployment_tracking` when known, any ambiguous
`candidate_deploy_ids`, and `reconciliation_required: true`. Use that exact
reference to locate and reconcile the queued deployment; do not deploy another
revision while its outcome is unresolved. This flag is cleared only after the
identified deployment's smoke and cleanup pass. Live verification must confirm
Render accepts and preserves the digest-qualified correlation reference.

Render `live` only proves platform health. The GitHub deployment job remains unsuccessful until
real smoke and cleanup pass. A Render `live` deployment can therefore have a
**failed** Delivery result. There is no automatic rollback or traffic isolation.

Smoke waits up to five minutes for `/readyz` to handle Free-plan cold starts,
then checks POST → GET → PUT → GET → DELETE → missing GET and repeated DELETE,
including shared fields, stored instants, statuses and missing-event errors.
It uses the hosted API and real Google provider with no dependency overrides.
Before deploying, the script verifies that the smoke origin matches Render's
canonical service URL, preventing a healthy different service from certifying
the candidate. Use that canonical URL rather than a custom-domain alias.
It always attempts cleanup for a returned ID, even when other create response
fields are malformed, and confirms missing GET. Writes are never retried.
A lost/malformed create response without an ID has an unknown outcome: the
calendar owner must find the uniquely named `OSPSD delivery smoke ...` event
on the test calendar and delete it. Unknown/failed cleanup cannot mean success.

Release and rollback share `calendar-delivery` concurrency with cancellation
disabled for running jobs. GitHub keeps one running and one pending run; a
newer pending run can replace an older one. This is not FIFO. Pause merges and
clear pending releases before rollback so a later run cannot supersede recovery.
Avoid Render manual deployment, Blueprint sync or another automation while a
delivery runs. Emergency cancellation can leave Calendar data or a running
Render deployment; reconcile both before resuming.

## Rollback

Before restoring a digest that predates selectable storage, follow the [kickoff drain and revision invalidation procedure](STORAGE.md#approval-destinations-and-rollback). Complete the drain before replacing either service.

1. Pause merges. Wait for the running Delivery and cancel obsolete pending runs.
2. Download the last successful `delivery-<run>-<attempt>` artifact. Require
   `outcome: successful`, `smoke: passed`, `cleanup: confirmed`. Record its exact
   `image` digest and the source SHA from that successful run. Latest Render
   `live` alone is not proof of a known-good release.
3. Confirm the digest remains in GHCR. Check runtime configuration compatibility;
   image rollback does not restore env values. If changed, restore reviewed
   configuration separately in protected Render settings without exporting it.
4. Actions → Delivery → Run workflow: select `hw3-ms1-submission` or `hw3-ms2-submission`, paste
   the retained digest reference, select `production` (or `disposable` for the
   exercise) and approve the environment if required. Dispatch never rebuilds.
   Use the integrated workflow revision. GitHub must know the workflow on the
   default branch for the Run workflow UI; arrange reviewed workflow registration
   with the repository administrator.
5. Require the **same smoke and cleanup**. Retain the rollback evidence with
   the original successful and failed runs. Update the applied Blueprint image
   record before later IaC sync. Resume merges after verifying the restored digest.

**Code/config rollback does not undo writes already made to Google Calendar.**
Inspect ambiguous writes and clean up only test-owned events. Never replay a
failed create blindly. Revoked/expired OAuth needs reauthorization, not an image
rollback. Manual production dispatch must select a proven known-good digest;
it can otherwise promote an unverified digest, so protected reviewers must
check the prior successful evidence.

## Authorized disposable faulty-release exercise

This is a procedure, **not execution evidence**. Obtain explicit authorization
to publish, deploy and inject a bounded failure first. Use only the confirmed
disposable service/calendar. Do not weaken normal required checks.

1. Dispatch a known-good retained digest to `disposable`. Require smoke and
   cleanup success and download its artifact.
2. In a temporary directory prepare a two-line faulty Dockerfile:
   `FROM <known-good-digest-reference>` and
   `CMD ["python", "-c", "raise SystemExit('intentional disposable startup failure')"]`.
   It inherits the same app/UID. Build once for linux/amd64, push with a unique
   exercise tag to the **same** GHCR repository, and retain the actual registry
   digest and Dockerfile. This explicitly authorized exercise artifact should
   fail the normal container check; it is not a normal merge release.
3. Dispatch its digest to `disposable`. Expect Render's health gate to fail
   (Render may keep the old instance serving). Confirm a failed Delivery for
   the requested deploy ID; never accept a smoke against the old instance as
   candidate success. Retain failure evidence. If polling times out first,
   inspect Render and wait/cancel that exact deployment before recovery so it
   cannot overwrite the restored revision later.
4. Dispatch the original known-good digest back to `disposable`. Require the
   same smoke and confirmed cleanup. Record restoration of the exact digest,
   resource identities and absence of remaining smoke data.
5. Retain all three run artifacts before their 90-day expiry. Follow the dated
   resource-retention decision in [OPERATIONS.md](OPERATIONS.md) for disposable
   teardown.

## Evidence

Use [the evidence checklist](evidence/delivery/README.md). Every attempted deploy
uploads sanitized `delivery.json` and generated `delivery.yaml` on success or
failure for 90 days. JSON identifies image digest, workflow SHA/run, returned
Render deploy ID, request-specific image reference, tracking/reconciliation
state, platform status, smoke, cleanup and final outcome. On rollback
`workflow_sha` identifies the tooling revision; use the original successful run
to identify the image's source SHA. Reports omit secrets, event IDs and payloads.
Retain actual successful/failed/restored run URLs and downloaded artifacts for
submission, plus owner/reviewer coordination and cleanup confirmation. Controlled
tests do not establish live deployment or rollback evidence.

Failure diagnostics include a fixed stage, numeric HTTP status when a response
was received, and a fixed error category in both the CLI error and JSON evidence.
During polling, `deploy_status` records the last recognized platform status. A terminal Render failure produces `render_deploy_failed`; exhausting the poll deadline produces `timeout`. HTTP 200 on a lookup only confirms that the status was retrieved.
A fallback request also preserves `initial_deploy_http_status`. A transport
failure reports no HTTP status for that stage, rather than reusing a prior
successful response. Response bodies, headers and exception messages are never
included. These fields diagnose future runs; they cannot recover details omitted
from older evidence.

The final Milestone 2 release revision is
`2265f9de57b40047acf0568b2424a5abc750a270`, verified by
[Delivery run 47034869801](https://github.com/Airbus-A330/OSPSD-Team-2/actions/runs/47034869801).
Its [sanitized retained evidence](evidence/release/2026-12-02/README.md) records
the immutable digest, both Render deployment IDs, service health, Calendar CRUD
smoke, and cleanup.
