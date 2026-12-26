---
area: organise_checks
title: Organise checks
summary: "How Organise (Tidy) checks each text change before writing it: code checks, then one short model review per change (accept, reject or fix, with a reason); and how a long Library document is split into part documents with links kept and one Undo."
---
# Organise checks

How Organise (Tidy) checks each text change before writing it: code checks, then one short model review per change (accept, reject or fix, with a reason); and how a long Library document is split into part documents with links kept and one Undo.

## What it is

- A text change ("hunk") = one piece of a rewrite, a new link or See also list, a merge, a split or a new overview page. Moves, renames and tags are not text changes.
- Code checks first: a rewrite keeps every link and URL and adds none; a merge keeps 90% of both items' words, a sentence said on both sides (or twice, also reworded, with the same numbers) counted once, so true duplicates pass and dropped unique content does not; a split loses no word and its part names are free; a new page says only what its sources say. A change that fails is never written.
- Then the change review: each change that passed gets one short call to the Utility model with the old and new text (the item's text stays guarded data). Answers:
  - accept: written as proposed.
  - reject: not written; the reason shows in Activity. A change whose every piece is rejected is skipped as "review: <reason>".
  - edit (rewrites and merges only, when the reviewer saw the whole text): its fixed text replaces the proposal after the same code check; a fix that fails the check rejects the change.
- No review (the change is written on the code checks alone, "not reviewed" with why): `organise_hunk_review` off, no Utility or Main model set, the reviewer failing 3 times in a row, its token cap or the run budget reached, an answer that is not usable JSON.
- Document split: a Markdown or plain-text Library document over 12000 characters with 2+ headings. The model sees only the outline and names 2-8 parts by their headings; code moves those sections word for word:
  - each part becomes a new document in the same folder, with the same tags and trust, starting "Part of [[doc:Original]]";
  - the original keeps its opening text and the sections left out, plus a Parts list of `[[doc:Part]]` links; its old text stays in its version history;
  - links `[[doc:Original#Heading]]` in wiki pages and other documents to a heading that moved now point at its part; the original's entity links are copied to the parts that name the entity.
- Untrusted documents (web or email content, files marked from outside, agent edits after it) are never split.

## Where in the UI

- Running > Activity, an Organise run: Change review (accepted, rejected, edited, not reviewed, tokens, why it stopped), the changes the review refused ("not applied: <reason>"), and per change "review: 2 accepted, 1 edited" with the reason of each edit or reject.
- The popup when a run ends and the chat card of `/tidy`: the review totals and the first edited or rejected changes.
- Settings > Library & Wiki > Tidy: the two switches below.

## What you can do

- Undo a split (the Undo icon on its line, or Undo this run): the original document gets its old text and version back, the part documents go to the Trash (restorable), re-pointed links in pages and documents go back, copied entity links are removed. Something you changed since is left as it is and counted.
- An edited change undoes like any other (the item goes back to before the run).
- Turn the review off to save model time: the code checks and the review jury still apply.

## Agent tools

- None of its own: the review runs inside an Organise run (`organise_wiki` `tidy`, `/tidy`, the Tidy buttons, the weekly automation).

## Settings

- `organise_hunk_review` (on; Settings > Library & Wiki > Tidy, not the agent's): a model review of each text change.
- `organise_hunk_review_tokens` (100000, 10000 to 2000000): estimated tokens the review may use in one run, inside `organise_run_tokens`. Changes past it are written on the code checks alone.

## Automations

- No automation of its own: every Organise run reviews its changes ("Organise: Tidy" weekly and every Tidy button). [[Manual/Organise#Automations]]

## Tips & limits

- One review call per change: about 300 answer tokens (an edit up to 2500); each text the reviewer sees is cut at 6000 characters, and a cut change can be accepted or rejected but not edited.
- A split part keeps the document's trust: a part of your own document stays yours.
- Part titles must be free: `[[doc:Title]]` links find documents by title, so a split whose part name is taken is refused.

## See also

- [[Manual/Organise]]: the whole run, Undo, batches
- [[Manual/Documents and library]]: documents, versions, the Trash
- [[Manual/Wiki]]: pages, links, history
