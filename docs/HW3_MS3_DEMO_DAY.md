# Kickoff Handoff Demo Day

The team selected the [controlled Manual Kickoff recording](evidence/demo-day/kickoff-handoff-controlled-backup.mp4) for submission. The live run of show below is retained as the original plan. [Recording notes](evidence/demo-day/README.md) · [Separate hosted verification](evidence/verification/2026-12-08/README.md)

**Wednesday, December 9, 2026.** Nick presents the problem, traction, and unit economics. Leon drives the kickoff and answers delivery questions. Proposed joint rehearsal is **Tuesday, December 8, 11:30 a.m. Eastern**, pending Leon’s confirmation.

## Three-minute run of show

| Time | Speaker | Action and talk track |
| --- | --- | --- |
| 0:00–0:22 | Nick | Open on the workspace. “A student team lead needs one kickoff meeting, a shared agenda and a follow-up card. Kickoff Handoff lets them review all three changes together and see what landed in each tool.” |
| 0:22–0:55 | Leon | Paste the prepared S1 prompt into Assistant. Expand the proposal. “Here are the meeting time, agenda path and contents, and Trello card. I can review the exact changes before anything is created.” |
| 0:55–1:44 | Leon | Approve once. When the app reports completion, show the three per-step outcomes and at least one preopened provider tab. If the time allows, refresh the recorded result. “Here’s what landed. Refreshing gives us the recorded status.” |
| 1:44–2:18 | Nick | Open the staged [Usage page](https://ospsd-team-2-5ogi.onrender.com/usage) tab. Point to Requests, Approved Changes, and Sessions Over Time. “Our dated launch capture had four requests across four conversations, and none had an approved change that completed. We can’t yet count repeat users or score either timed target. The Calendar dashboard was dominated by deployment checks.” |
| 2:18–2:43 | Nick | Show the [unit economics](HW3_MS3_UNIT_ECONOMICS.md) comparison. “The team recorded zero charges as of December 2. At 25 monthly active leads, our always-on example comes to about 86 cents per lead each month. Running both services continuously is the biggest cost at that volume. Three dollars per lead is a price to test.” |
| 2:43–3:00 | Nick | “A tester had to leave the app to find the Trello list ID. We’d let leads pick it by name and watch a new lead complete a kickoff and return to check it.” |

Use the [post-close Usage snapshot](evidence/launch-week/product-usage-post-close.json) for the December 2–6 UTC figures. The live Usage page includes activity in its rolling window and may reflect the demo or rehearsal.

## Demo account and data

- Leon verifies a disposable Google account and Calendar, a writable Dropbox test folder, and a Trello test board and list. In **Connections**, verify all three show ready, select Dropbox, and set the test list. Launch-week read access verified the hosted workspace. The disposable account's three-provider write access still needs rehearsal.
- Before screen sharing, sign in and open Assistant, Usage, and permission-safe provider tabs. Warm the web and agent services. Keep connection settings and private account details off screen. Use distinct paths with `-r1`, `-r2`, or `-stage` to avoid collisions.
- Paste this S1 prompt with the stage path below. For rehearsal, change `-stage` to a fresh rehearsal suffix. If the app asks for missing details, give the explicit target or time once.

> Prepare a kickoff for DEMO Alpha on December 10, 2026, 2:00–2:30 p.m. America/New_York. Put the agenda at `/projects/demo/alpha-kickoff-stage.md` in my connected Dropbox. Agenda items are agree on the goal, assign owners, and confirm the next milestone. Create a Trello card titled “DEMO Alpha - confirm owners and deadlines” in my configured test list. Show the proposal for review.

- Check the review matches the time, content, and destinations. Approve only the displayed version. Confirm each of the three resulting records in the disposable providers and retain a sanitized screenshot or rehearsal note. Clean up only the approved test records. Tag all demo and rehearsal activity outside the launch cohort.

## Backup playback

At 0:55, switch away from Assistant if the proposal is still missing. Use a staged Manual Kickoff review if Leon has rehearsed it on the hosted revision, or play the [34-second controlled replay](evidence/demo-day/kickoff-handoff-controlled-backup.mp4). If execution is still pending at 1:09, start the replay so it finishes before the Usage segment at 1:44. Save a local copy and test offline playback. Say, “This replay shows the real review and approval path with synthetic providers.” The replay is silent. Leon narrates the proposal, zero provider calls at review, three calls after approval, and the safe refresh.

The backup is a rendered replay of captured responses from the repository’s authenticated [Manual Kickoff test](../tests/integration/test_manual_workspace.py) with synthetic providers. It does not establish a hosted Assistant run or live provider writes. If a live outcome is uncertain, preserve the record reference and check the provider before any new attempt.

## Q&A

- **What did users approve?** The Usage metric requires explicit approval and successful execution. It was 0/4 at the snapshot. The count of explicit decisions by themselves is unknown.
- **Why can’t Grafana score traction?** The Calendar request logs lack approved workflow and session information. A known smoke sequence explains 108 of the 109 requests.
- **What can the agent do before approval?** It can plan, clarify and read within the user’s scope. The API checks the owner and the exact proposal and claims execution once. The ordered writes are storage, issue tracker, and Calendar.
- **What happens if a provider fails?** Earlier records may still exist. The UI shows the recorded outcomes, and unresolved effects need checking before a new write attempt. A status refresh reads existing results.
- **What drives cost?** At pilot usage, keeping both services always on dominates the paid example. At scale, the number and size of model turns drive the variable model cost. The posted price is a hypothesis.

[Getting started](INTERFACE.md#hosted-sign-in) · [Presentation handoff for Yasmin](HW3_MS3_PRESENTATION_HANDOFF.md) · [Traction report and evidence](HW3_MS3_TRACTION_REPORT.md)
