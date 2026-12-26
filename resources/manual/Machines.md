---
area: machines
title: Machines
summary: "Your PCs and servers: Claude Code, Wake, git state, actions."
---
# Machines

Your PCs and servers: Claude Code, Wake, git state, actions.

## What it is

- A list of your machines (a home server, a desktop, a laptop...): name, kind, optional SSH target and Keys entry, notes. Project Code sections name them for where a project lives ([[Manual/Projects]]).
- A machine with an SSH target and a Keys entry (kind SSH key) can run Claude Code sessions in tmux, started by your button press in Outis. The key may only run the Outis guard on that machine: start, stop, report and (if the machine allows it) save sessions, read git state of listed folders, run your stored actions, nothing else.
- Every machine shows whether it is online (a TCP check of its SSH port, at most once a minute) and, with a MAC address, a Wake button (Wake-on-LAN).
- Git state (branch, ahead / behind its upstream as of the last fetch, uncommitted, last commit) for the folders a PC's guard file lists (when it allows it) and for project locations on the Run on host machine.
- Admin only. The agent cannot change machines, trust host keys or start sessions; no agent tool reaches them.

## Where in the UI

- Settings > Integrations > Machines: the table (name, kind, SSH, host key), Add machine, and per row Edit, Host key, Check guard, Remove. The Keys entry is picked from your Keys entries of kind SSH key; **Set-up steps: Manual > Machines** opens this page.
- Settings > Integrations > Machines, each row: online dot, Wake (with a MAC address), Details (the machine card: git state of its repos, Read git state again, its actions with Run / Stop, Push an action).
- Project Code section, each location: its machine's online dot, the folder's git state, Wake while the machine is offline, the actions whose folder is inside the location.
- Project Code section, a location with Claude Code commands: status dot (running / stopped / not set up / error), Start or Stop, Push commands.

## What you can do

### Set up a machine (once per machine)

1. Make a key, on any machine: `ssh-keygen -t ed25519 -N '' -C outis-cc -f ./outis-cc-key`.
2. In Outis, Keys > Add: kind SSH key, name e.g. desktop_cc, value = the contents of the file outis-cc-key. Then delete `./outis-cc-key`; keep `outis-cc-key.pub`. (A key with a passphrase works too: Outis opens it in memory for each call.)
3. On the machine, install tmux and the guard (from an Outis checkout there):
   `sudo apt install tmux python3`
   `mkdir -p ~/.local/bin && install -m 755 <outis repo>/scripts/machines/outis-cc-guard ~/.local/bin/outis-cc-guard`
4. On the machine, create the sessions file:
   `mkdir -p ~/.config/outis && chmod 700 ~/.config/outis`
   `printf '%s\n' '{"allow_push": false, "allow_git_state": false, "sessions": {}}' > ~/.config/outis/cc-sessions.json && chmod 600 ~/.config/outis/cc-sessions.json`
   Add sessions, repos and actions there by hand (format below), or set `"allow_push": true` to let Push commands save sessions and `"allow_action_push": true` to let Outis save run actions (Details > Save an action). Set `"allow_git_state": true` for git state.
