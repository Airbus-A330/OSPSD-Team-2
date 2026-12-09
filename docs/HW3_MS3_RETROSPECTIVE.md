# HW3 Milestone 3 — Retrospective

**Team 2 | Calendar Vertical | Kickoff Handoff**

December 8, 2026

### Which assumptions in our product brief were right or wrong?

We expected student project leads to benefit from reviewing a shared agenda, follow-up task, and Calendar event in one workflow. Hosted verification and independent walkthroughs showed that all three records could be created after explicit approval. One reviewer reported no writes before approval, and another reported correct outputs at the revised time without duplicates. These cases support our decision to prioritize verified outcomes and duplicate prevention. [Approval walkthrough](https://github.com/Airbus-A330/OSPSD-Team-2/issues/125) · [Revised-time walkthrough](https://github.com/Airbus-A330/OSPSD-Team-2/issues/128)

A Team 6 member described collecting outstanding PRs and issues, using WhatsApp and Google Meet to coordinate, and returning to GitHub to review and close work. Their team added a shared changelog so members could see changes without piecing them together across commits and messages. They also wanted a meeting plan to make ownership, deadlines, and unresolved approvals visible. This supports the coordination problem we identified. We still lack evidence that leads prefer our provider combination or would consistently adopt Kickoff Handoff. [Team 6 interview](evidence/launch-week/team-6-interview.md)

We underestimated the work required to get to a first proposal. We focused on agent reliability once providers were connected, but a reviewer had to leave the app to find a Trello list ID, and chat submissions reloaded the page. That feedback led to destination discovery and inline chat submission. A separate report showed that the original NYU-only restriction blocked personal Google accounts. [Trello setup and chat feedback](https://github.com/Airbus-A330/OSPSD-Team-2/issues/120) · [Personal Google account report](https://github.com/Airbus-A330/OSPSD-Team-2/issues/124)

We also expected our telemetry to say more about scenario completion. It counted accepted requests, conversation starts, and approved changes with confirmed execution. Scenario-specific timing and completion, abandonment, and returning-user counts remained unknown, so the controlled evaluations could demonstrate agent behavior while leaving the original launch targets unmeasured.

### What did users do that we did not expect?

We expected users who reached a valid proposal to proceed through approval and execution. The launch-week snapshot instead showed four accepted requests in four conversations and zero approved changes with confirmed execution. The evidence leaves the number of explicit approval decisions and the reasons those conversations ended unknown. [Launch-week traction](HW3_MS3_TRACTION_REPORT.md)

Users provided details in smaller steps than our early tests anticipated. In one session, a year-only answer caused the assistant to ask for details the reviewer had already supplied. We changed how the assistant carries context into follow-up turns, and the team retested the year-only reply on the deployed app. The Team 6 interview highlighted another gap in what users need from a kickoff plan. They wanted to see who owns the remaining work, when it is due, and what still requires approval. [Clarification fix](https://github.com/Airbus-A330/OSPSD-Team-2/pull/141) · [December 8 verification record](evidence/verification/2026-12-08/README.md)

The independent walkthroughs and December 8 hosted verification showed that the coordinated workflow could be completed. Those runs occurred outside the December 2–6 UTC launch window and cannot establish that the launch targets were met.

Dayana’s later walkthrough made a separate deployment boundary visible. The hosted web role was missing the route that the Trello picker used. The route now forwards to the existing signed-in handler, with regression coverage for board and list lookup. Her uncertain Trello result after a successful document write remains a distinct observation. [Dayana’s walkthrough](https://github.com/Airbus-A330/OSPSD-Team-2/issues/143) · [Closure assessment](evidence/verification/2026-12-09/README.md)

### What would we change about how we planned our work?

We would start external usability testing and qualitative discovery earlier. Controlled tests established important correctness and security properties, and uncoached walkthroughs exposed friction in provider setup and follow-up interactions that we could have addressed before launch.

We would define scenario-level telemetry alongside the product brief. Privacy-preserving events for starting a scenario, generating a proposal, approving or rejecting it, and confirming completion would make the success criteria measurable. We would also define how to count abandonment and return visits.

We would schedule real-provider walkthroughs throughout development and involve people who did not implement the system. We would keep the controlled checks for authorization, partial failure, and duplicate prevention, and preserve explicit approval, user isolation, and verified execution. In a subsequent cycle, we would investigate onboarding, conversational continuity, the intermittent first-send error, and whether leads value a clearer summary of owners, deadlines, and outstanding approvals.

### Supporting evidence

[Original MS2 product brief](HW3_MS2_PRODUCT_BRIEF.md) · [MS3 traction report](HW3_MS3_TRACTION_REPORT.md) · [Team 6 interview](evidence/launch-week/team-6-interview.md) · [December 8 verification](evidence/verification/2026-12-08/README.md) · [Slack launch announcement](https://nyu-cwf8604.slack.com/archives/C0C13TUUZJ5/p1796517794053969)
