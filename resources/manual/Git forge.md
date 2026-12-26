---
area: forge
title: Git forge
summary: "Agent git with your Forgejo (clone, pull, push projects; token, commit identity, ssh remotes) and Outis' own source (clone at the running commit, investigate, push fixes)."
---
# Git forge

Agent git with your Forgejo (clone, pull, push projects; token, commit identity, ssh remotes) and Outis' own source (clone at the running commit, investigate, push fixes).

## What it is

- The agent's sandbox shell talks to one Forgejo (or Gitea-compatible) forge: your projects live there as well as in the workspace.
- One repository on it can be Outis' own source: the agent reads it to explain Outis problems and, with Write access, pushes fixes.
- Admin only; the agent cannot change the forge settings.

## Where in the UI

- Settings > Integrations > Git forge card: Forge URL, Keys entry, Commit identity, Co-authored-by trailer, Outis agent name / email, Outis source repository; status lines (proxy, stack match, Keys entry, identity).
- Keys window: the token entry ([[Manual/Keys]]).
- Chat: git commands show as `bash` tool rows; held ones as approval cards ([[Manual/Safety and approvals]]).

## What you can do

### Git with Forgejo

- Agent clones / pulls / pushes projects between `/workspace/Projects/<id>` and your Forgejo. Sandbox only, via the egress proxy; no other LAN / tailnet access.
- Where: stack env `FORGEJO_URL` (the egress proxy allows exactly that host:port, the sandbox gets `OUTIS_FORGE_URL`, the app the default Forge URL; unset = no agent git). Then `update.sh`, Update the stack.
  - Forgejo on this host behind tailscale serve (serve doesn't answer containers): Forgejo stack publishes `<docker0-gateway-ip>:<port>:3000`; outis stack `FORGEJO_URL=http://<name>:<port>`, `FORGEJO_HOST=<name>`, `FORGEJO_HOST_IP=<docker0-gateway-ip>`; Keys hosts `<name>:<port>`. Plain HTTP stays on the host; never `http://` over the network.
  - Elsewhere: `https://<forgejo-host>[:<port>]`; unresolvable in containers: + `FORGEJO_HOST`, `FORGEJO_HOST_IP`.
- Check: Git forge card (Settings > Integrations): proxy line (`/api/healthz` the sandbox's way; "refused by proxy" = `FORGEJO_URL`, "timeout" = `FORGEJO_HOST_IP` / publish), stack match (Settings never open the proxy), Keys entry and hosts. `sandbox-admin.sh status`: `forgejo via proxy (<url>): 200`.
- Account: yours (every repo you can reach) or a bot limited to chosen repos / orgs.
- Token: Forgejo user settings, Applications, Generate token: `repository` Read and write, `user` Read and write (create repos), `organization` Read (repos in your orgs); nothing else.
- Keys ([[Manual/Keys#Add and rotate]]): entry `forgejo_token` (or the card's Keys entry), value = token, scope `shell`, hosts = the forge's `host:port`. "Use without asking" off: reviewer per git call (Manual: card).
- Agent setup (once, no secret): `outis-forgejo-setup [url] [bot user]` (default `$OUTIS_FORGE_URL`) writes a URL-scoped credential helper to `~/.gitconfig`. Remote git calls pass `secrets={"FORGEJO_TOKEN": "<entry>"}`: that command only, never in `.git/config` or history; output masked.
- Commit identity (card > Commit identity): author / committer in your repos (empty = the token account, `/api/v1/user`). Co-authored-by Outis agent trailer: off by default. Applied to `bash` calls with the forge token: gitconfig includes matched by remote URL in `~/.config/outis/git/` (fresh clones too; other repos keep the sandbox identity). Matched: the forge's https address and ssh remotes on its host, any user / port (`ssh://git@<host>:<port>/<owner>/<repo>.git`, `git@<host>:<owner>/<repo>.git`). ssh: identity only, no credentials (the token helper is https only; bring your own key). Trailer on: forge repos' `core.hooksPath` points there (`pre-commit install` refuses; `.git/hooks` still run).
- Chat test: `outis-forgejo-setup`, `git ls-remote "$OUTIS_FORGE_URL/<owner>/<repo>.git"` with secrets FORGEJO_TOKEN=<entry>: branches = done, 401 = token.
- Agent's rules (skill `forgejo-projects`): private repo for a new project, `git status` before cleanup, `pull --rebase`, never force-push `main`, push before archiving.

### Issues and project tasks

- A project with a linked repository (project Code section) can sync its issues with one task list: Issue sync on makes the list (named after the project) and the first sync fills it.
- Open issue -> task (title, body summary with the issue link, labels as tags, due date or the milestone's); a closed issue closes its task. Close, reopen or retitle on either side and the other follows; both sides changed since the last sync: the newer edit wins and Activity shows a "Changed on both sides" row.
- A new task in that list opens an issue. Deleting a task only unlinks it: the issue stays, and neither side is made again.
- When: every 10 minutes, about 20 seconds after a task edit in the list, and on Sync now (project Code section). Status line: last sync, linked count, last error.
- The tasks are ordinary tasks (reminders, TickTick when that list syncs there too); both syncs keep their own last-synced values, so neither echoes the other.
- Forge not reachable or a refused token: a Skipped / Failed row in Activity; 3 failed syncs in a row: one failure notice (Needs you), cleared by the next good sync.
- Token: the Keys entry above; it is sent only when its hosts include the forge.

### CI, milestones and dependencies

- Watched repos: every project's linked repo plus the ones listed in Settings > Integrations > Git forge > More repos (one `owner/name` per line). Switches there: CI and milestones; Dependency watch.
- CI: Forgejo Actions runs on the default branch, every 5 minutes (forges without the Actions task list: the branch head's commit status). Project cards and the Code section show passing / failing / running. 2 failed runs in a row: one Needs-you notice (notification "Git forge"); green again settles it. The first failure and the recovery go to the project Log.
- Milestones: open forge milestones as `v1.2: 5/8` (closed / all issues), due first; a project without one shows its Place and time target date.
- Dependencies (weekly, or Check dependencies in the Code section): pinned packages (`==`) in `requirements*.txt` and `pyproject.toml` on the default branch, checked against PyPI: newer releases and known security findings of the pinned release (the data pip-audit reads). A changed result goes to the project Log; new findings to Needs you. Unpinned packages are counted only. Python only.
- New project from a repo: New project > Start from > Forgejo repo (also a workspace folder, an email or a research run). The repo is linked, Code switched on, issue sync on when ticked.

### Outis' own source

- For an Outis problem (error, System Review finding, log line) the agent clones Outis' own repository from your Forgejo at the running build's commit (`update.sh` bakes it in; `/api/version` `source_commit`) into `/workspace/Shared/outis-src`, reads it with `rg` / `sed`, and reports the cause with `path:line` references. Skill `outis-source`.
- Git forge card > Outis source repository: `owner/repo` on the forge or a full `https://` address; empty = no clone. The agent sees repo and commit in its prompt (admin chats).
- Access: Read to investigate; with Write it commits fixes as the Outis agent (card > Outis agent name / email) and pushes them fast-forward to the deployed branch (never force), live after your next update. Without Write: a patch in `/workspace/Shared/outis-src-patches/`.

## Agent tools

- `bash` (sandbox) with `secrets={"FORGEJO_TOKEN": "<entry>"}` for remote git calls: [[Manual/Files and shell#Run commands through the agent]].
- `find_issues` (read): open issues of the chat's project repo (or `repo`), filtered by state, labels, query; one issue with its comments by `number`; `action: ci` the default branch's CI and recent runs (`run`: that run's failed job log tail); `action: milestones`. Issue text and logs are outside content.
- `change_issue` (write, approvals as usual): create, comment, close, reopen, label (existing repo labels). A synced project's task follows at once.
- Skills `forgejo-projects` (projects on the forge) and `outis-source` (Outis' own source).

## Settings

- `forge_url` ("" = stack env `FORGEJO_URL`), `forge_vault_entry` (`forgejo_token`), `forge_commit_name` / `forge_commit_email` (empty = token account), `forge_coauthor` (off), `forge_agent_name` / `forge_agent_email`, `outis_source_repo` (""): Settings > Integrations > Git forge, admin only; the agent cannot change them.
- Settings never open the egress proxy: the reachable forge is the stack's `FORGEJO_URL` only.

## Automations

- No built-ins. Automations with the Shell (sandbox) family can run git like a chat: [[Manual/Automations and wizards]].

## Tips & limits

- 401 on `git ls-remote`: token or Keys hosts wrong; "refused by proxy": `FORGEJO_URL` differs from the forge address.
- ssh remotes: Outis gives no ssh key or known_hosts; use https remotes for pushes the token covers.
- `git config user.name` / `--author` in a forge repo override the identity: the agent doesn't set them.

## See also

- [[Manual/Files and shell]]: sandbox shell, workspace
- [[Manual/Projects]]: project folders
- [[Manual/Keys]]: the token entry
- [[Manual/System review]]: findings the agent investigates in Outis' own source
- [[Manual/Manual]]: all areas
