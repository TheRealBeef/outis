---
area: system-review
title: System review
summary: "Lookout System Review: weekly outside look at how you use Outis (chats, tools, models, automations, knowledge, research, content; admins also logs, hosts, all users): report in wiki Reviews folder, memories / entities / wiki pages with Undo, setting / automation / skill cards in Lookout."
---
# System review

Lookout System Review: weekly outside look at how you use Outis (chats, tools, models, automations, knowledge, research, content; admins also logs, hosts, all users): report in wiki Reviews folder, memories / entities / wiki pages with Undo, setting / automation / skill cards in Lookout.

## What it is

- One review per user, since the last review (first one: last 7 days). Reads stats and excerpts, never raw dumps; every line names its evidence (chat, tool, model, automation, run, page, memory, task, document, note, research, email).
- Reads: chats (repeated questions, long detours, full context, persona use, unanswered messages: no answer, failed, stopped or empty), tool calls (ok / error / refused per tool, model, persona; approval gate), models (answers, failures, latency, tokens per model and role; how often you regenerated an answer or edited your message after it), prompt sizes, automations (runs, errors, retries, idle ones), Activity (Tidy / Harvest runs, undos, jury), Lookout log, knowledge gaps (broken wiki links: likely typos, old paths, wrong folders; pages not written yet only as info, as in wiki `lint`; stale memories and wiki pages, thin entities, searches with no hit), tasks (overdue, abandoned, repeated steps), research runs (phases, sources, quote checks), what your agent's tool calls did (effect outcomes per tool), Notes, documents, research reports, trusted email (mail you sent). Never its own report pages (`Reviews/`): earlier points reach it only as tracked recommendations (open, reported before, resolved since the last review).
- Admin review also: per-user counts, settings off their defaults (secrets removed), hosts (no credentials), effect outcomes of all users, grouped app.log warnings and errors.
- Never another user's data in a non-admin review.
- Outside content (tool errors, mail, web, research claims, log lines; also chat, task and research titles and the names of automations an agent made, which may come from mail, the web or a model) is read in separate calls (the model scorecard too), marked untrusted; never source of setting, automation or skill cards. The numbers stay trusted and name the item by its id.
- Steps: review lenses (personas, Utility model; their replies merged per bundle on Main) -> model scorecard (Main) -> one ranking (Main) -> outputs. Bad or empty model reply = nothing written from it.

## Where in the UI

