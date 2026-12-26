---
area: vault
title: Keys
summary: "Stored logins, API keys and SSH keys the agent uses by name, never by value; each use is approved by you or, toward the entry's own hosts, the auto-reviewer."
---
# Keys

Stored logins, API keys and SSH keys the agent uses by name, never by value; each use is approved by you or, toward the entry's own hosts, the auto-reviewer.

## What it is

- Your own store of values (API tokens, passwords, SSH private keys). Per user; nobody else sees your entries.
- Encrypted on disk with its own key (separate from the app key). The agent's sandbox cannot read the store.
- Each entry has a kind: **Login** (username + password, optional sign-in URL whose host becomes the allowed host), **Key / token** (one value), **SSH key** (private key, optional passphrase). Entries made before kinds existed are Key / token. Plus name, description (Notes for a login), tool scope (`shell`, `ssh`, `http`, `mcp`), allowed hosts, two switches, created / rotated / last used.
  - Use without asking: off by default. On: a use runs without a card, also after content from an untrusted source was read; named hosts outside the entry's list are still refused. Hosts the command reaches without naming them are not checked.
  - Agent may read: off by default. On: `manage_vault` `show` sends the value to the model (and so to its provider) and it stays in that chat's tool output and history; the agent can repeat it (after outside content it asks first).
- The agent sees names, kinds, usernames, descriptions, scopes and hosts only (a username is not treated as secret). Unless Agent may read is on and the agent used `show`, a value never goes into the chat, the approval card, the audit log or the server log: tool output that contains it (also base64, hex, reversed, cut, ...) shows `[secret NAME hidden]`.

## Where in the UI

