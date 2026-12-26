---
area: workspace
title: Workspace
summary: "The Workspace window: browse, preview, upload (files, folders, .zip), rename, move, delete to Trash, clean up chat uploads, hand files to the Library or the agent, open a terminal in a folder."
---
# Workspace

The Workspace window: browse, preview, upload (files, folders, .zip), rename, move, delete to Trash, clean up chat uploads, hand files to the Library or the agent, open a terminal in a folder.

## What it is

- A file browser for the agent's workspace folder, the one its file and shell tools work in ([[Manual/Files and shell]]). Paths show as `/workspace/...`, the path the agent uses.
- Root (picker atop the folder list): This chat = the open chat's workspace (project chat: the project's folder `Projects/<id>`; else the folder picked for the chat or the default workspace); Default workspace = `OUTIS_WORKSPACE_DEFAULT` (else the agent's own folder). Works with no chat open.
- Layout of the default workspace: `Chats/<chat> (<id8>)/` per chat, `Projects/<id>/` per project, `Shared/` for every chat ([[Manual/Workspace#Chat folders]]).
- Runs on the app server, so the remote sandbox (shared `/workspace` mount) and local mode behave the same.
- Admin only (single-user owner counts), except your own project's folder. The default workspace holds every project's folder under `Projects/` (the admin sees them all there). The admin can open another user's chat or project workspace (`session_id`); there that user's trust marks, Trash and Library apply (an outside file stays outside, a trashed file is in their Trash, an import lands in their Library).
- Uploads are your own data. "From outside sources": untrusted until marked in [[Manual/Trust]] (store Workspace files); rows show an "outside" tag.

## Where in the UI

- Workspace stripe icon (hide it in Settings > Appearance > Windows). `/open workspace`; shortcut `open_workspace` ([[Manual/Reference/Shortcuts]], unbound by default).
- Left: folder tree (open folder, its parents and siblings), Clean up. Middle: breadcrumb, toolbar (Files, Folder, New folder, Zip, From outside sources), list. Right: preview.
- Composer "+" (More tools) > Upload to workspace: Files... / Folder..., with the From outside sources box.
- Drop files on the chat: dialog Attach to message / Upload to workspace (folders: workspace only). The attachment strip still attaches directly.

## What you can do

### Chat folders

- `Chats/<chat name> (<id8>)/`: one per chat, made on first use (first attachment or first file / shell call). Its agent starts there: relative paths, `ls` / `grep` without a path, the shell's working directory (local and sandbox). The name stays when the chat is renamed (a `.outis-chat` marker names the chat; a not yet titled chat gets `Chat (<id8>)`).
- Attachments of a message are stored once, in `Chats/<chat>/Uploads/` (project chat: `Projects/<id>/Uploads/<chat> (<id8>)/`): previews, downloads and history show that file (same id). Renaming or moving it there breaks its preview in the chat. Incognito turns keep them in the app's upload folder.
- Oversized tool output of a chat is saved next to its uploads, in `Chats/<chat>/tool-output/` (project chat: `Projects/<id>/tool-output/<chat> (<id8>)/`), kept 7 days ([[Manual/Files and shell#Oversized tool output]]). Not uploads: "Unused uploads" never touches them.
- `Projects/<id>/`: the project's folder, home of all its chats ([[Manual/Projects]]). `Shared/`: for every chat, no limit.
- Another chat's or project's folder: the agent may read it (logged); a change there is reviewed and runs when the agent says why (`reason`); approved once, it stays open for that chat ([[Manual/Safety and approvals#Chat folders]]). You in this window are never limited.
- Chat to the Trash: its folder goes along (not listed separately); restore brings it back (a free name when the old one is taken, never over a folder); Delete for good removes it.

### Browse and preview

- Click a folder to open it; `..` row or breadcrumb goes up. Click a file: preview (text, markdown rendered, images, PDF; text capped at 2 MB). Download from the preview. Markdown from outside sources holds back remote images until Load images (they would tell their server you opened it).
- Keyboard: arrows move, Enter opens, Space selects, Shift+arrows extend, Ctrl+A all, Delete, F2 rename, Backspace up, Esc closes the preview, then clears a selection, then the window.

### Upload

- Toolbar Files (several; a `.zip` is unpacked into a new folder) or Folder (whole folder, paths kept), or drop files / folders on the list: they go into the folder shown. Unsafe zip members (`..`, absolute, hidden, links, encrypted, over-compressed) are skipped. Limits per upload (a `.zip` counted unpacked; also project Files and `extract_archive`): Settings > Agent Tools > Files > **Max upload size** (`workspace_upload_max_mb`, 4096 MB) and **Max files per upload** (`workspace_upload_max_files`, 20000), admin only, read at each upload; over a limit nothing of that upload is kept and the error names the setting. A taken name gets ` (2)`.
- Toast "N files uploaded to /workspace/..." (the folder open at that moment); with a chat open, Add to chat puts the chip in the composer.
- From the composer: files go to the chat's `Chats/<chat> (<id8>)/Uploads` (project chat: `Projects/<id>/Uploads/<chat> (<id8>)`; a new chat not sent yet is created first; no chat: `Shared/`). A removable chip "N files added to /workspace/..." goes with the next message: the agent gets the paths (not the file text) and opens them with `ls` / `read_file`. The chip alone does not mark the chat as having read outside content; opening a file from outside sources does.

### Right-click on files

- Right-click, the row's "..." button, or the menu key / Shift+F10 on a row. Shift / Ctrl click picks several; two or more show an Actions bar.
- Add to Library: imports as Library documents, no model. Files are your own data and import trusted; a file marked "from outside sources" imports untrusted. Undo in the toast.
- Read and file into Library/Wiki: imports, then starts an Organise run on those documents ([[Manual/Organise]]); every change has its own Undo.
- Ask the agent about these: In this chat / In a new chat: a chip with the `/workspace/...` paths; x removes it. Max 50 items. Offered only where `/workspace` is this folder: In this chat is off (with the reason) when the open chat works in another folder; In a new chat only for the default workspace. Same for an upload's Add to chat.
- Download (folder: `.zip`; the top folder as `workspace.zip`), Rename, Move (pick a folder), Delete.
- Open terminal here (admin; on a folder, the empty list area or a folder in the tree): a terminal under the list, started in that folder of the agent's sandbox. Each line runs once there as bash (30 s, no keyboard input, no full-screen programs); `cd` carries to the next line, nothing else does (variables, `export`). Up / Down: earlier lines; Ctrl+L or `clear`: clear; x closes it. Same rules as the Run button ([[Manual/Files and shell#Run commands yourself]]). A folder outside the sandbox's workspace is refused.

### New folder, rename, move, delete

- New folder: made in the folder open now (the prompt names it). New folder, Rename, Move: toast with Undo.
- Delete: to the Trash (Library > Trash, "Workspace files"), toast with Undo; restore puts it back under its old path.

### Space

- Toolbar > Space, or "What takes space?" in a folder's menu: a ring chart and a list of what is biggest below the folder. Click goes in, the middle of the chart goes up.
- Biggest files: the 100 biggest below the folder. Old and big: the same, not changed for the months you set.
- Tick rows: Move to Trash (Undo), Download, Open in Files. Space is freed only when the Trash is emptied; the view shows how much the Trash holds.
- Hidden, linked and private files are counted as one line, not named. Links are not followed; folders that could not be read are marked.
- Hidden folders a tool makes again (`.venv`, `.gradle`, `.mypy_cache`) are named and can go to the Trash, unless a git repository is inside. Moving a big folder can take minutes when the Trash is on another mount.
- "can be rebuilt" marks folders a tool makes again (environments, `node_modules`, caches). Sizes are kept for 5 minutes; Refresh measures again.

### Clean up

- Left > Clean up: folders of archived / deleted chats move to `Chats/Archived/`. Older than N days (0 = off; default from `workspace_cleanup_days`): anything in `Chats/Archived/` unchanged that long goes to the Trash (a live chat's folder never: it holds its attachments).
- Show list = preview; untick what to keep; Clean up now; toast with Undo. Also runs daily with Housekeeping (Archived chats and uploads) on the default workspace.
- A new upload to an archived chat's folder, or Unarchive of the chat, brings that folder back to `Chats/` (no second folder). Undo whose old name is taken meanwhile puts the item at a free name (`x (2).txt`).

## Agent tools

None. The agent works in the same folder with its file tools ([[Manual/Files and shell#Ask the agent to work on files]]).

## Settings

- `workspace_cleanup_days` (Settings > Library & Wiki > Trash; default 0 = off): `Chats/Archived/` items unchanged this long go to the Trash.
- Chat attachments always go to the chat's folder (no setting).

## Automations

- `housekeeping` "Housekeeping" option Archived chats and uploads: daily upload clean-up above.

## Tips & limits

- Switching the root (or the open chat on This chat) closes the preview and leaves Clean up: its list was for the other folder.
- HTML, SVG and scripts never open in the app: preview shows text, the file downloads.
- Hidden files and symlinks are not listed; sensitive names (keys, `.env`, app state) are refused.
- A non-admin without a project gets "Workspace files are admin-only." (their attachments still live in their own chat folders; non-admins have no file or shell tools); an archived project: restore it first.
- "No permission to change /workspace/...": the folder belongs to another account and the shared workspace group doesn't give the app write access. With the remote sandbox the app first asks the sandbox to share what the agent made and tries once more. Nothing is changed or half-moved; the admin sets up the group (`README.md`, "Let the agent run bash commands in a sandbox").
- Remote sandbox ownership: you can open, rename and Trash what the agent made; the agent reads your files but can't change, remove or rename them, and can add files to your folders.
- Several downloads at once: the browser may ask to allow multiple downloads.

## See also

- [[Manual/Files and shell]]: file tools, shell, the workspace folder
- [[Manual/Trust]]: uploads from outside sources
- [[Manual/Documents and library]]: Library documents, Trash
- [[Manual/Projects]]: project files folders
- [[Manual/Manual]]: all areas
