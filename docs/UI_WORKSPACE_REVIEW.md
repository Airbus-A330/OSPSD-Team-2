# Kickoff Handoff workspace verification

Baseline `1fdd240c9a7eb526001ce46063c1034b6cc3e295`, on `hw3-ms2-submission`. The implementation branch is `codex/kickoff-workspace-redesign`. The supplied brief describes the visual direction; its attachment contains no separate mockup files.

## Functionality preservation matrix

Browser mutations use the same-origin `/action` form with a session CSRF token. Hosted actions use the current server-side application session. Provider connections, agent runs, proposals and execution outcomes remain authoritative in their existing backend stores.

| Capability and previous location | Actions and API/client boundary | Input, state and expected result | Workspace location and verification |
| --- | --- | --- | --- |
| Google sign-in and account lifecycle, bottom account panel | `sign_in`, `account_status`, `logout`; `sign_in`, `status`, `session_token`, `logout`; `/auth/google`, `/connections`, `/auth/logout` | Google credential, server-side session cookie, sanitized account state or signed-out/error state | Landing sign-in, Account status and sign-out. `test_web`, `test_clients`, identity integration |
| Provider connect and manage, bottom account panel | `reconnect`, `disconnect`, `target`; `authorize`, `disconnect`, `update_target`; `/connections/{provider}/authorize`, OAuth callback, connection DELETE and target PUT | Owned provider and optional Trello list ID; status reread after OAuth; errors preserve access boundaries | Connections. `test_web`, `test_clients`, `test_provider_oauth`, `test_user_api` |
| Storage selection, bottom account panel | `select_storage`, `connect_team6`, `disconnect_team6`; `select_storage`, `connection_set`, `authorize_bucket`, `disconnect_bucket` | Dropbox or Team 6, owner-bound revision, Google Cloud consent for a personal bucket and actionable setup state | Connections. `test_storage_selection`, `test_google_bucket_oauth`. Operator-provisioned Team 6 credentials remain supported |
| Manual form, first card | `review`, `reject`, `execute`, `new`, `manual_refresh`; local/demo `POST /workflows/project-kickoff`; hosted `/approved/manual-proposals` and existing approval/execute/status endpoints | Title, start/end with offsets, path, full document, issue title; form draft, review ID, per-step result, uncertainty and no replay | Manual Kickoff. `test_web`, `test_clients`, `test_manual_workspace`. Hosted direct writes are denied; the dedicated registration path reuses the approval store without a model call |
| Agent conversation, second card | `agent_submit`, `agent_refresh`; `submit`, `refresh`, `reset`; `/agent/requests`, `/agent/runs/{id}`, approval read | User message and owned conversation/run, clarification, read-only status and exact proposal | Assistant. `test_web`, `test_clients`, agent tests |
| Agent decisions, second card | `approve`, `reject_proposal`, `change`; `decide`; `/approved/proposals/{id}/approve`, `/execute`, and owned run cancellation | Proposal ID, digest and optional clarification; fresh approval after revision, accurate results or uncertainty | Assistant review and results. `test_web`, `test_owned_approval_flow`, `test_storage_selection` |
| Usage, header link | `usage`; `/usage/summary` via UI `/usage` | Signed-in aggregate counts, empty/error states | Workspace navigation. `test_usage_page` |
| Terminal interface, separate client | `status`, `usage`, `ask`, `continue`, `refresh`, `approve`, `reject`; same account and agent adapters | Current session, owned run and reviewed digest | Existing CLI. `test_cli` |

## Controlled verification and rollout

The browser walkthrough uses Edge at 1440 × 1000 and 360 × 800 with a
synthetic Google button, account adapter and agent responses. It checks
above-the-fold sign-in, keyboard focus, visible navigation, section state,
proposal review and approval, manual review and rejection, sign-out, page
overflow, and browser errors. Before and after captures cover landing,
connections, assistant and proposal review. The HTTP integration fixture
independently uses the real application routes and a verified test session to
exercise manual proposal registration, single-use approval, stale revision
rejection and uncertain outcomes without an LLM.

Deploy the API/web image together so the interface and the manual registration
route are compatible. No database migration or credential changes are
required. An image rollback restores the old interface and its previous hosted
manual limitation. Approval and progress rows already stored remain in the
existing tables. Reconcile uncertain provider outcomes before attempting a new
run. The shared provider contracts, CLI and OIDC configuration are unchanged.

## Hosted acceptance

Use authorized disposable provider accounts and fresh lowercase paths. Open the site in a fresh browser, check the landing screen on mobile and desktop, sign in, and connect Calendar, Dropbox and Trello. Set the Trello list and confirm Connections reflects the returned state. Run S1 in Assistant, revise the proposal, inspect the full document and target labels, approve the final version, and inspect actual provider records. Run S2 against that kickoff, exercise rejection and a controlled failure, and complete a Manual Kickoff separately. Switch to a linked Team 6 bucket, verify a stale proposal is refused, and complete a new kickoff. Inspect the actual bucket object, issue and event. Check Usage and repeat sign-in, OAuth return and sign-out. Use a separate account to confirm owner isolation, and run the terminal status and approval checks. Clean up the exact test records and retain sanitized evidence with the deployed revision. These steps require separate authorization for live writes.
