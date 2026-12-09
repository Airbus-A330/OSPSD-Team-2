# Controlled Demo Day replay

[Download the silent MP4](kickoff-handoff-controlled-backup.mp4). It runs for 34 seconds and shows a rendered replay of a controlled authenticated Manual Kickoff run. It uses the actual workspace form and approval API with synthetic provider adapters. It contains no live provider records, credentials, or pilot activity.

The controlled run returned HTTP 200 at review with zero provider calls, then confirmed storage, issue tracker, and Calendar after approval. A second submission returned HTTP 409. Refresh returned HTTP 200 with the same confirmed outcome and no additional provider calls.

[Authenticated Manual Kickoff test](../../../tests/integration/test_manual_workspace.py) · [Demo Day run of show](../../HW3_MS3_DEMO_DAY.md)
