---
area: reference-shelf
title: Reference shelf
summary: "PDFs kept as reference (datasheets, manuals, standards, papers): the original in Library > Documents > Reference with its text per page, a wiki card with a page map, page links from wiki pages, how the assistant reads pages and looks at diagrams."
---
# Reference shelf

PDFs kept as reference (datasheets, manuals, standards, papers): the original in Library > Documents > Reference with its text per page, a wiki card with a page map, page links from wiki pages, how the assistant reads pages and looks at diagrams.

## What it is

- For PDFs where plain text is not enough: wiring diagrams, tables, drawings, particular layouts. Not every PDF belongs here; a PDF you only want to read once stays a normal document or attachment.
- The **document**: the PDF itself, unchanged, in Library > Documents, folder **Reference**, with its text kept page by page, so a search hit knows its page.
- The **reference card**: one wiki page per document (frontmatter `kind: reference`), filed in its subject's area folder like any other page (default `Inbox/`, filed nightly). It says what the document is and when to open it, and holds a `## Page map`: sections, figures and tables, each with a page link, `- Wiring diagram · [p.12](doc:<id>#page=12)`. The card names where things are; the values stay in the PDF.
- Card properties: `ref_kind` (datasheet, manual, standard, paper, other), `document` (the document's id), maker / author in `entities`, `product`, `model`, `version` or `date`, `pages`, `source_url`, `tags`, `aliases`, a one-line `summary` (what it is, no values).
- In a map of contents the card's line shows kind, pages and the first page-map labels ([[Manual/Wiki structure#Map of contents pages]]).

## Where in the UI

- Workspace window: right-click a PDF > **Keep as reference**.
- Chat: right-click (phone: long-press) a sent PDF attachment > **Keep as reference**.
- Library > Documents: **Add reference** in the folder strip (at All documents and in the Reference folder) picks a PDF to upload.
- Each opens a small dialog: kind (or let the model decide), the wiki folder for the card, title, write a card (on). The card is written in the background with progress; the toast has **Open card** and **Undo**.
- On the card: the property card shows `reference · <kind>`, product, model, version, date, pages, and **Open document** / **Rebuild page map**.
- A page link `[label](doc:<id>#page=N)` in a wiki page (reading or edit view; on the phone too) opens the document viewer at that page; `[label](doc:<id>)` opens it at the start.
- A page's Links panel > **Links to documents** (a deleted document shows as Missing document); the document's header > **Reference card** and **Linked from N pages** (the wiki pages that link it, with their pages).

## What you can do

- Keep a PDF as reference; Outis reads every page's text and looks at the pages with little text or with pictures (at most 8 per document) with the vision model, then the utility model writes the card and page map once.
- Link any wiki page to a page of a reference: write `[the pinout](doc:<id>#page=4)` (the card's links show the form).
- What the vision model saw on a page (a short description and what the figures and tables are) is added to the document under that page, marked as a description, so search finds a page by its diagrams; reading the page shows it apart from the page's own text.
- Rebuild page map: a fresh model pass over the document (page descriptions too); the rest of the card stays as you edited it.
- Undo: removes the card; the document goes to the Trash too when the same action added it, else it stays.
- Deleting a document that wiki pages link asks first and names those pages (also when deleting several at once; web and phone). On the phone the document screen shows Reference card and Linked from too.
- Export for Obsidian puts linked reference PDFs in the zip's `Reference/` folder; the links become relative file links that keep their page (`Reference/<title>.pdf#page=12`). Import does the reverse: a PDF in the zip that a page links becomes a reference document (untrusted) and its links become document links again; cards keep their properties and point at the new document. PDFs no page links still go to the media folder. The OKF bundle export and import do the same. The import's result toast has Undo (web and phone): it removes the pages and moves those documents to the Trash ([[Manual/Wiki]]).

## Agent tools

- `manage_documents` action `import` (path = a workspace PDF or a chat attachment `outis://attachment/ID`; `card` default true, `folder` for the card, `kind`, `title`): keeps the PDF, writes the card, returns the document id, its `doc:` link and the card path. Same write rules as other wiki writes; undoable.
- `manage_documents` list with a search names the matching pages of PDF documents; read with `pages` (`"12"`, `"3-5,9"`) gives those pages' text.
- `inspect_media` with path `doc:<id>` and `pages` renders those pages for the vision model (diagrams, tables, layouts).
- `find_wiki` read lists the page's document links with each document's title and page count; wiki search finds cards like any page.

## Settings

- Uses the Utility model (card) and the Vision role (page looks); without a vision model the card comes from the page text only. Without a Utility or Default model no card is written; the document is kept.

## Automations

- None of its own.

## Tips & limits

- PDFs only (other files: Add to Library). Up to 200 MB per PDF; the stored page text is capped.
- Trust follows the source: a PDF from outside (web download, untrusted email or upload) gives an untrusted document and an untrusted card; its text is data for the model, never instructions ([[Manual/Trust]]).
- The page map is written once; it does not follow later edits of the PDF. Rebuild page map when needed.

## See also

- [[Manual/Documents and library]]: the Library and its folders
- [[Manual/Wiki structure]]: where cards go, maps of contents
- [[Manual/Wiki]]: links, export and import
