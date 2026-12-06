# Cloud Storage integration (#82)

## Dependencies and selection

The API service installs Team 3's Dropbox and Team 6's S3 implementations as
Python packages. It does not call either team's hosted API or contain a copy of
provider code. The
workflow-facing boundary is `cloud_storage_api.DocumentStorage` and its
`FileInfo`, not Team 3's older `Client` interface or Dropbox SDK types.

| Package | Repository / package directory | Verified tag | Resolved commit | Package version |
|---|---|---|---|---|
| `cloud-storage-api` | [authoritative contract](https://github.com/Dayana20/ospsd26-cloud-storage/tree/0.3.1/src/cloud_storage_api) | `0.3.1` | `664afc92f7cc0b2ee51cde6ddfa088cc3b37206c` | `0.2.0` |
| `dropbox-client-impl` | [Team 3 implementation](https://github.com/Shreyas191/OSPSD-Team-3/tree/v0.3.0/src/dropbox_client_impl) | `v0.3.0` | `fde60d4fb648df6defb918ff815fe940c525adc7` | `0.1.0` |
| `cloud-storage-client-api` | [Team 3 internal dependency](https://github.com/Shreyas191/OSPSD-Team-3/tree/v0.3.0/src/cloud_storage_client_api) | `v0.3.0` | `fde60d4fb648df6defb918ff815fe940c525adc7` | `0.1.0` |
| `storage-service` | [Team 6 implementation](https://github.com/FaizalJnu/OSPSD-TEAM-6/tree/v0.2.0) | `v0.2.0` | `b021b36f6084f3246cdd8ce628fa7380faad1876` | `0.2.0` |

Tags were checked against Git refs, not inferred from package versions. All
three support Python 3.12. Root `tool.uv.sources` explicitly locates the
transitive `cloud-storage-client-api`: a consumer cannot rely on the dependency
repository's workspace source settings. `uv.lock` records exact commits and
hashes, including Dropbox SDK `12.2.5`. Existing locked packages were retained.
The existing Docker build installs these runtime dependencies via
`uv sync --locked --no-dev --no-editable`; no delivery changes are needed here.

Candidate review (2026-11-16):

- Team 3's default `main` contains the earlier interface. Tagged `v0.3.0`
  exports `DropboxDocumentStorage(DocumentStorage)` and is the selected release.
  Its package README, metadata, authentication code, exports, implementation,
  and `test_document_storage.py` were inspected before integration.
- [Team 1](https://github.com/Dayana20/sandbox/tree/v1.1.0) has no `[project]`
  metadata at its latest tag `v1.1.0`; its `app` package also collides with
  ours. It exposes a local `upload`/`FileResource` contract rather than this
  shared contract. It is not selected or adapted locally.
- [Team 6](https://github.com/FaizalJnu/OSPSD-TEAM-6/tree/v0.1.0) declares
  Python `>=3.13`, FastAPI `>=0.142.2`, and Uvicorn `>=0.54.0`, incompatible
  with our Python/FastAPI/Uvicorn pins. This tag uses its own `StorageClient`
  rather than `DocumentStorage`. It is not selected or patched locally.

These candidate compatibility findings are reproducible without credentials:
check out those exact tags, inspect `pyproject.toml`, and compare Team 1's
`app/providers/base.py` and Team 6's `src/storage_service/storage/base.py` with
the authoritative contract. No mismatch was found in Team 3's exercised
create/download/conflict path. Other operations are not claimed verified.
No external issue or message has been submitted on another team's behalf.

Rechecked for #84 on 2026-11-17: those are still the latest published tags.
[Team 1's tagged interface](https://github.com/Dayana20/sandbox/blob/v1.1.0/app/providers/base.py)
defines `upload(path, content) -> FileResource` under its top-level `app`
namespace, not shared `DocumentStorage.create(path, content) -> FileInfo`.
[Team 6's tagged interface](https://github.com/FaizalJnu/OSPSD-TEAM-6/blob/v0.1.0/src/storage_service/storage/base.py)
defines `put(key, stream, content_type)`, which creates **or overwrites**, rather
than the shared create-only operation. Thus renaming a method or ignoring the
Python constraint would not establish compatible semantics. Either team needs
a compatible, installable release/adapter behind the shared contract before
#84's genuine different-team swap can be verified. Controlled workflow mode is
not a substitute. No upstream package or dependency constraints were modified.

## Construction and credentials

Set `STORAGE_IMPLEMENTATION=team3` for Dropbox or `team6` for S3 explicitly.
This selector follows the existing `os.environ` configuration pattern.
Missing, blank, misspelled, or unsupported values fail before credential loading.
There is no fallback to another account, provider, or in-memory implementation.

`app.storage_composition.get_document_storage` is a FastAPI generator dependency
yielding `DocumentStorage`. It constructs Team 3's `DropboxDocumentStorage` over
Team 3's authenticated client. Credentials come from Team 3's existing
[authentication setup](https://github.com/Shreyas191/OSPSD-Team-3/blob/v0.3.0/src/dropbox_client_impl/README.md#authentication-oauth-20):

| Runtime input | Purpose |
|---|---|
| `DROPBOX_APP_KEY` | Dedicated test-account app key |
| `DROPBOX_APP_SECRET` | App secret, supplied externally |
| `DROPBOX_REFRESH_TOKEN` | Test-account refresh token, supplied externally |
| `DROPBOX_TOKEN_FILE` | Optional local credential-file path; default `.dropbox_token.json` |
| `DROPBOX_ACCESS_TOKEN` | Upstream short-lived local-development fallback |

Use refresh-token environment configuration in hosting. Team 3 resolves the
refresh-token environment value first, then its token file, then the access
token fallback; incomplete refresh-token configuration fails rather than using
the fallback. Its auth module loads `.env` on import. Keep these inputs outside
Git; `.env` and the default Dropbox token file are ignored. Local custom token
files should live outside the checkout. Required scopes and one-time local
OAuth setup are documented in Team 3's README. Do not run interactive login
inside the deployed API. Constructor credential failures are sanitized
`ProviderUnavailableError` before any storage write; retrying setup alone is safe.

Construction makes no provider call. The factory disables the SDK's built-in
5xx and 429 retries through public `clone` arguments and closes its shared
session on normal completion or failure. All SDK-specific construction stays
in this file. To add a second conforming team later, add its package and a
selector branch here; workflow code continues to consume `DocumentStorage`.
The Team 6 S3 configuration is documented below. Hosted swap evidence requires a live walkthrough.

## Workflow handoff and errors

The workflow owner can inject `DocumentStorage` using
`Depends(get_document_storage)` and call
`create_document(storage, path, content)` from `app.storage`. That helper
uses the shared create operation and maps adapter errors to Team 2 outcomes. It creates once
and returns `FileInfo`. For example, saving a fixed UTF-8 meeting summary at
`/hw3-meeting-<stable-workflow-id>.md` returns the document path, size, and revision
for the combined result. The actual scenario and route belong to the workflow
workstream; no new public HTTP route is introduced by #82.

FastAPI resolves generator dependencies before entering the route. If injected
this way, storage construction is a preflight: a configuration/credential error
leaves all workflow writes not attempted. The composed error handler must
attribute that failure to storage setup, separately from a failed create call.

| Shared storage failure | Team 2 error/code | Outcome / recovery |
|---|---|---|
| Invalid request, invalid operation, file too large | `InvalidInputError` / `invalid_input` | Failed; correct input |
| Existing destination | `StorageConflictError`; workflow HTTP 409 / `conflict` | Failed create; inspect existing metadata/content, never infer success |
| Missing resource | `NotFoundError` / `not_found` | Failed; inspect configuration/path |
| Confirmed permission denial (Dropbox) | `PermissionDeniedError` / `access_denied` | Failed; correct access |
| Provider error, unavailable, or other shared storage error | `StorageWriteUncertainError` / `provider_error` | Uncertain; reconcile before retry |

Every write error has `retryable=false`. HW1 has no dedicated conflict member,
so `StorageConflictError` retains `invalid_input` internally while the composition
endpoint exposes the shared Storage contract's narrower 409 `conflict` result.
File-size and malformed-path failures remain `invalid_input`. Provider error text
is discarded. Unexpected programming errors propagate rather than being
disguised as contract failures. `StorageWriteUncertainError` subclasses the
existing `ProviderFailureError`, allowing the workflow to distinguish uncertainty
without exposing Dropbox types. The ordinary shared Calendar HTTP contract is
unchanged. The composed route must render its own approved step-aware messages;
the existing Calendar handlers contain Calendar-specific messages.

Storage runs first. If it fails, report it as failed or uncertain and leave
Issue Tracker and Calendar not attempted. If Storage succeeded and Issue Tracker
fails, retain its `FileInfo`; if Calendar fails last, retain both earlier results.
Do not rerun completed steps. Neither this helper
nor the shared storage contract persists workflow progress or provides a global
idempotency key. The workflow owner must preserve that state for reconciliation.

A stable path and create-only semantics prevent overwrites and autorenamed
duplicates. They do not prove exactly-once workflow execution: a timeout can
leave the expected file present even though creation raised. Inspect
`get_metadata(path)` and `download(path)` before deciding whether the content
belongs to the original request; never turn every conflict into success or
retry with a fresh random path. There is no automatic rollback or retry here.

## Verification

`tests/test_storage.py` covers shared results, every shared error category,
sanitization, no write retries, and unexpected-error propagation.
`tests/integration/test_storage_package.py` exercises the installed Team 3
package and shared contract with controlled SDK responses, exact byte
roundtrip, invalid paths/configuration, credential failure, session cleanup,
and a committed write with a lost response followed by a conflict. It also
constructs the real package with a controlled token while forbidding network
access. These tests run in ordinary `make test` / `make check`.

Local verification on Windows / Python 3.12.10 / uv 0.12.17 (2026-11-16):

- `uv lock` and `uv sync --locked`: succeeded, all three Git packages built.
- `make check`: passed; Ruff format checked 61 files, Ruff lint passed, mypy
  checked 61 source files, pytest reported **942 passed, 2 skipped**, and both
  compilation and `app.main` import passed. The skips are the two opt-in live
  tests. Pytest reported one Starlette/AnyIO deprecation warning.
- `make conformance`: **54 passed**, with the same deprecation warning.
- `git diff --check`: passed.
- Container build/check not run: Docker is unavailable on this host. No
  infrastructure or delivery configuration was changed.

After explicit authorization to write to the dedicated test account, set the
external credentials above and run:

```bash
STORAGE_IMPLEMENTATION=team3 RUN_LIVE_STORAGE=1 uv run --locked python -m pytest tests/live/test_storage_workflow.py -q -s
```

This opt-in test creates a uniquely named root-level Markdown document, checks
metadata and exact downloaded bytes, verifies duplicate creation is refused,
then deletes a confirmed creation and checks absence. An uncertain creation is
left for manual reconciliation at the path printed by the test. Do not rerun
until that path has been inspected. This package-level check is separate from
deployed API verification; it does not claim to demonstrate all three verticals.

Provider-backed package verification passed on 2026-11-16 after the user
authorized test-account writes and completed the package's OAuth login:

```text
uv run --locked --env-file .env python -m pytest tests/live/test_storage_workflow.py -q -s --tb=no
1 passed, 7 warnings in 5.57s
```

`RUN_LIVE_STORAGE=1` was supplied externally. The run used the configuration
selector and actual Team 3 package against Dropbox. It confirmed creation,
provider metadata, exact downloaded bytes, duplicate refusal with unchanged
content, deletion, and subsequent absence. The seven warnings were Dropbox
SDK `datetime.utcnow()` deprecations. OAuth credentials were saved locally;
both `.env` and `.dropbox_token.json` were confirmed ignored by Git. No secret
or account identity is retained in this evidence.

This satisfies the provider-backed storage check. The fixed workflow, configured
Team 3 construction, and controlled failed-step behavior are also covered by the
automated composition suite. The hosted three-provider request and Faisal's
external review are recorded in [HW3_DEPLOYMENT.md](HW3_DEPLOYMENT.md) and
[DESIGN.md](DESIGN.md#external-design-review--faisal-team-6). A genuine
configuration-only swap to another team's storage package remains the evidence
limit.

## Team 6 v0.2.0 integration

The v0.1.0 compatibility findings above are historical. Team 6 v0.2.0 adds a
shared `DocumentStorage` adapter, supports Python 3.12, and makes its HTTP server
dependencies optional. The service installs the base package without its server
extra and calls the public `storage_service.wiring.document_storage_from_env`
constructor. No partner source is copied or patched.

Team 6 construction requires `STORAGE_BACKEND=s3`; memory, missing settings,
and whitespace-only credentials fail before construction, with no Dropbox
fallback. Upstream configuration errors are sanitized. Construction does not
contact the bucket, so it does not prove provider access.

| Runtime input | Required value / purpose |
|---|---|
| `STORAGE_IMPLEMENTATION` | `team6` |
| `STORAGE_BACKEND` | `s3`; memory is deliberately rejected |
| `S3_ENDPOINT` | S3-compatible HTTPS endpoint |
| `S3_REGION` | Region identifier for that endpoint |
| `S3_BUCKET` | Existing dedicated test bucket |
| `S3_ACCESS_KEY` | Test-account access key, supplied externally |
| `S3_SECRET_KEY` | Matching external runtime secret |
| `MAX_UPLOAD_BYTES` | Optional positive integer; upstream defaults to 1 GiB |

### Upstream limitations

- Creation uses check-then-put rather than an atomic create-if-absent. Sequential
  duplicates are rejected, but concurrent creates at one path can race.
- The boto3 client uses standard retries with `max_attempts=3`, a 5-second
  connect timeout, and a 60-second read timeout. The application invokes
  `create` once, but that does not guarantee one outbound write attempt.
- The public adapter exposes no close/context-manager method for its S3 client.
  The service does not reach into private SDK state to change lifecycle or
  retry behavior.
- Real S3, container deployment, and hosted swap evidence are not retained by
  this change. Uncertain results remain non-retryable at the workflow boundary
  and require provider reconciliation before resubmission.

### Automated and opt-in verification

`tests/integration/test_team6_storage_package.py` uses the installed Team 6
adapter and controls only boto3 calls. It verifies exact bytes, nullable IDs,
duplicate refusal, configuration rejection, sanitized errors, constructor
network isolation, and unchanged workflow success/partial-failure behavior.

After authorization for disposable bucket writes, supply the settings above:

```bash
STORAGE_IMPLEMENTATION=team6 RUN_LIVE_STORAGE=1 uv run --locked python -m pytest tests/live/test_storage_workflow.py -q -s
```

The opt-in test verifies create/read/conflict/delete. Do not run it against a
production bucket or treat it as hosted three-provider evidence.

### Configuration-only hosted swap

1. Build and deploy one image containing both packages; retain its commit,
   digest, and deployment ID.
2. Run the hosted workflow with `STORAGE_IMPLEMENTATION=team3`, inspect the
   exact Dropbox record, and clean up the created records.
3. Keep the image digest and Calendar/Trello settings unchanged. Change only
   storage selection and the external Team 6 S3 settings.
4. Run a fresh workflow, inspect the exact S3 bytes and the other two provider
   records, then clean up only those records.
5. Retain both sanitized reports with the shared image digest. If either write
   is uncertain, stop and reconcile rather than replaying the whole workflow.


## Kickoff path casing

The kickoff request accepts only paths unchanged by Python `str.lower()`.
Uppercase/titlecase paths are rejected before provider setup with 422 and a
lowercase-path instruction; the service never silently rewrites a destination.
This prevents ASCII case-only variants from creating distinct S3 documents while
Dropbox would conflict. Repeating an accepted path still yields 409 on conflict.
This does not promise identical Unicode normalization/case-folding across
providers or atomic concurrent creation. Existing mixed-case files are not
renamed or migrated; inspect them before submitting a lowercase replacement.

### Link a Team 6 bucket to a signed-in user

For the browser's **Connect Google Cloud** button, set the five `S3_*`
settings on the API service for the intended user's Google Cloud test bucket.
Set `TEAM6_BUCKET_OWNER_ID` to that user's stable Team 2 user ID (the
`owner` in `connection_sets`, not the rotating connection-set ID). Verify
ownership before assigning the bucket. Use the current ID from the user's
**Bucket setup details** to identify the database row. For a Team 6 selection,
strip the `team6.` prefix when comparing with the raw `set_id` column.

The button saves an encrypted connection for that owner. It does not switch
the user's kickoff preference or test cloud write permissions. Removing the
environment assignment stops new links. To revoke an existing link, also
disconnect the account or use the operator unlink command below. Before
reassigning a bucket to another owner, remove the previous owner's grant.

For the signed-in workflow, provision the user's own bucket once. An operator
with access to the API database runs the following in the API environment.
Verify the intended owner and their bucket first. The owner can obtain their
current non-secret connection-set ID from the authenticated connections response
or from the account panel after choosing Team 6 and selecting **Save storage choice**.

Supply the five `S3_*` settings from the Team 6 configuration table above for
that user's bucket through a private operator environment. For Google Cloud
Storage use its S3-compatible endpoint and the bucket's authorized HMAC key pair.
Never paste private keys into chat, the UI, or a PR.

```sh
python -m app.provision_team6 CURRENT_CONNECTION_SET_ID
```

The command stores credentials encrypted, bound to that owner. Refresh account
status in the browser to see the linked bucket name. Provisioning does not test
bucket permissions or switch the user's choice. To rotate keys, rerun with
fresh values and the current connection-set ID. To remove the grant, run the
same command with `--unlink`. If the removed grant was selected, execution
stops until the user chooses Dropbox or gets a new bucket connection.

### Approval destinations and rollback

The approval card records the owner's storage destination at proposal creation.
For Dropbox it shows a masked account ID when available, with a connection
reference for older grants. For Team 6 it shows the linked bucket name. The
document path appears on the same card. A switch or relink requires a fresh
proposal. Reopening an existing proposal retains the original label.

Team 6 v0.2.0 uploads and then reads metadata before returning from
`DocumentStorage.create`. The shared adapter may report permission denied or
not found at either phase. Team 2 treats these outcomes as uncertain and
non-retryable for that adapter. Inspect the exact object path using the
approved account before attempting another write. A confirmed create-only
conflict or local validation error retains its existing outcome.

Before restoring an API or agent image that predates storage selection:

1. Pause inbound kickoff submissions, approvals, executions and connection
   changes for all replicas (including direct API/agent clients). Pause bucket
   provisioning. Drain active requests before stopping the current workers.
   A storage request already sent can finish. Inspect durable progress and
   reconcile any uncertain write directly at the approved destination.
2. In the API's shared database, invalidate the revisions of owners currently
   using Team 6 and clear that selection in one transaction while traffic is
   paused. Keep credentials and approval history. Run the following only on
   the intended database after verifying the affected count.

   ```sql
   BEGIN;
   SELECT COUNT(*) FROM team6_storage_selections;
   DELETE FROM connection_sets
     WHERE owner IN (SELECT owner FROM team6_storage_selections);
   DELETE FROM team6_storage_selections;
   COMMIT;
   ```

3. Restore both services to the reviewed prior digest. Verify health and confirm
   an affected account gets a fresh revision and must submit a new proposal
   for Dropbox before resuming traffic. A Team 6 revision issued by the fixed
   version also fails the old image's exact-ID lookup even during a mixed-version
   rollout. Preserve the previous approval's recorded outcome; never replay it.
