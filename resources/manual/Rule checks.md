---
area: rule-checks
title: Rule checks
summary: "Rules on the Rules page and project pages turned into checks: tool calls that break a checked rule wait for your approval, judgement rules go to the reviewer, unclear rules ask you."
---
# Rule checks

Rules on the Rules page and project pages turned into checks: tool calls that break a checked rule wait for your approval, judgement rules go to the reviewer, unclear rules ask you.

## What it is

- When you save the Rules page or a project page, each rule (never a preference) is turned into a check by the Utility model, which sees the app's tools and their arguments:
  - **Checked**: code tests every matching tool call before it runs, for example "Checked: blocks send_email when to *@example.com, between 22:00 and 07:00" (your time zone).
  - **Reviewed**: the rule needs judgement ("mail to clients stays formal"); matching calls go to the auto-reviewer with the rule and its question (Auto-review only).
  - **Guidance only**: the rule is about how the agent writes or thinks, or no check fits; it is still sent with every chat. A check naming a tool, argument or action that does not exist, or failing its own examples, becomes guidance.
  - **Inactive**: the rule is unclear; a question in Needs you asks how to make it precise.
- Scope holds: a project page's rules only in that project's chats, `## When using <tool>` rules only for that tool, `## In <Folder>/` rules only for pages in that folder.

## Where in the UI

- Memory window: under each rule, how it is checked (Recompile, Make guidance only).
- The Rules page, or a project page, in the wiki > Rule checks (card action): that page's rules only.
- Phone: Memory > Rules, under each rule, read-only with Recompile.
- In a chat: the approval card of a held call ("Your rule: ...").

## What you can do

- Recompile: turn the rule into a check again (after you changed tools, or the first try failed).
- Make guidance only: no check for this rule; sticks until you change the rule's text.
- Edit: opens the page that holds the rule. Changing a rule's text compiles it again.
- On a held call's card: Allow this time (that one call runs; the next one asks again), Deny, or Edit rule.
- Answer an inactive rule's question in Needs you: your answer is kept with the rule and it compiles again.

## Agent tools

- None: the agent can't change how a rule is checked; it sees the rule as text and gets the card's answer like any held call.

## Settings

- `rule_checks` (Settings > Security > Approve > Check calls against your rules, default on): off = rules are guidance only. The agent can't change it.

## Automations

- An automation's call that breaks a checked rule is held like any other held call (the run waits for your approval).

## Tips & limits

- Write rules about one kind of call with its limits ("No email to anyone at example.com after 22:00"); vague rules end up guidance or inactive.
- Every hold is in the approval log (Settings > Security > Approve), naming the rule.
- Built-in tools and your enabled MCP tools can be checked; a rule about a tool you disable later stops matching.

## See also

- [[Manual/Memory]] (the Rules page), [[Manual/Safety and approvals]].