- Settings > Security > Keys > **Open Keys**, or `/open vault` (shortcut `open_vault`, unbound; once open, Ctrl+K "Open windows" lists it). Phones: the entry opens as a sheet.
- Views: **Entries** (kind icon, name, user / host, last used; search, + to add; click one for its detail; a login row has Copy username), **Proposed** (entries waiting for you, and **Find passwords in the wiki and memory**), **Trash**, **Audit log**.
- Entry detail: username (Copy) and sign-in URL for a login, Reveal (shown 30 s, Copy, Hide) and Copy (without showing), Passphrase for an SSH key, description, hosts, tools, the two switches (each with what it does), Rotate (and Set passphrase), recent activity, Delete (Undo on the toast; Trash keeps it 30 days, Restore or Delete for good).
- Reveal and Copy ask for your account password once, then work for 5 minutes in that browser (the phone app asks for its screen lock and then your account password, 5 minutes per phone). Five wrong passwords lock unlocking for 15 minutes. At most 10 values per 10 minutes. Each reveal, a wrong password and a lock send a notification (Settings > Notifications, "Vault") and are in the audit log.
- Value fields are masked, take several lines (an SSH key keeps its line breaks; Enter is a new line, Ctrl+Enter adds or rotates), are empty after each save and not offered to the browser's password manager; a value is shown only after Reveal, in that window, until Hide or 30 s. Copy empties the clipboard again after 30 s (best effort; clipboard history apps may keep it).
- Chat: approval card for each use (sandbox shell under Auto-review: the tool row's review note names the entry instead); a card only you see when the agent shows you an entry (`show`, any kind: username with Copy, then Reveal for the password / key / passphrase after your account password inline; works once within 2 minutes; Copy, Hide, then gone). The value is fetched by your browser only: not in the chat, its history or the model. After a reload the card says Shown or Expired (web and Android); Open Keys for the value then.

## What you can do

### Add and rotate

- Add: pick the kind, then name (letters, digits, `.`, `_`, `-`), username / password (login), value (key), private key and passphrase (SSH key), description, hosts, scope. Rotate replaces the value only (an SSH key: Set passphrase, blank removes it).
- Scope `shell`: bash / python get the value as an environment variable. Scope `ssh` (or a value over several lines): a private 0600 key file, the variable holds its path; removed after the call.
- Scope `http`: web_fetch / api_call send the value as a request header (`Authorization: Bearer ...` or a header you name). The entry needs hosts; the request must go to one of them, and a redirect to another host is refused without sending it. Plain `http://` only to localhost or a host listed with its exact port (`server:8080`). api_call refuses when the integration's own key already sets that header.
- Scope `mcp`: not supported yet (no MCP tool takes entries).

### Approve a use

- Card names entry, variable (or header), tool, allowed hosts, the hosts the command names (or the request host), and the command without the entries line. Buttons: Allow this time, Deny. No "Allow for this chat": every use asks on its own.
- Auto-review (Tool approvals = Auto-review): the auto-reviewer decides the use instead of the card when every entry named has hosts and the use goes only to them: a `web_fetch` / `api_call` request to a listed host, a bash / python command (entries scoped `shell` or `ssh`) naming listed hosts, or in the sandbox shell a forge call (`git clone / fetch / pull / push / ls-remote`, `curl "$OUTIS_FORGE_URL/..."`). Also with Use without asking off, and after outside content while Settings > Security > Keys "Keys secrets after outside content" is Auto-review decides (default; Ask me each use: the card after outside content). Allowed: runs; refused: the agent gets the reason (it may ask you); unsure outside the sandbox shell: the card. No usable answer after one retry: the card. The audit says "reviewer". [[Manual/Safety and approvals#Sandbox shell]]
- Any other use (no hosts, no named host or forge call in the command, Manual mode): the card. Remembered rules never approve a use; Agent may read `show` keeps its own rule.
- Use without asking holds after outside content too; Agent may read `show` still asks after outside content.
- Hosts: a command that names a host (URL, `user@host:`, the target of `ssh` / `scp` / `sftp` / `rsync`, `-J` jump hosts) outside the entry's hosts is refused. Hosts it reaches without naming them are not checked (no network filter per entry). Read the command.
- Later calls in the same chat mask the value too (also one shown to the agent with Agent may read, an old value after a rotate, and background `#!bg` job output), so a value a command wrote to a file and read back shows `[secret NAME hidden]`. File and shell reads in other chats mask your entries of 8+ characters too.
- Changed the entry after the card (scope, deleted): the call is refused at run time.

### Proposed entries

- The agent can propose an entry (`manage_vault` `propose`, e.g. a password you gave it in chat). By default it is stored at once (next bullet); with that switch off it is a card in the chat (Approve, Edit, Deny) and a row in Proposed; Needs you lists it too. The value never reaches the tool events or the approval: the app takes it out of the call when it arrives and holds it until you decide; when the model wrote the call as text in its answer, the text you see is replaced by the masked version at once. The chat itself keeps what was written (your message, the model's own call) so the model can check it; it does not leave the chat (memories, entities, filed wiki pages and logs are checked for secrets) and deleting the chat removes it.
- Store without asking (Settings > Security > Keys, "Store proposed Keys entries without asking", on by default): an entry the agent proposes, or a password the check keeps out of your notes, is stored at once as a new entry, never over an existing one (`npm` exists: `npm-2`), with Use without asking and Agent may read off and the proposed hosts (none: every use asks you). The chat shows "Stored in Keys: name" with Undo (to the Keys Trash) and Edit; one notification per burst ("Vault: stored 7 entries"). Finds in pages and memories still wait in Proposed; **Move all** stores everything waiting in one go.
- Edit opens the proposal in Keys: kind, name, username, hosts, description, Show the proposed value, or type a replacement.
- Keeping passwords out of memory and the wiki (Settings > Security > Keys, "Keep passwords out of memory and the wiki", on by default): before a new memory, a memory fold onto a page, a project recap or a harvest is saved, the Utility model checks the text. A password or key it finds is cut out (`[secret withheld: see Vault proposals]`) and waits in Proposed. When the model cannot be reached the text is saved as it is and the next Find passwords reads it.
- The card (or "Stored in Keys" line) stays in the chat history: after a reload it shows Approve / Edit / Deny while the proposal waits, or what happened to it (web and Android).
- **Find passwords in the wiki and memory** (Proposed view, web and phone): reads every page and memory not checked before (memory pages and entity mirrors come from their memories). Each find: **Move to Keys** stores it and replaces the value in the page or memory with `(in Keys: name)` as a normal saved change; the page's earlier versions drop the lines that held it. **Ignore** leaves the text, and later passes skip it while it stays unchanged.

### Audit

- Every use (tool, hosts, command, who approved: you, reviewer, use without asking; written once the call ran, "use refused, not run" when it was refused or you denied it), reveal, reveal card, change, delete, restore, a move to a renamed user, values restored from a backup. Last 500 lines per user.

## Agent tools

- `manage_vault`: `list` (names, kinds, usernames, descriptions, scopes, hosts, switches), `show` (ask "what is my router password": a card for you with the username and Reveal for the password / key / passphrase, Copy for each; your account password inline when needed; the agent never gets the value unless Agent may read; after a reload the card says Shown or Expired), `propose` (a new entry: stored at once, or a card with auto-store off). [[Manual/Reference/Tools#manage_vault]]
- bash / python `secrets` argument: `secrets={GH_TOKEN: github}` makes `$GH_TOKEN` the entry's value for that call only. A login: `secrets={USER: router.username, PASS: router.password}`; an SSH key's passphrase: `deploy.passphrase`. Unknown entry or wrong scope: refused. With `secrets`, `curl` / `wget` (and python HTTP) to the entry's hosts run; without, they are refused for web_fetch.
- web_fetch / api_call `secrets` argument: `secrets={Authorization: "Bearer github"}` sends the `http` entry as that header (web_fetch: one url, no digest or rendering); a login as `"Basic router"` sends username and password as Basic auth.

## Settings

- Settings > Security > Keys: "Keep passwords out of memory and the wiki" (`vault_secret_guard`, on), "Store proposed Keys entries without asking" (`vault_auto_store_proposals`, on), "Keys secrets after outside content" (Auto-review decides).
- Settings > Notifications: "Vault" (reveals, wrong passwords, locks, proposals; first under Security alerts, with a warning while it is off).

## Automations

- An automation run can use an entry set to Use without asking, and the auto-reviewer decides a use toward the entry's hosts as in chat. Others hold the run for your approval in Needs you.
- API-token callers can never use entries.

## Tips & limits

- A script that transforms a value on purpose (encrypt, split byte by byte) is not caught by masking: the approval (card or reviewer), the hosts and the scope are the limit.
- Sign-in off (or the localhost bypass): you are the single user and own Keys; with one account it is that account's Keys, so switching sign-in on or off keeps your entries. The bypass needs an account first. Changes then need the app page's own request headers, and agent shell commands naming the Keys store's address are refused; since a program can fake those headers (the agent's own python too), values are never shown or copied with sign-in off, and an entry only narrows (fewer tools or hosts, switches off; a proposal is stored as proposed). The Keys window says so; turn sign-in on to reveal or widen. Tools and API tokens (in any sign-in mode) can never change or reveal it.
- A failed Add keeps the value in its field.
- Backups carry the encrypted store, never its key. With a secrets passphrase the values go in too, so a restore on this install works even after the store's key was lost. Another install refuses the backup (not signed by it): add the entries there again.
- Deleting a user deletes their Keys; renaming moves it.

## See also

- [[Manual/Safety and approvals]]
- [[Manual/Files and shell]]
- [[Manual/Data and backups]]
- [[Manual/Integrations and skills]]
