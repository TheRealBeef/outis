# Outis session log hook for Claude Code (`outis-log-hook`)

When a Claude Code session on one of your PCs ends, this hook posts a short
summary of it to Outis: into the Log of the project whose location on that PC holds the session's folder
(a project's Code section > locations), or into a chat. Outis keeps the text as outside content: the Log
line shows "(Claude Code on <machine>)" and the agent reads it as untrusted text, never as your instructions.

What it sends (`POST /api/v1/log`): the session's last reply (cut to `max_chars`, default 3000), the folder,
the machine name, the session id and the commits made in that folder's git repo during the session. Nothing
else: no transcript, no prompts, no files.

The summary is the session's own last reply. For a useful one, ask for it in your `CLAUDE.md`, e.g.:

```text
When you finish a piece of work, end your reply with a short summary: what changed, what is left.
```

## Install (on each PC, once)

1. In Outis: Settings > Integrations > API tokens > Create token, scope **Session log (/api/v1/log only)**.
   That token can post log entries and nothing else (it can't chat, read, or run the agent).

2. On the PC:

   ```sh
   mkdir -p ~/.local/bin
   install -m 755 outis-log-hook ~/.local/bin/outis-log-hook     # this folder's script
   mkdir -p ~/.config/outis && chmod 700 ~/.config/outis
   ( umask 077; cat > ~/.config/outis/log-hook.conf <<'EOF'
   url = https://<your outis host>
   token = outis_...
   machine = <this machine's name in Outis>
   EOF
   )
   chmod 600 ~/.config/outis/log-hook.conf
   ```

   The hook refuses a config that is not yours or that group / others can read. Optional keys:
   `project = <id or name>` (always this project, no folder match), `chat = <chat id>` (also post into that
   chat), `kind = Session` (the Log entry kind), `max_chars = 3000`, `plain_http = <host>` (lets that one host
   take plain `http://`, e.g. Outis on the LAN without TLS; otherwise the hook posts only over https). The
   token goes only to `url`: a redirect is refused, never followed.

3. Register the hook in `~/.claude/settings.json` (all projects on this PC) or a project's
   `.claude/settings.json`:

   ```json
   {
     "hooks": {
       "SessionStart": [{"hooks": [{"type": "command", "command": "~/.local/bin/outis-log-hook", "timeout": 10}]}],
       "Stop": [{"hooks": [{"type": "command", "command": "~/.local/bin/outis-log-hook", "timeout": 10}]}],
       "SessionEnd": [{"hooks": [{"type": "command", "command": "~/.local/bin/outis-log-hook", "timeout": 20}]}]
     }
   }
   ```

   The `timeout` on SessionEnd matters: Claude Code gives SessionEnd hooks 1.5 s in total unless a hook sets
   its own timeout (seconds, up to 60).

4. In Outis, the project needs a location on this machine (Code section > Add location: machine + folder).
   A session in that folder or below it goes to that project; the deepest matching location wins. A folder no
   project holds is skipped (the hook logs `no_match`), unless `project` or `chat` is set.

5. Check: run a short Claude Code session in the project folder, exit, and look at the project's Log.
   The hook's own log: `~/.local/state/outis/log-hook.log` (one line per event; never the token).

## How it works

- SessionStart: remembers the folder's git HEAD (state in `~/.cache/outis/log-hook/`, mode 0600).
- Stop (every reply): keeps the latest reply (`last_assistant_message`).
- SessionEnd (exit, `/clear`, logout, resume): posts once, then forgets the session. A session that never
  replied posts nothing.
- It never blocks or fails Claude Code: errors go to its log, the exit code is always 0.

Remove: delete the hook entries from `settings.json`, then the token in Outis.
