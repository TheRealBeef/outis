# Outis Claude Code guard (`outis-cc-guard`)

Lets Outis' Start / Stop / Push buttons manage Claude Code
sessions in tmux on one of your PCs, show the git state of folders you list (only if you allow it) and run
actions you stored there, and nothing else. Only you press those buttons; no agent tool can.

How it is locked down:

- Outis' SSH key for this PC sits in `authorized_keys` with `command="…/outis-cc-guard",restrict`: sshd runs
  the guard whatever the client asks, with no shell, pty, agent or port forwarding.
- The guard accepts exactly `list`, `status <session>`, `start <session>`, `stop <session>`, `put <session>`,
  `git-state [<name>]`, `run <action>`, `stop-run <action>` or `put-action <action>` (names =
  `[A-Za-z0-9_][A-Za-z0-9_-]{0,63}`, actions at most 48), and refuses anything else.
- `start` runs only the commands **you** stored for that session in `~/.config/outis/cc-sessions.json`,
  inside `tmux new-session -d -s <session> -c <cwd>`. Nothing the client sends is ever run by a shell.
- `list`, `status`, `start` and `stop` see only sessions named in that file: other tmux sessions on the PC
  are neither reported nor stopped.
- `put` (the Push commands button) may replace one session's folder and commands, but only while that
  file says `"allow_push": true`. The JSON is checked, then written atomically with mode 0600. `put-action`
  (Save an action) does the same for one action, but only while the file says `"allow_action_push": true`
  (off by default): an action is run and its output read back, so it is a way to run any command and read
  the result, which `allow_push` alone never opens.
