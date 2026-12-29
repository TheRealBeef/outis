---
area: files
title: Files and shell
summary: "The workspace folder, the agent's file tools (read, write, edit, patch, search, PDF and OCR), shell and Python, background jobs, oversized-output files."
---
# Files and shell

The workspace folder, the agent's file tools (read, write, edit, patch, search, PDF and OCR), shell and Python, background jobs, oversized-output files.

## What it is

- Workspace: one server folder per user account, sent with each agent message. File tools confined to it; shell starts there but is not sandboxed by it.
- File tools: read, write, edit, patch, list, find, grep files on disk (not editor documents: [[Manual/Documents and library]]).
- Shell: `bash` and `python` tools: in a sandbox container over SSH (`OUTIS_SHELL_SSH_TARGET`), else in the app container.
- Background job: `bash` command with first line `#!bg`; runs detached, agent continues when it ends.
- All file and shell tools admin only (single-user owner counts as admin).

## Where in the UI

- Composer "+" (More tools) > Workspace: opens the folder picker. Agent personas only (hidden in Chat).
- Composer pill (folder icon + folder name) while set: click = picker, x = clear.
- Folder picker ("Select workspace"): browse folders (no hidden / symlinked, max 500) or type a path + Enter.
- Chat: each tool call shows as a tool row; diffs for `edit_file`; approval cards for held shell calls ([[Manual/Safety and approvals]]).
- Settings > Agent Tools > Tools card, Files and Shell & code groups: tool on/off switches (gear opens the tool's settings). Approval rules (watch / hard-block lists): Settings > Security > Approve, Advanced.

## What you can do

- `/workspace [set <path> | clear | pick]`: [[Manual/Reference/Slash commands#/workspace]]

### Set the workspace

- `/workspace` (alias `/ws`) alone: show current folder.
- `/workspace set <path>` (also `cd`, `use`): checked on the server; a file, missing folder, root or sensitive dir is refused.
- `/workspace pick` (`browse`, `open`): picker. `/workspace clear` (`off`, `none`, `unset`).
- Default for new browsers: `OUTIS_WORKSPACE_DEFAULT`; Docker path mapping: [[Manual/Reference/Env vars#Container and workspace mounts]].
- Chats the agent creates copy the creating chat's workspace.
- In the default workspace each chat starts in its own folder `/workspace/Chats/<chat> (<id8>)/` (project chat: `/workspace/Projects/<id>/`): relative paths, `ls` / `grep` without a path, the shell's working directory. `/workspace/Shared/` is for every chat. Another chat's or project's folder: reads run; changes are reviewed and need the agent's `reason` ([[Manual/Workspace#Chat folders]]).

### Ask the agent to work on files

- "Read X", "fix the bug in Y", "find all TODOs": agent uses `get_workspace`, `ls`, `glob`, `grep`, `read_file`, then `edit_file` / `apply_patch` / `write_file`.
- Many files: `read_file` `paths` (one result, a section and source per file), `apply_patch` for several edits or new files; copy / move / remove with `cp` / `mv` / `rm` in `bash` (globs).
- PDFs: `web_fetch` with `url` (URL or `/workspace/*.pdf`) + `query`: focused passages; only values in them count as verified. Images with text: `extract_text`; QR codes, Data Matrix and barcodes in an image or PDF: `extract_text` with `mode: codes` (format, text, position; what a code says counts as outside content). Pictures, video, PDF figures: `inspect_media` ([[Manual/Media and gallery]]).

### Run commands yourself

- Code block in an answer (python, bash/sh, javascript, html): Run button (play icon); output under it.
- Python and bash run in the agent shell's sandbox (SSH container, else local bubblewrap; none: Run refuses). Admin only, 30 s; hard-block rules and `sudo` refused; no card. JavaScript runs in the browser (10 s); HTML previews.
- Code document in the editor: Run does the same.
- Workspace window: right-click a folder > Open terminal here: a command line in that folder of the sandbox, same rules ([[Manual/Workspace#Right-click on files]]).

### Run commands through the agent

- Agent `bash`: git (your Forgejo: [[Manual/Git forge]]), builds, running programs. Default limit 120 s. Read-only commands (`grep`, `rg`, `sed -n`, `head`, `tail`, `wc`, `awk` print, `find`, `ls`, `cat`, `git status` / `diff` / `log`) run without review.
- Agent `python`: computation, data processing, scripts. Limit 1 h.
- Longer scripts are reviewed before they run; watch-list matches go to the reviewer; hard-block matches never run ([[Manual/Safety and approvals#Approval rules and trust]]).
- Scripts can call this turn's tools: `ody <tool> key=value` (bash) or `from outis_tools import call; call('<tool>', key=value)` (python). Each call checked like a direct one.
- `run_scope` `outis` / `host`: one call outside the sandbox; read-only runs, the rest reviewed, card when unsure (setting: [[Manual/Safety and approvals#Outside the sandbox]]).

### Python packages

- Preinstalled: numpy, pandas, scipy, matplotlib, openpyxl, python-docx, pypdf, pillow, requests, lxml, manim, zxing-cpp and more (`install_packages action=list`).
- Settings > Agent Tools > Python packages: install, remove, reinstall, reset; versions, errors, log; PyPI search. Shared venv or a chat's / project's own (deleted with it). What you install here counts as approved for the agent.
- Agent: the `install_packages` tool (`packages`, `scope` current / chat / project / shared) is the only way it installs. Names preinstalled or approved by you before: reviewed, card only when the reviewer is unsure or under Manual. A new name: always your card, with its PyPI facts (version, summary, release date and age, first release, wheel or source only, homepage, licence); your Yes remembers the name. Wheels only (dependencies too) unless the agent asks for `source_build` (always your card). `action=info` reads PyPI (outside content). Needs PyPI egress.
- Package managers in `bash` / `python` (pip, `python -m pip`, uv, pipx, conda, npm / pnpm / yarn / npx, cargo, gem, go install, apt, `setup.py install`, subprocess / `os.system` strings, `import pip`) are refused before review, with a pointer to `install_packages`; `pip list` / `show` / `freeze` still run. In the sandbox image `pip` / `pip3` print the same pointer for the agent user.
- No package user (`OUTIS_SHELL_PKG_SSH_TARGET`): the agent's shell can modify installed venvs; set up the package user.

### Archives

- `extract_archive` (`path`, `into`): .zip / .tar* into a new folder (no overwrite; links, `..`, absolute, hidden members skipped; upload caps). Trash-able.
- .7z etc.: `bash` `7z` / `unzip` / `tar -x` in the sandbox; a one-line unpack into the workspace that replaces no file (`unzip -n`, `tar -xkf`) needs no review before outside content.

### Background jobs

- First line `#!bg` (also `#bg`, `@background`): runs detached; chat not held.
- When it ends (or fails, or hits 1 h) the agent gets the result; you always get a follow-up.
- `manage_bg_jobs` `list` / `output` / `kill`; records 1 h. Job output (and the follow-up) goes through the tool result size: over it, saved to a file like any big result ([[#Oversized tool output]]).
- Restart-safe (exit-code file). Sandbox jobs end with their SSH session.

### Workspace files

- Workspace window (stripe icon, `/open workspace`): browse, preview, upload files / folders / `.zip`, rename, move, delete to Trash, clean up chat uploads, Add to Library, Ask the agent: [[Manual/Workspace]].
- Uploads are your own data; "From outside sources" ones are untrusted until marked in [[Manual/Trust]]. Attachments are stored once, in the chat's folder (`Chats/<chat> (<id8>)/Uploads/`, [[Manual/Workspace#Chat folders]]); the agent gets `path=/workspace/...`, the same for file tools and bash / python. A sandbox call failing on an app-container path gets a `run_scope="outis"` hint.

### Oversized tool output

- No result-count caps: list and search tools (memories, tasks, entities, notes, documents, chats, skills, research, wiki listings, `ls` / `glob` / `grep` with `max_results` 0) return every match; `limit` is optional; a capped read says how many exist and how to get all. A long result goes to a file (below), not cut.
- One tool result: up to 100,000 chars (MCP 50,000); one step's results together: 200,000 (largest saved first). Smaller model windows scale down (15% / 30% of the window, at least 8,000 / 16,000 if that fits, never over 25% / 50% of what the system prompt leaves). Set on [[Manual/Context settings#Tool results]].
- Over that: full text saved in the chat's folder, next to its uploads: `Chats/<chat> (<id8>)/tool-output/` (project chat: `Projects/<id>/tool-output/<chat> (<id8>)/`). `.json` when the whole output is JSON (`jq` works), else `.txt`. Shown in the Workspace window; moves with the chat folder. No chat (Nobody mode, a job without one) or a chat confined elsewhere: server-only spill dir, read only by that owner's agent (`read_file` / `grep`). The model gets ~1,500 chars of start + end, the path and how to read it. `read_chat` names the file of an earlier spilled result.
- Reading it: `sed -n 'A,Bp' FILE`, `grep -n PATTERN FILE`, `head` / `tail`, `wc -l`, `awk '{print}'`, `rg`, `find`: read-only, no card or reviewer as a one-line command without `\`, `<`, `>`, backticks or `$(` (those are reviewed, e.g. most `grep -P` patterns; `sed -i` is a write; awk with `ENVIRON`, `PROCINFO`, `ARGV` is reviewed). Or `read_file` offset/limit, the `grep` tool.
- Remote sandbox: the shell sees only the shared `/workspace`; a chat-folder spill is named by its sandbox path, a server-only one says to use `read_file` / `grep`.
- Little room left before auto compaction ([[Manual/Context and compaction#Auto compaction]]): one step's results share the room still free (smallest kept whole first); a result over its share is saved the same way with a shorter preview (at least 1,500 chars) and the note "little room left in context": the agent reads the rest from the file in parts. Your answers, granted tools, plans, goal checks and paged reads are never cut this way.
- `read_file` and document reads page instead (100,000 chars per call, never saved): the result ends "N more lines: read_file offset=...".
- Files kept 7 days, max 200 MB per chat folder, 20 MB per file (bigger: first 15 MB + last 5 MB, so the shown end is in the file). Shells capture up to 2 MB.

## Agent tools

- `read_file`: [[Manual/Reference/Tools#read_file]]
  - Local file, paged by lines: `offset` (1-based line) / `limit` (lines); a long file ends with where to go on. URLs: use `web_fetch` ([[Manual/Web search and watch]]).
- `write_file`: [[Manual/Reference/Tools#write_file]]
  - Create or overwrite one file. Write guard applies.
- `edit_file`: [[Manual/Reference/Tools#edit_file]]
  - Exact `old_string` > `new_string` (unique, or `replace_all`). Shows a diff.
- `apply_patch`: [[Manual/Reference/Tools#apply_patch]]
  - Multi-file patch: `*** Begin Patch` / `*** End Patch` with Add File, Update File, Delete File.
- `glob`: [[Manual/Reference/Tools#glob]]
  - Pattern like `**/*.py`, newest first. `max_results` (default 1000, 0 = all).
- `grep`: [[Manual/Reference/Tools#grep]]
  - Regex over a tree or one file (ripgrep, respects .gitignore). Returns file:line:match. `glob`, `ignore_case`, `max_results` (default 1000, 0 = every match; no maximum). Shell `grep` / `rg` work too.
- `ls`: [[Manual/Reference/Tools#ls]]
  - Folders first, then files with sizes; every entry.
- `get_workspace`: [[Manual/Reference/Tools#get_workspace]]
  - Absolute workspace path. Called when you say "the project" / "this folder".
- `extract_archive`: [[Manual/Reference/Tools#extract_archive]]
  - .zip / .tar* into a new folder; returns it + skipped members.
- `extract_text`: [[Manual/Reference/Tools#extract_text]]
  - Local OCR of an image: text + pixel coordinates; `mode`, `min_confidence`.
- `bash`: [[Manual/Reference/Tools#bash]]
  - Shell command (container or sandbox). Prefer file tools for files.
- `host_shell`: [[Manual/Reference/Tools#host_shell]]
  - Command through a terminal client's host bridge, only when present.
- `python`: [[Manual/Reference/Tools#python]]
  - Python code; prefer dedicated tools when one fits.
- `manage_bg_jobs`: [[Manual/Reference/Tools#manage_bg_jobs]]
  - `list` (this chat's jobs), `output` (job_id), `kill` (job_id; ends the process tree).

## Settings

- [[Manual/Reference/Settings#Agent loop]], [[Manual/Reference/Settings#Files]], [[Manual/Reference/Settings#Python packages]]
- `tool_output_spill` (default on): save oversized output to a file instead of cutting it.
- `file_write_guard` (default on): `write_file` refused over an existing file not read in this chat, or changed since it was read. Agent cannot turn it off.
- `tool_path_extra_roots` (default empty): extra absolute folders file tools may reach, one per line.
- `python_packages_allow_custom_index` (off) + `python_packages_index_url`: pip from your own https index instead of PyPI.
- Sandbox shell env: `OUTIS_SHELL_SSH_TARGET`, `_PORT`, `_KEY`, `_KNOWN_HOSTS`, `OUTIS_SHELL_WORKDIR` (default `/workspace`): [[Manual/Reference/Env vars#Approvals, sandbox shell and MCP]].

## Automations

- No built-ins. Automation tool families: Files (file tools, `extract_text`, `inspect_media`, `transcribe_media`) and Shell (sandbox) (`bash`, `python`, `manage_bg_jobs`): [[Manual/Automations and wizards]].

## Tips & limits

- Always blocked, any root: `.ssh`, `.gnupg`, shell rc files, key/token/env files, app state in the data folder (database, settings, keys).
- Without a sandbox, `bash` / `python` run next to the app database and secrets: high risk; reviewer told so.
- Plan persona blocks `bash` / `python`; read tools (`read_file`, `grep`, `glob`, `ls`) stay ([[Manual/Plans and checklists]]).
- Chat attachments: `read_file` opens the manifest's `path=` even with another workspace set (your own uploads only, read-only).
- Wrong file edited? Shell changes have no Trash; use git or backups.

## See also

- [[Manual/Safety and approvals]]: reviewer, watch and hard-block lists
- [[Manual/Media and gallery]]: `inspect_media`, `transcribe_media`
- [[Manual/Git forge]]: agent git with your Forgejo, Outis' own source
- [[Manual/Documents and library]]: editor documents (not disk files)
- [[Manual/Manual]]: all areas
