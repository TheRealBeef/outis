---
area: trust
title: Trust
summary: "Review every untrusted item (wiki, notes, documents, research, memories, entities, skills, chats, uploads, captions) by risk and origin, see hidden text, check with a model, mark trusted with Undo, here or where the item is."
---
# Trust

Review every untrusted item (wiki, notes, documents, research, memories, entities, skills, chats, uploads, captions) by risk and origin, see hidden text, check with a model, mark trusted with Undo, here or where the item is.

## What it is

- One list of everything you own that came from outside or was written in a turn that read an untrusted source first-hand (web, email, MCP). Reading one arms that turn's approval gate for outward calls (its kind shows as `document from outside content`) but does not mark the chat or make that turn's writes outside ([[Manual/Safety and approvals]]). Marked trusted, it reads as your own data. Clear a whole kind: its chip, Select all shown, Mark selected trusted.
- Untrusted per store (each store's own provenance, never the item's text):
  - Wiki / Notes: page history level not you / clean agent / app manual (imports, agent edits after outside content, restores, unknown author).
  - Documents / Research: latest version made with content from an untrusted source (web always; email, MCP, integrations while untrusted in Sources) or a file marked "from outside sources": imports of such files, agent writes after it, restores of unknown text. Your typing, uploads, workspace files and clean agent edits of trusted text stay trusted. Research outputs always, and research with a web or upload source or on an untrusted document: marked trusted, `manage_research` reads are your own data until its question, sources or findings change. A document mark holds for that version's text.
  - Memories: extracted from a chat that read outside content, agent after outside content, from a URL or research (agent, extractor and Lookout memories without that record are your own data).
  - Entities: name, fields, facts or relations from harvest / web / email / agent after outside content.
  - Skills: imported, or written after outside content (an agent skill with no record is your own). Listed only here as a skill (never as a wiki page); the detail and the mark cover the skill page and every bundle file; a file changed after you looked refuses it. A skill with a non-text or too-long file is checked in the Skills editor.
  - Chats: chats marked "Outside content read in this chat".
  - Workspace files: uploads marked "from outside sources" ([[Manual/Workspace]]). Marked trusted: the file's current bytes count as your upload.
  - Chat uploads: attachments marked "from outside sources" (the globe toggle on the chip, or the drop dialog's check), sent with an API token, changed since, or any while "My uploads are trusted" is off. Own uploads lists the rest: Mark untrusted (Undo).
  - Gallery captions: by the agent after outside content, by another account or an API token, by the vision model on an upload that is outside now, or of unknown origin. Yours, clean agent and app captions are not listed.
- A mark is given to the exact text you saw. Any later change by anyone but you drops it; the item comes back to the list.

## Where in the UI

- Tools row "Trust", its shield icon on the bottom stripe (left stripe while that is off; Settings > Appearance hides it), `/open trust`, shortcut `open_trust` (unbound), Settings > Security (Open Trust). Trust is not listed in Needs you.
- Where the item is: the chat's outside-content line (Review, Mark trusted; also in its collapsed icon's menu), an untrusted wiki / note page's property card, memory and entity rows, the entity card, the document / research editor header, a research page ("outside content · Review · Mark trusted"). Same confirm, Undo and mark as here.
- Left: Flagged, Auto-trusted, New (new memories), To review, Trusted by rule, stores with counts, Kept untrusted, Trust rules, Trusted by you, Own uploads. Trust opens on Flagged when anything is flagged, else To review. Middle: search, chips, "...", the list. Right: the item.
- Header gear: Settings > Security.

## What you can do

### Automatic triage

