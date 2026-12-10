# HW3 extra-credit evidence

Current results are in the [December 9 closure assessment](../verification/2026-12-09/README.md). The [launch-week Usage capture](../launch-week/product-usage-post-close.json) supersedes the earlier capture status. The team plans to show Usage and [unit economics](../../HW3_MS3_UNIT_ECONOMICS.md) during [live Demo Day](../../HW3_MS3_DEMO_DAY.md).

| Extension | Status | Record |
| --- | --- | --- |
| A second interface | Terminal client with automated same-API and approval checks, plus a local-process walkthrough | [second-interface.md](second-interface.md) |
| Usage statistics page | IMPLEMENTED — automated verification passed; post-close hosted aggregate capture retained | [usage-statistics.md](usage-statistics.md) · [post-close capture](../launch-week/product-usage-post-close.json) |
| Your agent manages your own work | COMPLETED — execution and outcomes reported by Nicolas Ollivier | [agent-manages-own-work.md](agent-manages-own-work.md) |
| Unit economics | Cost and price model grounded in launch activity, pilot costs, and explicit assumptions | [Cost analysis](../../HW3_MS3_UNIT_ECONOMICS.md) · [Live presentation](../../HW3_MS3_DEMO_DAY.md) |

## Historical Milestone 2 record

Base commit: `ba66a0c886d8bef6eb658b88ebca81ea872ce8dc` (`hw3-ms2-submission`)
Implementation branch: `hw3-ms2-extra-credits`; implementation commit `2500ea0675ad94c076d3d8abae4c8a7ec257fff2`

Verification on 2026-12-02 (local Windows, `uv run --locked`):

- `ruff format --check .`, `ruff check .`, `mypy .` (135 files) passed.
- `compileall` and imports of `app.main`, `agent_service.main`, `interface.web`,
  `interface.cli` and `app.usage_stats` passed.
- New focused tests: 24 CLI + 9 usage page + 17 usage statistics = **50 passed**.
- Full suite: **1373 passed, 3 skipped**. The same suite without the three new
  files: 1323 passed, 3 skipped, so nothing existing regressed.
- PostgreSQL suite (`tests/postgres_cases.py`) against a disposable local
  `postgres:16` container: **8 passed**, including the new usage migration case.
