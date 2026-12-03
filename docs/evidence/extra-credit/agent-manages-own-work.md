# Extra Credit — Our Agent Manages Our Own Work

Status: **IMPLEMENTED / PENDING LIVE DEMONSTRATION**

No live execution has happened yet. Every field marked
`PENDING LIVE DEMONSTRATION` must be filled from the actual run. Do not
fill it from expectations.

## Task

Use Kickoff Handoff itself, through its normal S1 path, to set up Team 2's real
**Milestone 3 / Launch Week kickoff**:

- review launch-week feedback (issues filed by other teams);
- prioritize and merge the most important fixes;
- prepare usage/traction evidence (from the [usage page](usage-statistics.md));
- publish the final release;
- prepare the Demo Day presentation (December 9, 2026).

This is real Team 2 work: the Trello card and calendar event are the ones the
team will actually use during Milestone 3.

No new core code was written for this extension. The agent and workflow are used
as shipped. There is no request-specific logic, and the agent was not changed to
force this outcome. If the demonstration exposes a defect, follow the rule in
*What required correction*.

## Release / commit

- Commit: PENDING LIVE DEMONSTRATION (the exact deployed SHA)
- Release/tag: PENDING LIVE DEMONSTRATION
- Environment / deployment ID: PENDING LIVE DEMONSTRATION
- Model and prompt version (from the run record): PENDING LIVE DEMONSTRATION

## Request

Planned request (send exactly what was typed, and record any change):

```text
Prepare a kickoff for Team 2's Milestone 3 launch work, including launch-week
feedback review, Demo Day preparation, usage/traction reporting, and the final
release. Schedule the Milestone 3 launch review for <TIME CONFIRMED BY THE TEAM>.
```

A team member must choose and confirm the real meeting time before execution.
Do not let the agent invent a time.

- Actual request text: PENDING LIVE DEMONSTRATION
- Interface used (web or `python -m interface.cli ask`): PENDING LIVE DEMONSTRATION
- Timestamp (ISO 8601 with zone): PENDING LIVE DEMONSTRATION
- Signed-in operator (name, no email): PENDING LIVE DEMONSTRATION
- Run ID: PENDING LIVE DEMONSTRATION
- Clarifying questions asked by the agent and answers given: PENDING LIVE DEMONSTRATION

## Proposal

- Proposal ID: PENDING LIVE DEMONSTRATION
- Digest: PENDING LIVE DEMONSTRATION
- Screenshot or CLI transcript of the exact proposal (document path and full
  content, Trello card title, calendar title/start/end): PENDING LIVE DEMONSTRATION
- Did the proposal match the request? What had to be changed and how: PENDING LIVE DEMONSTRATION

## Approval

- Approved by / time: PENDING LIVE DEMONSTRATION
- Approval result (`succeeded` / `failed` / `uncertain`): PENDING LIVE DEMONSTRATION

## Provider outcomes

Record safe references only (IDs, paths, titles). Never record tokens or private
content beyond what the team agrees to show.

### Dropbox

- Document path/ID: PENDING LIVE DEMONSTRATION
- Expected: a planning document such as "Team 2 Milestone 3 Kickoff" with goals
  and a definition of done, written by the agent from the request.

### Trello

- Card ID/title: PENDING LIVE DEMONSTRATION
- Expected: a card such as "Milestone 3: Review launch feedback and prepare final release".

### Google Calendar

- Event ID/title/time: PENDING LIVE DEMONSTRATION
- Expected: a real event such as "Team 2 — Milestone 3 Launch Review" at the
  confirmed time. Verify with `GET /runs/{run_id}/calendar`.

## What worked well

PENDING LIVE DEMONSTRATION

## What required correction

PENDING LIVE DEMONSTRATION

If a product defect is found:

1. reproduce it;
2. add a failing test;
3. fix it generically, with no task-specific branches;
4. rerun this scenario;
5. record the issue, the fix commit and the rerun here.

## Did this save work?

PENDING LIVE DEMONSTRATION. Compare with creating the document, card and event
by hand: time taken, number of edits to the proposal, and any manual cleanup.

## Remaining limitation

PENDING LIVE DEMONSTRATION

## Capture checklist for the release owner

- [ ] timestamp and exact commit/release
- [ ] run ID and proposal ID/digest
- [ ] screenshot or transcript of the exact proposal
- [ ] approval result
- [ ] Dropbox, Trello and Calendar references
- [ ] final product result screen
- [ ] reflection sections above
- [ ] no credentials, session tokens or emails in any artifact