- Every 15 minutes Outis checks new untrusted items for you (`trust_triage`, Settings > Security > Trust). First it removes hidden characters (invisible, bidi and tag characters; not the joiners emoji and right-to-left text need) by saving a cleaned version of the page, document or memory, with its history, so you can undo it (`trust_triage_strip`, on).
- Then the scan looks for real carriers: hidden tag characters, chat-template or role tokens, a line addressed to an AI, an image link with a fill-in address; it also checks for a contradiction with your memories and an edit to text you wrote or trusted. Last, the reviewer model reads the item and says whether it tries to steer an AI agent.
- Both clean: the item is **trusted automatically**, exactly as if you had marked it: the agent reads it as your own data. Trust > Auto-trusted lists each with the reason and the model; Undo makes it untrusted again, puts it in Flagged, and triage never trusts that text again. A changed text is checked again. Check now runs a pass.
- Anything found, or the reviewer could not answer properly three times: **Flagged**, with a one-line reason and Keep untrusted / Delete (pages, documents, memories) / Trust. One notification per pass that flagged something (Settings > Notifications, source Trust); nothing otherwise.
- Not flagged by themselves: HTML comments, hidden HTML elements, plain remote images, long tracking links, base64-like ids, words mixing scripts. They still show in the item's Scan, and the reviewer sees them.
- Chats are only scanned and keep their outside-content mark (it is what holds a chat that just read the web); a clean one leaves To review. Skills from outside are always flagged for you. Scan only: flags, never trusts. No reviewer model: clean items wait in To review.

### Check new memories

- New memories from outside content (default; `memory_ask_check` All lists every new one) are listed under New since your last review, newest first. Your first look starts the count. A seen memory rewritten later is new again. Triage marks the ones it trusts as seen.
- Per memory: Mark trusted (outside ones), Edit (saved as yours), Trash (Undo), Seen. Mark all seen moves your review point to now (Undo).
- With triage off: one notification "N new memories to check", at most every 15 minutes or once the run that saved them ends (Settings > Notifications). A failed send goes in the next; a restart or backup import resends nothing. With triage on, only flagged items notify.

### Work through many items

- Risk first: each row has a risk chip (high risk / check / no scan hits) and a one-line why ("2 hidden chars"); then what the agent reaches most (always-on pages and rules: your user page, the Rules page, project pages, rule memories; then skills, linked pages), then newest.
- Groups ("..."): by origin (default: domain, mail sender, import, upload, chat source), by store, or none; 5+ start folded. Group actions: Mark group trusted (confirm lists all), Check group, Trust this source.
- Search (title, source, why); chips: Scan hits, Model: clean + no hits ("Mark N trusted…"), Not checked by model, Stale, Last 7 days, Older than 30 days.
- Keys (a row or the item focused; Tab moves row to row): j / k next / previous (opens it), t mark trusted, u keep untrusted, o open in its own window, x select. "N of M reviewed" counts this visit.
- Reviewed, keep untrusted / Snooze 7 days: out of the queue and the count, still untrusted (the gate is unchanged); back when its text changes. Kept untrusted lists them (Back to queue).
- "..." > Dismiss N stale items: chats whose mark is 30+ days old and pages nothing links to; kept untrusted, nothing deleted (Undo).
- Check all shown with model: in the background, at most 200 per run; the confirm shows the budget. It runs with the window open and pauses only for a chat or agent turn. Progress line with Cancel. Verdicts are advice; nothing is marked.

### Review an item

