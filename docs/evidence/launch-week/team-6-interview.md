# Team 6 product-discovery interview

One member of Team 6 took part in this optional qualitative interview about how student software teams prepare meetings, coordinate deliverables, and track unresolved work. The exact interview date was not supplied. The interview is separate from product usage telemetry and does not establish that the participant used Kickoff Handoff.

## Interview transcript

**When did you last prepare a team meeting or review? Walk us through what you did.**

Last Saturday we held a team meeting to go over the remaining work. We agreed what each person should deliver each day so that everything is finished on time. Before the meeting we collected the open PRs and issues that still needed approval or closing, so we could go through them together.

**Which tools did you use, and in what order?**

- WhatsApp group: we used it before and after the meeting to share PRs and issues that needed approval or closing.
- Google Meet: we held the meeting itself here and talked through the remaining work and the daily deliverables.
- GitHub: we used PRs and issues to review, approve and close work after the meeting.

**What took the longest, or went wrong?**

Resolving the merge commit and changelog problem took the longest, and it caused some confusion. We settled it by agreeing to use a merge commit from dev to main from now on.

**What have you tried to make it easier?**

We started a CHANGELOG.md. It gives everyone one place to see what has changed, so we don’t have to piece it together from commits and chat messages.

**If someone else prepared it for you, what would you need to check before the meeting?**

I would check that the plan covers every deliverable we need for the app to work the way we wanted. I would also check that each deliverable has an owner and a day, and that no PRs or issues are waiting on approval without anyone knowing.

## Analysis

Preparing the meeting required gathering unfinished work across applications. A shared changelog gave the team one place to see changes, and the participant wanted a meeting plan that covered deliverables, owners, deadlines, and outstanding approvals. Agreeing on a Git merge strategy still required an explicit human decision.

The account supports the broader coordination problem in the [product brief’s ranked assumptions](../../HW3_MS2_PRODUCT_BRIEF.md#ranked-assumptions-and-experiment), especially assumption 2 about whether leads do this work and value a single review, and assumption 4 about making unresolved work understandable. One interview cannot establish how often the problem occurs across student teams, whether leads prefer the Kickoff Handoff interface or provider combination, or whether they would adopt it. The interview supplies no measured completion, adoption, or satisfaction result.
