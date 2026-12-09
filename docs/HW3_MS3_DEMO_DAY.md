# Kickoff Handoff Demo Day

Team 2 is presenting live on **Wednesday, December 9, 2026**. Nick presents the problem, traction, and unit economics. Leon drives the kickoff and answers delivery questions. The replacement recording is supplementary evidence and a fallback. [Recording notes](evidence/demo-day/README.md) · [Hosted verification](evidence/verification/2026-12-08/README.md)

## Three-minute run of show

| Time | Speaker | Action and talk track |
| --- | --- | --- |
| 0:00–0:22 | Nick | Open on the workspace. “A student team lead needs one kickoff meeting, a shared agenda and a follow-up card. Kickoff Handoff lets them review all three changes together and see what landed in each tool.” |
| 0:22–0:55 | Leon | Paste the prepared S1 prompt into Assistant. Expand the proposal. “Here are the meeting time, agenda path and contents, and Trello card. I can review the exact changes before anything is created.” |
| 0:55–1:44 | Leon | Approve once. When the app reports completion, show the three per-step outcomes and at least one preopened provider tab. If the time allows, refresh the recorded result. “Here’s what landed. Refreshing gives us the recorded status.” |
| 1:44–2:18 | Nick | Open the staged [Usage page](https://ospsd-team-2-5ogi.onrender.com/usage) tab. Point to Requests, Approved Changes, and Sessions Over Time. “Our dated launch capture had four requests across four conversations, and none had an approved change that completed. We can’t yet count repeat users or score either timed target. The Calendar dashboard was dominated by deployment checks.” |
| 2:18–2:43 | Nick | Show the [unit economics](HW3_MS3_UNIT_ECONOMICS.md) comparison. “The team recorded zero charges as of December 2. At 25 monthly active leads, our always-on example comes to about 86 cents per lead each month. Running both services continuously is the biggest cost at that volume. Three dollars per lead is a price to test.” |
| 2:43–3:00 | Nick | “Peer feedback led to a named Trello picker and better handling of follow-up messages. Next we’d observe a new lead onboarding and measure how many people complete and return to a kickoff.” |

Use the [post-close Usage snapshot](evidence/launch-week/product-usage-post-close.json) for the December 2–6 UTC figures. The live Usage page includes activity in its rolling window and may reflect the demo or rehearsal.

## Demo account and data

- Leon uses a disposable Google account and Calendar, a writable Dropbox test folder, and a Trello test board and list. In **Connections**, verify all three show ready, select Dropbox, and set the test list.
- Before screen sharing, sign in and open Assistant, Usage, and permission-safe provider tabs. Warm the web and agent services. Keep connection settings and private account details off screen. Use distinct paths with `-r1`, `-r2`, or `-stage` to avoid collisions.
- Paste this S1 prompt with the stage path below. For rehearsal, change `-stage` to a fresh rehearsal suffix. If the app asks for missing details, give the explicit target or time once.

> Prepare a kickoff for DEMO Alpha on December 10, 2026, 2:00–2:30 p.m. America/New_York. Put the agenda at `/projects/demo/alpha-kickoff-stage.md` in my connected Dropbox. Agenda items are agree on the goal, assign owners, and confirm the next milestone. Create a Trello card titled “DEMO Alpha - confirm owners and deadlines” in my configured test list. Show the proposal for review.

- Check the review matches the time, content, and destinations. Approve only the displayed version. Confirm each of the three resulting records in the disposable providers and retain a sanitized screenshot or rehearsal note. Clean up only the approved test records. Tag all demo and rehearsal activity outside the launch cohort.

## Backup playback

If the proposal is unavailable at 0:55, switch to a prepared review or cue the proposal-review portion of the [replacement MP4](evidence/demo-day/kickoff-handoff-controlled-backup.mp4). Use a brief excerpt and resume at 1:44 for traction. The full 3:36 recording is available through the submission. Share the workspace window at readable zoom and enable computer audio if using the clip. If a live outcome is uncertain, preserve the result and check the provider before making another attempt.

## Team handoff

- **Nicolas** presents the user problem, launch counts, and unit economics. Name the difference between approved execution and approval decisions.
- **Leon** prepares the disposable accounts, drives the live run, verifies provider results, and cleans up the exact demo records.
- **Yasmin** covers onboarding, navigation, mobile layout, and review UX.
- **Dorien** covers Google sign-in, provider connections, and per-user isolation.
- **Maksym** covers exact approval, replay prevention, and the Trello route.
- **Alexander** covers the agent loop, evaluation evidence, observed limits, and the submission links.

For the investment round, give one sentence per choice that ties the investment to an observed user need, traction signal, or execution risk.

## Q&A

- **What did users approve?** The Usage metric requires explicit approval and successful execution. It was 0/4 at the snapshot. The count of explicit decisions by themselves is unknown.
- **Why can’t Grafana score traction?** The Calendar request logs lack approved workflow and session information. A known smoke sequence explains 108 of the 109 requests.
- **What can the agent do before approval?** It can plan, clarify and read within the user’s scope. The API checks the owner and the exact proposal and claims execution once. The ordered writes are storage, issue tracker, and Calendar.
- **What happens if a provider fails?** Earlier records may still exist. The UI shows the recorded outcomes, and unresolved effects need checking before a new write attempt. A status refresh reads existing results.
- **What drives cost?** At pilot usage, keeping both services always on dominates the paid example. At scale, the number and size of model turns drive the variable model cost. The posted price is a hypothesis.

[Getting started](INTERFACE.md#hosted-sign-in) · [Presentation handoff for Yasmin](HW3_MS3_PRESENTATION_HANDOFF.md) · [Traction report and evidence](HW3_MS3_TRACTION_REPORT.md)
