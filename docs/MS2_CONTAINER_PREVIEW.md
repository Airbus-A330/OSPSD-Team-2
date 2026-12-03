# MS2 shared image and local service preview

The shared Docker image now contains `app`, `agent_service`, and `interface`,
including the UI templates and static assets. One container runs one process.
`SERVICE_ROLE=api` is the default, preserving the existing Render Delivery path.
`agent` and `ui` require `MS2_LOCAL_PREVIEW=1` while real identity/approval
composition remains unfinished. This flag is an operator acknowledgement, not
an authentication control; do not expose preview services to the Internet.

| Role | Entrypoint | Container health probe |
| --- | --- | --- |
| api | `app.hosting:app` | `/readyz` |
| web | `app.hosting:app` (UI and API) | `/readyz` |
| agent | `agent_service.main:app` | `/healthz` |
| ui | `interface.web:app` | `/` (renders the real template) |

All roles use `PORT`, one worker, the non-root service user, and disabled access
logs. The agent health endpoint proves process availability only, not working
model credentials, API access, approval or provider connectivity.

## Build and verify without external writes

```bash
make container-build
make container-check
```

The existing API check is retained. The additional offline check starts both
MS2 roles through the actual image launcher, renders the UI, fetches static
assets, and checks that demo/test sources are absent. Docker networking is
explicitly disabled; no model or provider calls are made. Build CI runs both
checks so missing packages/assets cannot pass a source-only import check.

## Start the local three-service preview

Prepare three private environment files outside the repository. Do not commit
or print them. Use an isolated test account, never production data.

- API file: existing [hosted API configuration](HW3_DEPLOYMENT.md), including
  `CALENDAR_API_TOKEN`, Google credentials and selected storage/Trello settings.
- Agent file: `OPENAI_API_KEY`, approved `AGENT_MODEL`, and
  `AGENT_API_SERVICE_KEY` matching the API application token. Model requests
  incur usage; only starting the container and its health probe do not.
- UI file: `INTERFACE_API_TOKEN` matching the API application token. This is
  server-side configuration; do not paste secrets into browser forms.

Set these path/image variables to your real values, then start:

```bash
export MS2_IMAGE=ospsd-team2-issue68:local
export MS2_API_ENV_FILE=/absolute/private/path/api.env
export MS2_AGENT_ENV_FILE=/absolute/private/path/agent.env
export MS2_UI_ENV_FILE=/absolute/private/path/ui.env
docker compose -f infra/compose.ms2-preview.yaml up -d
```

Open http://127.0.0.1:8002. API and agent are available on loopback ports 8000
and 8001. The containers share the API's network namespace, so inter-service
HTTP stays on loopback and does not weaken the existing HTTPS validation rule.
No host-network mode is used. Every published port binds to `127.0.0.1`.

The agent's SQLite state uses a named volume at `/var/data`; ordinary container
recreation preserves it. This is local single-user persistence, not verified
multi-user database operation or backup/restore evidence. UI sessions remain
ephemeral. Recreate the whole stack together when replacing its image/network
namespace. Stop with:

```bash
docker compose -f infra/compose.ms2-preview.yaml down
```

Do not add `--volumes` unless you intend to delete retained agent state.

Manual UI confirmation can create real provider records; reconcile and clean
up only authorized test records. Agent proposals still cannot be approved for
real execution in this preview. Starting all three processes does not close
#94–#98's functional or readiness acceptance criteria.

## Cloud release boundary

This change does not provision cloud resources or change the existing Render
Blueprint/Delivery target. Delivery still deploys the API role only. Do not
publish the UI/agent by merely setting the preview flag on public Render services.
Before a full product release, integrate #96/#97 identity, per-user connections,
backend approvals, per-user reads and durable state; migrate smoke clients;
configure TLS/host/cookie policy and role-specific persistent resources; then
provision the separate services and retain end-to-end evidence for one commit
and image digest. That integration requires the owners' final contracts.