5. On the machine, add one line to `~/.ssh/authorized_keys` (the contents of `outis-cc-key.pub` after the options; `from=` optional, the Outis host's address):
   `command="/home/<you>/.local/bin/outis-cc-guard",restrict,from="<outis host ip>" ssh-ed25519 AAAA... outis-cc`
6. Check the guard on the machine:
   `SSH_ORIGINAL_COMMAND=list ~/.local/bin/outis-cc-guard` answers `{"ok": true, ...}`;
   `SSH_ORIGINAL_COMMAND='rm -rf /' ~/.local/bin/outis-cc-guard` is refused (exit 2);
   `SSH_ORIGINAL_COMMAND=git-state ~/.local/bin/outis-cc-guard` lists your folders' state (only with `allow_git_state`).
7. In Outis, Settings > Integrations > Machines > Add machine: name (lower-case letters, digits, `_`, `-`; not `status` or `projects`), kind (server, desktop, laptop, other), SSH target `user@host` (tailnet name or LAN address; empty = listed only, no SSH), port (empty = 22), the Keys entry from step 2, notes. For Wake: MAC address, broadcast (your LAN's, e.g. `<lan>.255`; empty = `255.255.255.255`), sent from (next sections).
8. Press Host key, compare the fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` on the machine, and press Trust this host key only when they match (next section).
9. Press Check guard: it lists the machine's sessions. Then add a location with Claude Code commands in a project's Code section ([[Manual/Projects]]).
10. Press Details: git state of the listed folders (or "git state is off") and the actions.

### The Run on host machine (once)

- Edit the machine the "Run on host" SSH reaches (usually the server Outis runs on) and tick Run on host (one machine at most). No guard there: its project locations' git state is read by the app over that SSH with fixed read-only git commands. It needs `git` and `bash`.

### Wake-on-LAN (once per machine)

1. Turn Wake-on-LAN on in the machine's firmware and network card (`sudo ethtool -s <nic> wol g`, made permanent with your distro's tool).
2. Edit the machine: MAC address of that card, the LAN broadcast if `255.255.255.255` doesn't reach it.
3. Sent from: Outis container works only when Outis runs on host networking (`docker/host-network.yml`); on a Docker bridge pick Run on host machine (needs `python3` there, on the same LAN). Automatic picks for you.
4. Press Wake on the row; the dot turns green once its SSH port answers.

More detail: `scripts/machines/README.md` in the Outis repository.

### How the guard works

- The guard accepts exactly `list`, `status`, `start`, `stop`, `put` + a session name, `git-state` (+ optional name), `run`, `stop-run`, `put-action` + an action name (letters, digits, `_`, `-`; no dots). Anything else is refused; nothing Outis sends is run by a shell.
- File: `{"allow_push": false, "allow_action_push": false, "allow_git_state": false, "sessions": {"<session>": {"cwd": "/abs/folder", "commands": ["claude --continue"]}}, "repos": {"<name>": "/abs/folder"}, "actions": {"<action>": {"cwd": "/abs/folder", "commands": ["make"], "mode": "capture", "timeout": 60}}}`. Start runs a session's commands (joined with `&&`) in `tmux new-session -d -s <session> -c <cwd>`.
- Git state reads only the sessions' folders and `repos`, never a folder Outis names; repo config can't make it run a program (fsmonitor, hooks, filters off).
- Run: `capture` runs the action's commands with `sh` in its folder and shows the exit code and last 16 KiB of output (stopped after `timeout`, at most 120 s); `tmux` starts them in session `outis-run-<action>` (Stop ends it).

### Trust the host key

- Host key asks the machine for its keys and shows each fingerprint. On the machine run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` and press Trust this host key only when they match.
- Nothing is accepted on first contact: until you trust a key, every call stops with "Trust the host key first". A changed key stops calls too ("host key is not trusted or has changed"): check why, then trust the new one (it replaces the old) or Forget trusted key.
- Check guard: one `list` call; shows the sessions the machine knows and whether pushes are allowed.

### Start and stop Claude Code

- Start: the guard starts the stored session; attach on the machine with `tmux attach -t <session>`. Starting a running session does nothing.
- Stop asks first, then ends the tmux session (unsaved work in it is lost).
- Push commands: saves the location's folder and commands as that session on the machine (asks first, shows exactly what will run). Works only when the machine's file says `"allow_push": true`; with it off, edit the file on the machine instead.
- The status of every button on a page comes from one `list` call per machine, re-read every 15 s at most.

### Online, git state and actions

- Online dot: green = the SSH port answers, hollow = offline, grey = nothing to check (no SSH target). Checked at most once a minute.
- Git state is re-read when older than 5 minutes and the machine is online (an offline machine keeps its last state); Read git state again forces it. Ahead / behind use the last fetch: Outis never fetches.
- Run asks first and shows exactly which action on which machine. Actions show on the machine card and on projects with a location holding the action's folder.

## Agent tools

- None. Machines, host keys, sessions, Wake, git state and actions are for you only; the agent sees where a project lives in its project context but cannot start, wake or run anything.

## Settings

- `machines`: the list above (with MAC, broadcast, wake sender, Run on host), Settings > Integrations > Machines; admin only, agent-protected. Trusted host keys are kept in the app's data folder (`machines/known_hosts`), written only by Trust this host key.
- On each PC, in its own file: `allow_push` (Push commands), `allow_action_push` (Save an action: an action is run and its output read back, so only where you accept Outis running any command), `allow_git_state` (git state); all off by default.
- The single Run on host target (stack env `OUTIS_HOST_SHELL_SSH_TARGET`) stays separate: [[Manual/Files and shell]].

## Automations

- None: sessions, wakes and actions start only from your button press.

## Tips & limits

- "refused Outis' key": the public key is not in `authorized_keys`, or not for that user.
- "ran the verb as a shell command": the `authorized_keys` line lacks `command="…outis-cc-guard"`. Fix it before anything else: without it that key is a full login.
- "Cannot reach": the Outis container must reach the machine's SSH port (tailnet name or LAN address).
- `claude` not found in the session: a tmux server started by the guard has sshd's short PATH; use full paths in the commands.
- The guard logs every call to `~/.local/state/outis/cc-guard.log` on the machine.
- Wake sent but the machine stays offline: Wake-on-LAN is off on it, the broadcast is wrong, or the packet left from a Docker bridge (pick Run on host machine).
- "repo config has a filter git can't switch off": a filter name with `=` in it; git state skips that repo.

## See also

- [[Manual/Projects]]: project Code section (where a project lives)
- [[Manual/Keys]]: SSH key entries
- [[Manual/Git forge]]: repositories and issues
