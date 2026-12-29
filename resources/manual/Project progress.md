---
area: project-progress
title: Project progress
summary: "How a review or a wiki Restructure run stands in its project: run state with its one action, questions and Start, the plan with its helpers, the Review tab; where the goals and helpers of ordinary project chats show."
---
# Project progress

How a review or a wiki Restructure run stands in its project: run state with its one action, questions and Start, the plan with its helpers, the Review tab; where the goals and helpers of ordinary project chats show.

## What it is

- Work in a project is done by its chats: a chat with a goal, a plan and helpers ([[Manual/Continuations and helpers]]). A **review** and the wiki **Restructure** are such a chat too, with one more rule: its plan waits for your **Start**.
- Everything here is read from the chat itself (goal, plan, helpers, questions); no model is asked. It updates live.

## Where in the UI

- Projects window > a project > **Overview**: **Needs you** (questions, a plan waiting for Start, paused chats) and **Running now** (goals and helpers of all its chats). **Work** > **Agent plans**: the plans with the helper on each step; a review or Restructure has its card under them.
- A review project also has **Review** (the walk). Android: the same, each on its own page.

## What you can do

### Run state

A review or Restructure shows one badge with one action, on its project and on the phone:

- **Running** (also between turns, or while its helpers work): **Pause**.
- **Paused by you**: **Continue**. Pause holds everything: a turn running now finishes its step, nothing new starts.
- **Paused after a restart**: **Continue** goes on, helpers included.
- **Paused: no real progress**: a review of the work found none; read why, then **Continue** or write in the chat ([[Manual/Plans and checklists#Goal]]).
- **Paused: the model host does not answer**: goes on by itself once the host answers, or **Continue**.
- **Paused: you dropped the plan**: write what to change, or **Continue**.
- **Waiting for you**: a question (**Answer** opens it; walk questions open the Review tab).
- **Waiting for you**: the plan waits for **Start**.
- **Ended · goal met** / **Ended · stopped by you** / **Ended · stopped** (something else ended it, the reason is beside it): **Restart** goes on in the same chat with the same goal, plan, answers and walk.

There is no limit on hours or turns: after a number of turns by itself the work is checked for real progress, and goes on when there is some.

### Before Start

- The agent reads, asks one round of questions, then shows its plan: goal, done when, scope, risks and, for the wiki, every page that moves, merges or goes.
- Until **Start**, nothing in this chat can change anything: the app refuses the call. Helpers started before Start only read and search, also after Start. Reading includes the tools an MCP server you trust marks read-only ([[Manual/Integrations and skills#Connect MCP servers to a chat]]).
- **Change** asks for another version; Start waits until it is there. A later version that removes or compacts more pages than you agreed to waits for Start again; other changes don't.

### After Start

- The agent works through the plan and gives areas to **helpers**. A helper that got a part of the plan can change only the pages of its part, and nothing outside the wiki.
- Each result comes back to the chat by itself; the agent checks it against the step before ticking it.

### Questions and messages

- One question card everywhere (Overview, Needs you, chat, phone): answer it in one place and it is answered in all. **Skip**: the agent goes on without your answer, in the first round with its own assumptions.
- Write in the chat, or in **Message the agent** on Work or the Review tab: it reaches the agent at its next step, or starts a turn. A message to a paused run starts it again; in the chat of an ended one you are asked first: restart it with the message, or a plain message.

### Review tab

- The current page (unconfirmed claims marked) beside its questions; phone: the page first, its questions under it. **Back** / **Skip** / **Next** move the walk; the agent's mark of the page moves it on (a helper's never does).
- The ripple card (the same fix on other pages, ticked by the agent): untick any, **Apply ticked** or **Dismiss**.

## Agent tools

- `propose_plan` with `wait_for_start`, `proposal` or `slice`; `delegate_task` with `part`; `manage_review guide` (how to run this review) and `table` (the rows of the proposal, by folder).

## Settings

- None of its own. How often work is checked for progress: [[Manual/Plans and checklists#Settings]].

## Automations

- None of its own. Want a regular report on a project? Ask the agent for a one-off or repeating automation ([[Manual/Automations and wizards]]).

## Tips & limits

- A review or Restructure project has one run at a time; Restart goes on with the last one.
- Any chat can use the same rule: ask for a plan that waits for your Start.

## See also

- [[Manual/Projects]]: projects, their chats and pages
- [[Manual/Plans and checklists]]: plans, changes, goals
- [[Manual/Continuations and helpers]]: helpers
