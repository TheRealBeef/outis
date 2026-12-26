---
area: documents
title: Exporting LaTeX
summary: "Agent guide to LaTeX exports in Outis: export a document or research report as a themed .tex + PDF zip, pick theme and variation, hand the file to the user, and restyle or extend the sources in the sandbox; calls to copy, by level."
aliases: [LaTeX export guide, LaTeX themes guide, Export guide]
---
# Exporting LaTeX

Agent guide to LaTeX exports in Outis: export a document or research report as a themed .tex + PDF zip, pick theme and variation, hand the file to the user, and restyle or extend the sources in the sandbox; calls to copy, by level.

The export typesets the saved document with TeX in the sandbox: a zip with `main.tex`, the theme class, `outis-base.sty`, `outis-load.tex`, `fonts/`, `latexmkrc`, the images and the PDF (without a sandbox: the sources only, and the result says so). Class options and macros: [[Manual/Agent/LaTeX#Theme classes]]. Every call below runs as written.

## L1 export with the defaults

`manage_documents` `export` with `format: "latex"`; theme and variation left out = the user's Settings defaults (documents and research reports have their own). Default `dest` is the workspace (`exports/` in the chat folder, never overwrites).

```json manage_documents expect=latex
{"action": "export", "document_id": "<document id>", "format": "latex"}
```

- `dest: "attachment"` gives a download link instead: put that link in your answer.
- Research reports: `manage_research` `export` takes the same arguments and uses the report themes (title page, contents, bibliography, appendix).

```json manage_documents expect=Download
{"action": "export", "document_id": "<document id>", "format": "latex", "dest": "attachment"}
```

## L2 theme and variation

- `theme`: `classic`, `modern`, `academic`, `tufte`, `memo` (documents); `briefing` (research reports only).
- `variation`: `neutral` (greys, the theme's font), `accent` (theme colour, the other font family), `app` (the app's colours and fonts, compact), `print` (two columns).
- Pick from what the document is: letter or memo -> `memo`; paper with equations -> `academic`; notes with margin remarks -> `tufte`; general -> `classic` or `modern`; printing -> variation `print`.

```json manage_documents expect=academic/print
{"action": "export", "document_id": "<document id>", "format": "latex", "theme": "academic", "variation": "print"}
```

```json manage_documents expect=memo/accent
{"action": "export", "document_id": "<document id>", "format": "latex", "theme": "memo", "variation": "accent", "path": "/workspace/exports/notes-memo.zip"}
```

## L3 restyle or extend the sources

When the user wants changes the themes do not offer (a custom title block, a TikZ figure, a different table):

1. Export to the workspace (L1).
2. Unzip it with the bash tool and edit `main.tex` (class line options: `colour`, `fonts`, `density`, `kind`, `paper`; macros `outisbox`, `outistiles`, `outistblr` ...).
3. Build in that folder: `latexmk -xelatex -interaction=nonstopmode -halt-on-error -no-shell-escape main.tex` (its `latexmkrc` picks XeLaTeX); on an error `grep -n -A3 '^!' main.log | head -40`.
4. Check a page: `pdftoppm -png -r 80 -f 1 -l 1 main.pdf page` then `inspect_media`.
5. Hand over the PDF from the workspace, or zip the folder again.

Writing TikZ, pgfplots and tables by hand: [[Manual/Agent/LaTeX#TikZ diagrams]], [[Manual/Agent/LaTeX#pgfplots]].

## Maths in documents

- Write `$...$` inline and `$$...$$` display maths in the document itself; the export typesets the same source (amsmath, amssymb, mathtools, bm). Macro definitions (`\newcommand`, `\def`) are refused: write the expansion out.
- Word and PDF exports (`format` docx / pdf) also typeset equations when the sandbox runs TeX.

## Errors and repairs

- `briefing` on a plain document is refused (report-only theme): use `classic` or `modern`.
- A TeX error leaves `build-errors.txt` in the zip with the log lines; most come from raw LaTeX pasted into the document: fix the document text and export again.
- `This document wraps a PDF`: its filled PDF comes from the editor's Export PDF; export md, docx or html for its text.
