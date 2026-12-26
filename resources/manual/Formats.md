---
area: formats
title: Formats
summary: "Writing guides for kinds of documents (weekly report, log entry, repo conventions, ...): yours in Formats/, a project's own version that adds to or replaces one, given to Outis before it writes that kind of document (a chat Format chip, an automation's format, a skill's format, or Outis reads one itself), refined in a chat with Outis."
---
# Formats

Writing guides for kinds of documents (weekly report, log entry, repo conventions, ...): yours in Formats/, a project's own version that adds to or replaces one, given to Outis before it writes that kind of document (a chat Format chip, an automation's format, a skill's format, or Outis reads one itself), refined in a chat with Outis.

## What it is

- A **format** is a style guide for one kind of document: structure and order, lengths, registers (where terse, where fluid), wording habits (verbatim phrases, punctuation, units, language), precision rules, how repeats are marked, what never to do. Tendencies with short quoted examples, not a template to fill in. It is brought in **before** writing.
- **Guides** live in `Formats/<name>.md` (an internal wiki folder, shown in the Formats view). They cover most cases.
- **A project's version** lives in the project's wiki folder: `<project folder>/Formats/<name>.md`. Its frontmatter `format_mode` says what it does:
  - `extends` (default): the guide, then the project's additions under "For this project".
  - `replaces`: only the project's guide.
- None are built in: every format is yours to edit, rename or delete. Two names have a job of their own when you have them: **Log** (project Log entries) and **Repo conventions** (chats of a project with Code on). A guide with `stub: true` is a start to refine; a stub with no project version is never loaded on its own (only when picked).
- Only trusted text goes to the model: after an edit by an untrusted source, the newest trusted version is used until you trust the change (Trust).
- A document written in a format may say so in its frontmatter (`format: Log` on a project's `Log.md`).

## Where in the UI

- **Library > Formats** (deep link `#open=library&tab=formats`, one guide `&formats=<name>`, a project's versions `&project=<project id>`): the list with search, **Every project** (pick one to see its versions marked), **Select**; click a format to read it beside the list, with the projects that tailor it below.
- **Composer**: `/attach` > **Formats** adds a Format chip; pin it to keep the guide for the whole chat.
- **Automation form**: **Format** (under what each run is given).
- Phone: Wiki > **Formats** tab (list, project picker, both versions, Refine with Outis, Add to it / Replace it).

## What you can do

- **Refine with Outis**: opens the guide's chat (a review chat bound to the page): Outis asks for real examples of your writing and what you like in them, then edits the guide (small changes directly, a whole new text as a rewrite card). Every change is in the page history.
- **Tailor it for** a project: **Add to it** (the guide plus the project's additions) or **Replace it** (starts as a copy).
- **New format**: an empty guide to write or work out with Outis.
- **Edit**: the guide opens in the tab as a wiki page; Back returns to the list.
- **Rename**: click its name (or right-click > Rename…). Automations, skills, chats and project versions that use the old name still find it.
- **Move to Trash**, with Undo; several at once with Select.

## Agent tools

- `find_wiki` `{"action": "format", "target": "<name>"}`: the guide as the model gets it (this chat's project version applied); no target lists the guides. Outis reads one before writing a document of that kind.
- `automation_settings` `context.format`: the guide each run's output follows.
- A skill page's frontmatter `format: <name>`: the skill tells Outis which guide to read before writing its result.
- Chats of a project with the **Code** section on get the project's **Repo conventions** guide in the project context every turn (not a bare stub).

## Settings

None.

## Automations

- An automation with a **Format** gets the guide (its project's version when its chat is in a project) in each run's instructions.

## Tips & limits

- A guide's text in context is cut at 12,000 characters (the rest: read the page); a turn takes at most 3 Format chips.
- Names have no slashes; a project's version has the name of the guide it tailors (an old name counts).
- The kind is always chosen (a chip, a field, a skill, the assistant naming it); text in your message never picks a guide.

## See also

- [[Manual/Projects]]: projects and their wiki folder
- [[Manual/Wiki]]: pages, history, internal folders
- [[Manual/Automations and wizards]]: the automation form
- [[Manual/Trust]]: why an untrusted edit waits