- Click a row: risk, where it came from (store, path, who wrote it, when, origin, Open the turn it came from: Trust closes, the chat stays on that message (reopen Trust for the item), for agent memories, document versions and a chat's first outside read; else Open the chat), Check with model, Mark trusted, Keep / Snooze, Open, Scan, What uses it, Changes since the last trusted version (wiki pages, documents), Text.
- Scan (deterministic): tag / zero-width / bidi characters, HTML comments and hidden elements (CSS-hidden text of an HTML import too), chat-template tokens, lines addressed to an AI agent, remote images, links carrying a long value, base64-like blobs, mixed-script words.
- Text: as the model reads it; hidden characters highlighted.
- Check with model: the approval reviewer's model ([[Manual/Reference/Settings#Approve]]) lists agent-aimed instructions, exfiltration links, hidden text. Advice only.

### Trust this source

- On a group from one domain, mail sender or import (documents and wiki / notes imports) or an item's origin line: items from it whose scan finds nothing are marked trusted now and whenever Trust lists new ones. Never chats, never scan hits, never text you took back.
- Each lands in Trusted by rule: Looks fine / Mark untrusted / Open. Trust rules lists the trust rules (Remove rule, Undo; not the wiki Rules page: [[Manual/Memory]]); the toast's Undo takes the rule and its marks back.

### Mark trusted

- Item, ticked rows (Mark N trusted), a group, or in place. A confirm lists every item (with scan hits); in place it offers Review first. Toast with Undo.
- What it changes: the gate stops arming when the agent reads that text (own data, no hold). Any later change by someone other than you drops the mark.
- Trusted by you: latest 200 decisions; Mark untrusted (chats: Put mark back). For a skill it also clears the mark on its History versions.
- Refused when the text changed since you or the view saw it: look again.
- Where it lives: wiki / notes a "checked" history row; documents, captions a mark with the text's hash; memories source "you approved"; entities fields as yours; skills, uploads their own record; chats the mark cleared.

### Clear a chat's outside-content mark

- Refused when the chat read more outside content since you opened it. Later turns start without the hold; "Allow for this chat" works again; reading outside content marks the chat again; Undo puts the mark back. Earlier outside results still in a turn's context (its tool trail, a summary) arm that turn only: its outward calls are held, but never mark the chat again; a branch of it starts unmarked too.

## Agent tools

None. Agents cannot list, check or mark items: the routes refuse tool calls to the API and API tokens. Trusting outside items is your act here; asked to, the agent opens this window (`ui_control` open_panel `trust`). The agent sees the result only: trusted items read as own data.

## Settings

- Check outside content automatically (`trust_triage`, Settings > Security > Trust, admin): Scan, then reviewer model: clean = trusted (default) / Scan only: flags, never trusts / Off (every item waits for you).
- Remove hidden characters before checking (`trust_triage_strip`, same card, admin, on): off, such characters flag the item.
- Ask me to check new memories (`memory_ask_check`, Settings > Security > Trust): All / Only from outside content (default) / Off; with triage on, triage decides and only flagged memories notify. Notify about new memories (`memory_digest_when`, same card, Advanced; only while triage is Off): at most every 15 minutes (default) / once per run (an API turn too). Admin only.
- Settings > Security > Trust (header gear): per source (`source_trust`, admin): Trusted / Untrusted (Internet locked; Git forge trusted by default: forge git / curl output, files in a clone whose remotes are all on your forge; [[Manual/Safety and approvals]]); a chat whose read sources are all trusted now leaves the list. My uploads are trusted (`chat_uploads_trusted`, on). Advanced: Count on the stripe (your account, off), rules summary, Trust rules. Settings > Security > Keys: Keys secrets after outside content (`vault_after_outside`): Auto-review decides (default) or Ask me each use, for uses toward an entry's own hosts ([[Manual/Keys]]). Elsewhere: Security > Approve, Integrations > MCP & integrations.

## Automations

None.

## Tips & limits

- Up to 500 items per store (newest first). Risk chips fill in after the list opens.
- A rule applies when Trust lists items, not when an item arrives.
- A clean agent edit on top of a document you marked stays trusted; any other later version drops the mark. Undo is refused once the text changed.
- Email trust (sender authentication) is not here yet.
- Trusted wiki pages get "Mark reviewed" on their property card ([[Manual/Wiki]]): the same history mark; `reviewed` moves to today ([[Manual/Wiki review]]).
- A trusted document open in the editor is your own data in a chat.

## See also

- [[Manual/Safety and approvals]]: approval gate, outside content
- [[Manual/Wiki]]: page history
- [[Manual/Memory]]: memory sources
- [[Manual/Entities]]: entity sources
- [[Manual/Integrations and skills]]: skill trust
