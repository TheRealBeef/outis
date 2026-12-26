---
area: entity-sources
title: Entity sources and links
summary: "Where each entity value came from (source chip, confirmed or not, Confirm / Not right, Is this right? questions), the History tab, relation dates (since / until, current only), and shared-detail links (same phone, email, address, domain) with merge suggestions."
---
# Entity sources and links

Where each entity value came from (source chip, confirmed or not, Confirm / Not right, Is this right? questions), the History tab, relation dates (since / until, current only), and shared-detail links (same phone, email, address, domain) with merge suggestions.

## What it is

- Built like an OSINT map ([[Manual/Entities]]): every field value and relation keeps its **source** (a chat, an email, a wiki page or note, a document, an automation, or you), when it was written, and whether you **confirmed** it.
- **Confirmed**: what you typed in the Entities window, said in Tell or ask, or edited on the page yourself. **Not confirmed**: what extraction found (chats, emails, notes, wiki pages) and what the assistant wrote. Values from before sources were kept show as before, with no chip.
- **Relation dates**: a relation may have since / until (a year, a month or a day: 2019, 2019-03, 2019-03-14). No until = still holds; an until in the past = ended.
- **Shared-detail links**: two entities with the same phone (national or international form), email (any case), address (spacing / case / commas aside, or coordinates within about 50 m) or domain (from emails and websites; webmail like gmail.com never counts) are linked. Worked out from the details, never saved as relations; a value more than 12 entities share links none.

## Where in the UI

- Entity detail: a small chip by a field's label or on a relation (chat, email, wiki, assistant ...); not-confirmed values have a dashed amber outline, like `{?unconfirmed?}` claims in the wiki ([[Manual/Wiki review]]). Your own values have no chip.
- Relations: "works at Acme · 2019–2022"; ended ones dimmed; calendar button = edit dates; Since / Until boxes beside the Related entity picker when adding one.
- Shared details: list under Relations ("same phone Bob"); click opens the other entity.
- History tab (beside Details): every change recorded in Outis, newest first, with its source.
- Map: shared-detail links long-dashed; chips **Shared details** (on / off) and **Current only** (hides ended relations; off = all time). Ended relations dimmed.
- Banner "Possibly the same: A and B (same email)" on the detail and at the top of Entities > Questions.
- Entities > Questions also lists the entities with values not confirmed yet; Library > Wiki Review shows their count with Check in Entities.

## What you can do

- Click a source chip: where it came from and when, **Open** it (the chat, email, page, document), **Confirm: it is right**, or **Not right: remove it** (the value or relation goes; page history keeps it).
- Answer **Is this right?** cards (Needs you, Entities > Questions): extraction asks once per new unconfirmed detail or relation. Yes = confirmed; No = removed. Confirming in the window settles the card.
- History: click "from ..." to open the source. Also lists facts (dated) and page edits with no recorded change (made outside the window).
- Merge suggestions: same kind + same email or phone. **Merge** folds the second into the first; **Not the same** is remembered and never suggested again (the map link stays).
- Merging keeps each value's source and confirmed state.

## Agent tools

- `link_entities` relate takes `since` / `until` (relate again to change them); get shows dates, "(ended)", and an "Unconfirmed" line the assistant asks about before relying on it. Confirming is yours only.

## Settings

- None. Shared-detail and source rules are fixed.

## Automations

- Harvest and chat extraction record sources and ask Is this right? questions: [[Manual/Harvest]].

## Tips & limits

- The entity page keeps relation dates in frontmatter (`relation_dates: ["works_at [[Acme]]: 2019..2022"]`); sources stay in the app's database, not on the page.
- Is this right? cards share the 100 pending questions cap with other entity questions.
- Forget deletes the entity's sources too.

## See also

- [[Manual/Entities]]: the panel, fields, relations, map
- [[Manual/Wiki review]]: unconfirmed claims on wiki pages
- [[Manual/Harvest]]: what extraction reads
