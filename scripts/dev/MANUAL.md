# Writing the manual

Rules for whoever fills an area page under `resources/manual/`. This file is not installed.

## How the manual works

- One hand-written page per area: `resources/manual/<Page>.md`. The map of areas is `coverage.json`; the index is `Manual.md`.
- Generated reference pages (`Manual/Reference/Tools`, `Settings`, `Slash commands`, `Automations built-ins`, `Wizards`, `Shortcuts`, `Env vars`) are built from the source by `src/vault/manual/reference.py`. Never hand-write lists that are on them: link to them.
- On startup the app installs every page into each user's wiki folder `Manual/` (read-only, frontmatter `type: manual`). A page is rewritten only when its shipped text changed. Users keep their own notes in `Manual/Notes/` ("Make a personal copy").
- The agent finds sections with the manual map (`manage_wiki` action `manual`, filters `area`, `tool`, `panel`, `kind`, `query`; `src/vault/manual/map.py`) or wiki search, and reads one section at a time (`manage_wiki` read, target `Manual/Wiki#Bulk tidy`). Lookout, wizards and the area skills (`resources/skills/outis/*`) point at sections. So every section must make sense alone.
- Sections others quote are cut: Lookout pane at `LOOKOUT_PANE_MANUAL_CHARS` (2400), a wizard's manual section at `WIZARD_MANUAL_CHARS` (1200). Put the key facts first.

## Your page

- Keep the frontmatter: `area` (the id in `coverage.json`), `title`, `summary` (one line, what the area is). Delete `status: stub` when the page is written.
- Line after the `# Title`: the summary again, as plain text.
- Fixed sections, in this order, all `##`, none renamed or dropped: What it is / Where in the UI / What you can do / Agent tools / Settings / Automations / Tips & limits / See also. Nothing to say: write `None.`
- `###` subsections inside a section are fine (one per feature, e.g. `### Bulk tidy` under What you can do) and are the targets of section links. Short, unique headings.
- Replace every `Not written yet.` The pre-filled bullet lists (tools, settings, slash commands, automations, wizards) are your inventory: keep every item, add what each one is for.
- Size goal 16,000 characters per page body, frontmatter not counted (`MANUAL_PAGE_CHARS_GOAL`): one read shows it whole. A goal, not a limit: a page may pass it when splitting reads worse, but only with a written reason in its frontmatter (`size_goal_exceeded: <why>`); `python scripts/dev/generate_manual.py --check` warns about every over-goal page. Leave >= 300 characters headroom after a batch, so the next small addition fits; trim wording, never facts (merge a bare inventory line like "- `tool`: [[link]]" into the bullet that explains the item, keeping the backticked name). Body sizes: `len(p["body"])` over `src.vault.manual.installer.build_pages()`. Too big: move detail into `###` subsections that stay terse, or split the area (new page + `coverage.json` entry + index line).

## Style: short

- Fragments fine. No articles, filler, hedging, pleasantries, marketing. `[thing] [does what]. [limit].`
- Facts only: what, where (panel > tab > button), how (click path, slash command, tool action), limits, defaults.
- Name UI as the UI labels it (button text, tab names). Name tools, actions, settings, env vars in backticks, exactly.
- One-time connect flows (`kind: setup`: model host, email account, TickTick, tool server) are "set up", opened with `/setup <name>`; repeatable ones are wizards, `/wizard <name>`. In prose say "set-up flow" for these, not "wizard".
- The app is "Outis". Never "Odysseus" (the upstream name; only in the fork credit) or "Eurylochus" in prose.
- No emoji. Plain markdown: headings, bullets, short tables, inline code.
- Pictures: only where one shows what words cannot (a render, a busy window). File in `resources/manual/Attachments/<Page>/<name>.webp` (`.webp` / `.png`, each <= `MANUAL_FILE_MAX_BYTES` 400 KB; small, cropped to the window, made from a fresh render or a browser test shot), embedded on its own line `![[Manual/Attachments/<Page>/<name>.webp]]` with an italic caption line under it saying what it shows. Installed beside the pages into `Manual/Attachments/<Page>/` (kept out of the Gallery). Remake them when the UI or the renders change.
- Agent guide pictures: one per visual example, right under its block (`![[Manual/Attachments/Agent/<guide>/<slug>.webp]]` + an italic caption saying what to check), start / middle / end strip (320 px frames) or one frame for cards and titles, made from the guide's own calls: `OUTIS_GUIDE_DUMP=<dir>` keeps each call's file; `scripts/dev/manual_guide_pictures.py --raw <dir>/raw --raw2 <dir>/raw2` (table of picture, frame times at the beats the caption names, crops / face close-ups, caption) writes the pictures, re-places its own embeds (matched by the call's JSON; hand-added embeds stay) and remakes the labelled Visuals sheets (theme fonts, plain words); `--probe <slug>` shows 8 timed frames for picking times. Rerun after an engine change that alters the look, and check each caption against its frames.
- Write for two readers at once: the user skimming, the agent that must act right after reading one section.

## Links

- Wiki links with the folder: `[[Manual/Wiki]]`, a section `[[Manual/Wiki#Bulk tidy]]`, a reference item `[[Manual/Reference/Tools#manage_wiki]]`, `[[Manual/Reference/Settings#Approvals]]` (Settings sections are `##` headings; one key is a bullet, link its section).
- Every link must resolve to a shipped page and an existing heading.
- See also: the 2-5 most related area pages.

## Verify every claim against the code

- Before writing a behaviour, find it: the route (`src/<key>/routes.py` or `src/<key>/routes/`), the tool (`src/tools/impl/`, `src/tools/schemas.py`), the JS that draws the button (`static/js/`), the setting default (`src/settings/store.py`), the constant (`src/constants.py`).
- Trust the source, not other pages.
- Unsure and can't check: leave it out.
- After editing run:
  - `python scripts/dev/generate_manual.py --check` (coverage)
  - `python scripts/dev/generate_manual.py --out $TMPDIR/manual` to see the pages as installed.

## Adding coverage

- New tool / setting / slash command / built-in action / wizard / shortcut: claim it in the right area of `coverage.json` (settings and patterns take `*`), then mention it on that page (tools as `` `name` ``, slash commands as `/name`, actions and wizards as `` `id` ``). `--check` lists anything unclaimed.
- New area: entry in `coverage.json`, then `python scripts/dev/generate_manual.py --stubs` creates its stub (never overwrites), then a line in `Manual.md`.
