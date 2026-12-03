# Extra credit evidence (HW3 Milestone 2)

Base commit: `ba66a0c886d8bef6eb658b88ebca81ea872ce8dc` (`hw3-ms2-submission`)
Implementation branch: `hw3-ms2-extra-credits`; implementation commit `2500ea0675ad94c076d3d8abae4c8a7ec257fff2`
(record the exact-commit CI run once it completes)

| Extension | Status | Record |
| --- | --- | --- |
| A second interface (terminal client) | IMPLEMENTED — automated and local-process verification PASS | [second-interface.md](second-interface.md) |
| Usage statistics page | IMPLEMENTED — automated verification PASS; deployed screenshot and launch-week numbers pending | [usage-statistics.md](usage-statistics.md) |
| Your agent manages your own work | COMPLETED — execution and outcomes reported by Nicolas Ollivier | [agent-manages-own-work.md](agent-manages-own-work.md) |

Verification on 2026-12-02 (local Windows, `uv run --locked`):

- `ruff format --check .`, `ruff check .`, `mypy .` (135 files) passed.
- `compileall` and imports of `app.main`, `agent_service.main`, `interface.web`,
  `interface.cli` and `app.usage_stats` passed.
- New focused tests: 24 CLI + 9 usage page + 17 usage statistics = **50 passed**.
- Full suite: **1373 passed, 3 skipped**. The same suite without the three new
  files: 1323 passed, 3 skipped, so nothing existing regressed.
- PostgreSQL suite (`tests/postgres_cases.py`) against a disposable local
  `postgres:16` container: **8 passed**, including the new usage migration case.

## Remaining live steps

1. Retain the exact-commit CI run for the PR and record it here.
2. Deploy, then capture a screenshot of `/usage` and record real launch-week counts at Demo Day.
3. Add independent provider inspection only if the release owner elects to
   strengthen Nicolas's completed EC2 report; do not replace the reported result.