- `git-state` works only while the file says `"allow_git_state": true` (off by default). It reads the folders
  the file names (each session's `cwd` and the `"repos"` entries), never a folder Outis names, with fixed
  read-only commands (`git status --porcelain=v2 --branch`, `git log -1`) and with fsmonitor, hooks, pager,
  signature checks and every configured filter driver switched off, so a repo's own config can't make the
  read run a program. Ahead / behind compare with the remote-tracking branch as of your last fetch.
- `run <action>` runs only the commands **you** stored for that action, in its folder: `"mode": "capture"`
  runs them with `sh` and returns the exit code and the last 16 KiB of output (killed after its `timeout`,
  1-120 s, default 60); `"mode": "tmux"` starts them in tmux session `outis-run-<action>` (attach with
  `tmux attach -t outis-run-<action>`; `stop-run` ends it).
- The file must be yours and not writable by group / others, or the guard refuses it.
- Each call adds one line to `~/.local/state/outis/cc-guard.log`.

## Install (on each PC, once)

1. Make a key pair just for this (on any machine; don't reuse another key):

   ```sh
   ssh-keygen -t ed25519 -N '' -C outis-cc -f ./outis_cc
   ```

   In Outis: Keys > Add, kind **SSH key**, name e.g. `desktop_cc`, value = the contents of `outis_cc`
   (the private key). Then delete `./outis_cc` from disk. Keep `outis_cc.pub` for step 4.

2. On the PC, install tmux and the guard:

   ```sh
   sudo apt install tmux python3          # or your distro's equivalent
   mkdir -p ~/.local/bin
   install -m 755 outis-cc-guard ~/.local/bin/outis-cc-guard
   ```

   (`outis-cc-guard` is this folder's script; copy it from the Outis repo.)

3. Create the sessions file:

   ```sh
   mkdir -p ~/.config/outis && chmod 700 ~/.config/outis
   printf '%s\n' '{"allow_push": false, "sessions": {}}' > ~/.config/outis/cc-sessions.json
   chmod 600 ~/.config/outis/cc-sessions.json
   ```

   A full file, written by hand (every key but `sessions` is optional):

   ```json
   {"allow_push": false,
    "allow_action_push": false,
    "allow_git_state": true,
    "sessions": {"myproj": {"cwd": "/home/you/src/myproj",
                            "commands": ["/home/you/.local/bin/claude --continue"]}},
    "repos": {"dotfiles": "/home/you/dotfiles"},
    "actions": {"flash": {"cwd": "/home/you/src/fw", "commands": ["make flash"], "mode": "capture", "timeout": 90},
                "serve": {"cwd": "/home/you/src/site", "commands": ["npm run dev"], "mode": "tmux"}}}
   ```

   Commands are joined with ` && ` and run by tmux's shell in `cwd`. Use full paths when a program is
   not on the default PATH (a tmux server started by the guard gets sshd's short PATH; one you already
   have running keeps your desktop's). The session ends when the last command exits; add `exec bash` as
   the last command to keep a shell open. Set `"allow_push": true` to let Outis' Push commands button
   write sessions from a project's Code section instead, and `"allow_action_push": true` to let Save an action
   write actions (run-and-read: only on a PC where you accept Outis running any command). Set
   `"allow_git_state": true` to let Outis show branch / ahead / behind / uncommitted for those folders.
   Actions show on the machine's card and on every project with a location on this PC whose folder holds the
   action's `cwd`.

4. Authorise Outis' key, forced to the guard. Add one line to `~/.ssh/authorized_keys` (`<you>` = your
   user; the optional `from=` limits it to the Outis host's address):

   ```text
   command="/home/<you>/.local/bin/outis-cc-guard",restrict,from="<outis host ip>" ssh-ed25519 AAAA... outis-cc
   ```

5. Check on the PC:

   ```sh
   SSH_ORIGINAL_COMMAND=list ~/.local/bin/outis-cc-guard
   # {"ok": true, "verb": "list", "sessions": [...], "allow_push": false}
   SSH_ORIGINAL_COMMAND='rm -rf /' ~/.local/bin/outis-cc-guard
   # {"ok": false, "error": "refused: only list, status, start, stop, put <session>, ..."}  (exit 2)
   SSH_ORIGINAL_COMMAND=git-state ~/.local/bin/outis-cc-guard
   # with allow_git_state true: {"ok": true, "verb": "git-state", "repos": [...]}; else refused (exit 2)
   ```

6. In Outis: Settings > Integrations > Machines > Add machine: name, kind, SSH target `<you>@<pc host>`,
   Keys entry from step 1. Press **Host key**, compare the fingerprint with
   `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` run on the PC, and press **Trust this host key** only
   when they match. Then **Check guard**: it lists the sessions from step 3.

## The Run on host machine (no guard)

The machine Outis' "Run on host" SSH reaches (stack env `OUTIS_HOST_SHELL_SSH_TARGET`, usually the server Outis
runs on) needs no guard: tick **Run on host** on its row (one machine at most). Its git state comes from the
project locations on it, read by the app over that SSH with the same fixed read-only git commands (paths quoted,
programs from repo config switched off). It needs `git` (and `bash`) there; nothing else is installed. The agent's
own Run on host calls are unchanged: they still need your approval card (git is not on the read-only list,
because repo config can run programs).

## Wake-on-LAN

Settings > Integrations > Machines > Edit: MAC address (the PC's wired card), optional broadcast (your LAN's,
e.g. `192.168.1.255`; default `255.255.255.255`) and where the packet is sent from:

- **Outis container**: works only when the Outis container is on host networking (`docker/host-network.yml`);
  on a Docker bridge the broadcast never leaves the bridge.
- **Run on host machine**: Outis asks the Run on host machine (stack env `OUTIS_HOST_SHELL_SSH_TARGET`) to send
  it, over that SSH, with a fixed `python3` one-liner (MAC and broadcast checked, then quoted). That machine
  needs `python3` and must be on the PC's LAN.
- **Automatic** (default): Outis container on host networking, else the Run on host machine, else the container.

Turn Wake-on-LAN on in the PC's firmware and for its network card (`sudo ethtool -s <nic> wol g`, made
permanent with your distro's tool, e.g. NetworkManager `802-3-ethernet.wake-on-lan magic`). The agent
sandbox's network is never changed for this.

The online dot is a TCP connect to the SSH port (once a minute at most, whoever looks); it never wakes the PC.

## Use

- A project's Code section: a location on this machine with Claude Code commands shows a status dot and
  Start / Stop (and Push commands). Attach on the PC with `tmux attach -t <session>`.
- Settings > Integrations > Machines: online dot + Wake per machine; Details = git state of the listed folders
  (Read git state again) and the actions (Run / Stop; Save an action while `allow_action_push` is on).
- A project's Code section: each location shows its machine's online dot, the folder's git state, Wake when
  the machine is offline, and the actions that live in that folder.
- Remove access: delete the `authorized_keys` line (and the Keys entry in Outis).

## Session log hook

`claude-code-log-hook/` holds `outis-log-hook`: a Claude Code hook that posts each session's summary to the project Log (its own README; token permission Session log, `log:write`). It needs no SSH access.