- Lookout popup (the top bar's Lookout): "Looking at:" chip > System review. Review now, last review date, Open report, summary, top points, recommendation counts (open / done / declined / cleared), Issues (the open tracked points, each with Clear), Cleared (each with Restore and who cleared it: you or the agent), the review's cards. Stays on System review while windows reopen after a reload; moves when you open or work in another window.
- Report: wiki page `Reviews/YYYY-MM-DD` (second one the same day: `YYYY-MM-DD 2`). Marked **new** in the Library until you open it ([[Manual/Documents and library#Where in the UI]]).
- Running > Activity: the run ("Lookout: System Review") with every write and its Undo; cards listed as proposed.
- Settings > Lookout > System review: lenses and budget.

## What you can do

### Review now

- Lookout > System review > Review now: starts a run of "Lookout: System Review" (also while paused). One at a time per user. Takes minutes; the popup polls and shows the result.

### Outputs

- Written on their own (Undo per item in Activity): memories about Outis (a fact or a rule: setup, lessons; rules go to the Rules page), people / org entities, wiki pages filling gaps (topics, places, things; a project's knowledge goes on its project page); procedures come as new-skill cards. Each links back to the report; from untrusted evidence they stay untrusted.
- Cards in Lookout (nothing runs until you click): setting change (admin only; Run... opens the field, Confirm applies, Undo puts the old value back), new automation (Undo deletes it), new skill (Undo moves it to the Skills bin). A tool your account can't run (non-admins: automations, skills) gives a "You can" card instead. Persona and model-role suggestions = "You can" cards opening Settings. The latest review's action cards still to decide count in Needs you ("Review suggestions to run", badge on the Lookout row); clicking one opens Lookout > System review.
- Report sections: summary with "N new, M still open, K resolved", top 5, New since last review, Still open, Resolved since last review, lens notes, model scorecard (what each model does well / badly), action cards, automatic writes, Outis change requests (problem, evidence, proposed change, files; for discussion, never applied), evidence list. Each point listed once, with the lenses that raised it; same thing in other words = one point ("Also:" keeps the other wording); lens notes repeating a listed point, or naming only recommendations (R#) or evidence resolved since, left out; a note naming some says "(resolved since: ...)"; something resolved and a note names no id ("all remain open"): a line above the notes says such notes weren't checked against it.
- The ranking sees each point's mark (new / open since / back) and what the checks resolved. A top point a resolved check covers is left out (under Resolved as "left out") unless it recurred; then it stays, marked back.
- Notification "Lookout system review finished" (Settings > Notifications) with the summary, top points and two links: the report page and Lookout > System review (`/#open=lookout&target=lookout-review`; full links with Settings > Users & server > Public URL). In the app: click the notification, or Open on its toast, to open the report page; the "System review done" toast in Lookout has Open report.

### Tracked recommendations

- Dismiss all (more than one open card): every open card of the latest review is dismissed at once; the toast has Undo.
- Each recommendation keeps its status across reviews: card run = done, card dismissed = declined (Undo the dismiss = open again). Declined: not offered again; back after done: flagged recurring.
- Same problem = same point: finding keyed by its subject (log message, tool, automation, setting, live check), not wording. Another problem with the same thing (automation runs at the wrong time after its errors were fixed) = new point; old one stays resolved, both show.
- One-off events (an error, a burst of log lines): reported once; again only if they recur after the report, else under Resolved as "no new occurrence".
- Conditions (no mail account, open automation incident, MCP server on but not connected): checked live each review; still true = open; fixed = closed on its own ("the live check says it is fixed"). A setting recommendation closes once the setting has that value.
- Before log lines count, the review checks they still matter: MCP server removed, off or connecting now, mail set up now, ChromaDB reachable now = "old: resolved since <date>", not a finding. Those close only on that live check, never by silence. Other errors close by silence only when repeated, absent 3x their usual gap, and the app ran a full day without restart. Otherwise still a finding marked "no new reports since the restart, not re-checked"; a live check that still fails says "checked now". An automation error followed by a good run is old too.

### Clear an issue

- Issues list (Lookout > System review): each open point (R#, kind, since, seen Nx) has Clear. Cleared = left out of later reviews: not in the report, top points, notification, ranking or the lenses' context; its waiting card is dismissed. The report says only "N issues you cleared came up again and were left out".
- Toast Undo, or Cleared > Restore: back as it was (open, or declined / done) and its card back; the next review lists it again.
- Same issue = same tracked point (its key: kind + subject, as above), not wording.
- Back on its own only for a finding whose evidence carries dates: an occurrence dated after the Clear brings it back, marked "back since you cleared it (date)". Settings, automations, skills, persona and change proposals, and findings without dated evidence stay cleared.
- The agent can list, clear and restore them too (Agent tools below); its clears show "by the agent" in Cleared.

- It runs whatever the chat Lookout mode (`lookout_mode`) is: Lookout off for chats is no finding. A setting changed from its default is your choice, not a finding by itself.

### Quality by area and notes

- The System review block shows, per area (tasks, calendar, shell, research, knowledge, trust, mail, other), how often things went wrong in the last 7 days next to the weeks before: undone agent writes, reviewer refusals, cards you denied, a tool failing twice in one turn, Goal checks not met, failed or stopped research, and turns far slower than the chat's usual. Rate = signals per agent turn that touched the area; red when worse than before. The worst examples link to their chat, run or research.
- The weekly review also asks a small model whether your next message corrected the agent or repeated the request, stores the week (so trends stay), and adds a "Quality by area" table to the report.
- From the worst turns it writes up to 5 notes: what went wrong (the signal and area), what you asked, what should have happened, and links to the chat or run. They show in the report ("What went wrong") and in the System review block; Dismiss drops one (that turn gets no new note). Notes are only for reading: nothing replays them.

### Who can run it

- Needs the Memory & skills privilege (Admin > Users; it writes memories): without it Review now and the automation's Run now / Resume / Retry this run / Run anyway are hidden (the server refuses a start or Undo too); the weekly run still reviews but writes no memory (Problems lists it). Same for Harvest (Library > Chats) and Memory Tidy / Dedupe; Organise Tidy runs without it but skips its memory re-check.

### When a model reply is not the JSON

- Each lens reply, the lens merge, scorecard and ranking ask once more with a short correction. Second reply bad too: nothing written on its own; the lenses' own proposals still reach the report and Lookout (cards wait for your click).

## Agent tools

- `manage_review` System review issues: `issues` (open ones with their R# ids; `cleared: true` = the cleared list, with who cleared each), `clear_issues` (`ids`: left out of later reviews; one Undo per call, in Activity too), `restore_issues` (`ids`). No approval card: an undoable internal write.

## Settings

- `lookout_review_personas`: review lenses in order (default Sysadmin, Researcher, Planner, Critic, Librarian; 1-6). Each persona reads through its Review lens (Settings > Personas > Review lens; empty = skipped). Agent can't change it.
- `lookout_review_tokens` (400000, 50000-10000000): est. model tokens per review; each call under 60000. Both: [[Manual/Reference/Settings#Lookout]]

## Automations

- `lookout_system_review` "Lookout: System Review": Mondays in the overnight queue (after Sunday's Tidy), seeded for every user. Pause, re-time or run it in Automations. [[Manual/Reference/Automations built-ins#lookout_system_review]]

## Tips & limits

- At most 20 automatic writes and 12 cards per review; one review stops after 60 minutes (writes keep their Undo).
- Model calls: lenses on Utility; lens merge, scorecard and ranking on Main.
- Regenerate / edit counts start when you use them (Regenerate on an answer, Edit or Resend on your message); the last 2000 per user are kept.
- A message counts as unanswered only after 15 minutes without an answer (a turn still running does not).
- Incognito chats are never read or counted.

## See also

- [[Manual/Lookout]]: the popup and its cards
- [[Manual/Lookout settings]]: Settings > Lookout
- [[Manual/Organise]]: the persona lenses and harvest it builds on
- [[Manual/Automations and wizards]]: runs, Activity, Undo
