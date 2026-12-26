#!/usr/bin/env bash
# Rebuild the Outis images from the git checkout in $OUTIS_ROOT/src (default /srv/outis/src). Deploy them by clicking
# "Update the stack" on the outis stack in Portainer afterwards.
#
#   update.sh            build origin/$OUTIS_BRANCH (default local) as outis-local:<sha>,
#                        outis-webexplorer:<sha>, outis-sandbox:<sha> and
#                        outis-egress:<sha> (all also :current)
#   update.sh <tag>      roll back: point :current at existing image tags
#
# The stack runs outis-local:current (OUTIS_COMMIT=current) and outis-webexplorer:current
# (WEBEXPLORER_TAG=current) and outis-sandbox:current (SANDBOX_TAG=current) and outis-egress:current
# (EGRESS_TAG=current), so the stack itself never needs editing for a code update.
#
# Install: sudo install -m 0755 scripts/homebox/update.sh /srv/outis/update.sh
#
# Every run also: snapshots the app database, keeps the WebExplorer firewall script in sync, sets up
# the shared workspace group (gid 1500 in /srv/outis/sandbox/workspace; warns while the sandbox's
# agent or the app container lack it), moves project files left in data/projects/<id>/files into the
# workspace's Projects/<id>, moves chat attachments into the chats' workspace folders (once, in the
# app container once it runs the new image: scripts/move_chat_uploads.py), checks the default and
# WebExplorer networks, lists what changed and whether the stack may need a hand edit, and prunes old
# image tags.
set -euo pipefail

ROOT=${OUTIS_ROOT:-/srv/outis}
BRANCH=${OUTIS_BRANCH:-local}
SRC=$ROOT/src
DATA=$ROOT/data
INSTALLED="$ROOT/update.sh"
IMAGE=outis-local
WX_IMAGE=outis-webexplorer
APP_CONTAINER=outis
WX_CONTAINER=outis-webexplorer
SB_IMAGE=outis-sandbox
SB_CONTAINER=outis-sandbox
SB_KNOWN_HOSTS=$DATA/ssh/known_hosts_sandbox
SB_KEYS=$ROOT/sandbox/sshd               # sshd host key of the sandbox (root, 700)
SB_PYENV=$ROOT/sandbox/pyenv             # package venvs, owned by pyadmin (1002)
SB_EXTRA_APT=$ROOT/sandbox/extra-apt.txt # extra apt packages for the sandbox image
EG_IMAGE=outis-egress
EG_CONTAINER=outis-egress
KEEP_IMAGES=5                    # sha tags kept per image (plus :current and the running one)
KEEP_SNAPSHOTS=5                 # pre-update database snapshots kept
SNAP_DIR="$DATA/backups/pre-update"
FW_SRC="$SRC/docker/webexplorer-firewall.sh"
FW_DST=/usr/local/sbin/webexplorer-firewall.sh
FW_PARENT=/usr/local/sbin/sandbox-firewall.sh
WX_NET=outis-webexplorer-net
WX_SUBNET=172.30.97.0/24
DEFAULT_NET=outis_default
DEFAULT_GATEWAY=172.26.0.1         # = FORWARDED_ALLOW_IPS in docker/portainer-stack.yml
MIN_FREE_GB=10

say()  { printf '%s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }

# ---- rollback -------------------------------------------------------------
if [[ $# -ge 1 ]]; then
  docker image inspect "$IMAGE:$1" >/dev/null
  docker tag "$IMAGE:$1" "$IMAGE:current"
  if docker image inspect "$WX_IMAGE:$1" >/dev/null 2>&1; then
    docker tag "$WX_IMAGE:$1" "$WX_IMAGE:current"
    say "current -> $1 (app and WebExplorer)."
  else
    say "current -> $1 (app only; no $WX_IMAGE:$1, WebExplorer stays on its current image)."
  fi
  if docker image inspect "$SB_IMAGE:$1" >/dev/null 2>&1; then
    docker tag "$SB_IMAGE:$1" "$SB_IMAGE:current"
    say "$SB_IMAGE:current -> $1 too (the hand-built image is $SB_IMAGE:1: SANDBOX_TAG=1 in Portainer)."
  fi
  if docker image inspect "$EG_IMAGE:$1" >/dev/null 2>&1; then
    docker tag "$EG_IMAGE:$1" "$EG_IMAGE:current"
    say "$EG_IMAGE:current -> $1 too (hand-built: EGRESS_TAG=1)."
  fi
  say "Now Portainer: stack outis -> Update the stack."
  exit
fi

# ---- pre-flight -----------------------------------------------------------
free_gb=$(df -BG --output=avail /var/lib/docker 2>/dev/null | tail -1 | tr -dc '0-9' || echo 0)
if [[ -n "$free_gb" && "$free_gb" -lt "$MIN_FREE_GB" ]]; then
  warn "only ${free_gb} GB free for Docker (want ${MIN_FREE_GB}+). Old tags are pruned at the end; 'docker builder prune' frees build cache."
fi

cd "$SRC"
if [[ -n "$(git status --porcelain --untracked-files=no)" || -d .git/rebase-apply ]]; then
  say "Uncommitted changes or a stuck git am in $SRC. Fix that first (git status)." >&2
  exit 1
fi

# Sha of the image the app container runs now (for the change list).
running_sha=""
if running_id=$(docker inspect -f '{{.Image}}' "$APP_CONTAINER" 2>/dev/null); then
  running_sha=$(docker image inspect -f '{{range .RepoTags}}{{println .}}{{end}}' "$running_id" 2>/dev/null \
    | sed -n "s#^$IMAGE:\([0-9a-f]\{7,\}\)\$#\1#p" | head -1 || true)
fi

git fetch -q origin
git checkout -q "$BRANCH"
git merge -q --ff-only "origin/$BRANCH"
sha=$(git rev-parse --short=8 HEAD)
git log --oneline -1

# ---- installed update.sh vs the checkout ----------------------------------
if [[ -f "$SRC/scripts/homebox/update.sh" ]] && ! cmp -s "$SRC/scripts/homebox/update.sh" "$INSTALLED"; then
  warn "$INSTALLED differs from the checkout's scripts/homebox/update.sh. Install the new one (this run used the old one):"
  say  "  sudo install -m 0755 $SRC/scripts/homebox/update.sh $INSTALLED"
fi

# ---- database snapshot (before anything changes) --------------------------
# SQLite online backup from inside the running app: consistent even while it writes.
if docker inspect -f '{{.State.Running}}' "$APP_CONTAINER" 2>/dev/null | grep -qx true; then
  stamp="$(date +%Y%m%d-%H%M)-${running_sha:-unknown}"
  if docker exec "$APP_CONTAINER" python -c "
import os, sqlite3, sys
d = '/app/data/backups/pre-update'
os.makedirs(d, exist_ok=True)
src = sqlite3.connect('/app/data/app.db')
dst = sqlite3.connect(os.path.join(d, 'app-$stamp.db'))
src.backup(dst); dst.close(); src.close()
" 2>/dev/null; then
    say "Database snapshot: $SNAP_DIR/app-$stamp.db"
    # Keep the newest few.
    { ls -1t "$SNAP_DIR"/app-*.db 2>/dev/null || true; } | tail -n +$((KEEP_SNAPSHOTS + 1)) | xargs -r rm -f --
  else
    warn "database snapshot failed (app not ready?). Continuing; take one by hand if this update is risky."
  fi
else
  say "App container not running: no database snapshot."
fi

# Run "$@" as root with sudo -n; without sudo, or when sudo refuses it, print it.
as_root() {
  if sudo -n true 2>/dev/null && sudo -n "$@" 2>/dev/null; then return 0; fi
  say "  sudo $(printf '%q ' "$@")"
  return 1
}

# ---- build ----------------------------------------------------------------  the full commit goes
# into the image (OUTIS_SOURCE_COMMIT, /api/version), so the agent clones the deployed code.
docker build --build-arg "OUTIS_SOURCE_COMMIT=$(git rev-parse HEAD)" -t "$IMAGE:$sha" -t "$IMAGE:current" "$SRC"
# Same checkout, same sha. Layer cache makes this quick when webexplorer is unchanged.
docker build -f "$SRC/docker/webexplorer.Dockerfile" -t "$WX_IMAGE:$sha" -t "$WX_IMAGE:current" "$SRC"
# Agent-shell sandbox and its egress proxy. Extra apt packages for the sandbox: words of $SB_EXTRA_APT
# (one or more per line, # comments), no repo edit needed; then update.sh (or sandbox-admin.sh build).
sb_extra=""
if [[ -f "$SB_EXTRA_APT" ]]; then
  sb_extra=$(sed 's/#.*//' "$SB_EXTRA_APT" | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//')
  [[ "$sb_extra" =~ ^[A-Za-z0-9.+:=~\ -]*$ ]] || { warn "$SB_EXTRA_APT has characters apt package names don't use; ignored."; sb_extra=""; }
fi
docker build --build-arg "EXTRA_APT=$sb_extra" -t "$SB_IMAGE:$sha" -t "$SB_IMAGE:current" "$SRC/docker/sandbox"
docker build -t "$EG_IMAGE:$sha" -t "$EG_IMAGE:current" "$SRC/docker/egress-proxy"
# Steps that need the containers of this build (sandbox host-key pin, agent
# uid/gid, workspace owners): until Update the stack the old ones run, so
# those steps wait and the end of the run says "run update.sh again".
deferred=()
sb_running_id=$(docker inspect -f '{{.Image}}' "$SB_CONTAINER" 2>/dev/null || true)
sb_built_id=$(docker image inspect -f '{{.Id}}' "$SB_IMAGE:current" 2>/dev/null || true)
sb_stale=false
[[ -n "$sb_running_id" && "$sb_running_id" != "$sb_built_id" ]] && sb_stale=true
if [[ ! -f "$ROOT/egress/allowlist" ]]; then
  as_root install -D -m 644 "$SRC/docker/egress-proxy/allowlist" "$ROOT/egress/allowlist" \
    && say "Egress: installed the default allowlist at $ROOT/egress/allowlist."
fi
# The live allowlist is the user's (never overwritten). Lines the repo default gained since it was
# installed are only named; add them with sandbox-admin.sh allowlist, or silence one for good with a
# line "# skip <that line>" in the live file.
eg_live="$ROOT/egress/allowlist"
if [[ -r "$eg_live" ]]; then
  eg_missing=$(bash "$SRC/scripts/homebox/egress-allowlist-missing.sh" "$SRC/docker/egress-proxy/allowlist" "$eg_live" || true)
  if [[ -n "$eg_missing" ]]; then
    warn "the egress allowlist ($eg_live) lacks lines the repo default has (see the comments in docker/egress-proxy/allowlist):"
    printf '%s\n' "$eg_missing" | sed 's/^/    /' >&2
    say  "  Add them: $ROOT/src/scripts/homebox/sandbox-admin.sh allowlist (restarts $EG_CONTAINER). Not wanted: add '# skip <line>' there."
  fi
fi
# The forge comes from the stack env FORGEJO_URL (the proxy adds its host and port at start). Read
# from the running proxy, never a literal here. When this host serves it (tailscale serve), the proxy
# must pin its name to this host's tailnet IP (FORGEJO_HOST / FORGEJO_HOST_IP). An http://
# FORGEJO_URL is the same-host route (Forgejo published on the docker0 gateway, pinned there with
# FORGEJO_HOST / FORGEJO_HOST_IP): no tailnet pin, but the pinned IP must be this host's own and the
# forge must answer there (plain HTTP, no TLS).
eg_env=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$EG_CONTAINER" 2>/dev/null || true)
forge_url=$(printf '%s\n' "$eg_env" | sed -n 's/^FORGEJO_URL=//p' | head -1)
if [[ -n "$forge_url" ]]; then
  forge_scheme=${forge_url%%://*}
  forge_hp=${forge_url#*://}; forge_hp=${forge_hp%%/*}
  forge_host=${forge_hp%%:*}
  forge_host=${forge_host,,}
  eg_hosts=$(docker inspect -f '{{range .HostConfig.ExtraHosts}}{{println .}}{{end}}' "$EG_CONTAINER" 2>/dev/null || true)
  if [[ "$forge_scheme" == http ]]; then
    forge_port=80
    [[ "$forge_hp" == *:* ]] && forge_port=${forge_hp#*:}
    pin_ip=$(printf '%s\n' "$eg_hosts" | grep -iE "^${forge_host//./\\.}[:=]" | head -1 | sed 's/^[^:=]*[:=]//' || true)
    if [[ -z "$pin_ip" ]]; then
      warn "FORGEJO_URL is plain http ($forge_url) but $EG_CONTAINER does not pin $forge_host: set FORGEJO_HOST=$forge_host and FORGEJO_HOST_IP=<docker0 gateway IP> in the stack."
    elif command -v ip >/dev/null 2>&1 && ! ip -o -4 addr show 2>/dev/null | grep -qF " $pin_ip/"; then
      warn "FORGEJO_URL is plain http but $forge_host is pinned to $pin_ip, not an address of this host: the token would cross the network unencrypted. Use https for a forge on another machine."
    else
      code=$(curl -s --noproxy '*' -m 5 -o /dev/null -w '%{http_code}' "http://$pin_ip:$forge_port/api/healthz" 2>/dev/null || true)
      if [[ "$code" != 200 ]]; then
        warn "Forgejo does not answer on http://$pin_ip:$forge_port/api/healthz (got ${code:-nothing}): publish it there in the Forgejo stack ('$pin_ip:$forge_port:3000'), then redeploy that stack."
      else
        say "Forge: $forge_url reaches Forgejo on $pin_ip:$forge_port (plain HTTP, same host)."
      fi
    fi
  else
    self_name=""
    if command -v tailscale >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
      self_name=$(tailscale status --json 2>/dev/null \
        | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip(".").lower())' 2>/dev/null || true)
    fi
    if [[ -n "$self_name" && "$forge_host" == "$self_name" ]]; then
      ts_ip=$(tailscale ip -4 2>/dev/null | head -1 || true)
      if [[ -n "$ts_ip" ]] && ! printf '%s\n' "$eg_hosts" | grep -qiE "^${forge_host//./\\.}[:=]$ts_ip$"; then
        warn "$EG_CONTAINER does not map $forge_host (FORGEJO_URL) to this host's tailnet IP: agent git with Forgejo fails."
        say  "  Portainer, stack outis, Environment variables: FORGEJO_HOST=$forge_host FORGEJO_HOST_IP=$ts_ip, then Update the stack."
      fi
      say "  Note: tailscale serve may not answer containers; if the Git forge card says timeout, use the same-host http route (Forgejo)."
    fi
  fi
  sb_forge=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$SB_CONTAINER" 2>/dev/null | sed -n 's/^OUTIS_FORGE_URL=//p' | head -1 || true)
  if [[ "$sb_forge" != "$forge_url" ]]; then
    warn "$SB_CONTAINER has OUTIS_FORGE_URL='${sb_forge}', the proxy FORGEJO_URL='$forge_url': paste the current docker/portainer-stack.yml, Update the stack."
  fi
  # The forge line an older default allowlist had is now generated; a copy in the
  # live file is harmless (duplicate), drop it with sandbox-admin.sh allowlist.
fi

# sshd host key: the new image keeps it in $SB_KEYS (mounted at /etc/ssh/keys).
# On the first switch copy the hand-built image's key there so the app's
# known_hosts_sandbox keeps matching; if that fails, drop the old entry (the
# app's accept-new learns the new key on the next connect).
if [[ ! -s "$SB_KEYS/ssh_host_ed25519_key" ]]; then
  as_root install -d -m 700 -o 0 -g 0 "$SB_KEYS" || true
  old_key=$(docker exec -u 0 "$SB_CONTAINER" sh -c 'f=$(sed -n "s/^HostKey[[:space:]]*//p" /etc/ssh/sshd_config | grep ed25519 | head -1); cat "${f:-/etc/ssh/ssh_host_ed25519_key}"' 2>/dev/null || true)
  if [[ "$old_key" == *"PRIVATE KEY"* ]] \
     && printf '%s\n' "$old_key" | sudo -n tee "$SB_KEYS/ssh_host_ed25519_key" >/dev/null 2>&1 \
     && as_root chmod 600 "$SB_KEYS/ssh_host_ed25519_key"; then
    say "Sandbox: kept its SSH host key ($SB_KEYS)."
  elif [[ -f "$SB_KNOWN_HOSTS" ]]; then
    ssh-keygen -R '[sandbox]:2222' -f "$SB_KNOWN_HOSTS" >/dev/null 2>&1 || true
    say "Sandbox: it makes a new SSH host key on its next start; the app relearns it (old known_hosts entry removed)."
  fi
fi
# Pin the key the running sandbox actually serves (read inside the container
# as root via docker exec, no sudo needed) into the app's known_hosts_sandbox
# every run, so a changed or copied key never leaves "Host key verification
# failed". Skipped while the old hand-built image runs (no /etc/ssh/keys).
sb_pub=$(docker exec -u 0 "$SB_CONTAINER" sh -c 'k=/etc/ssh/keys/ssh_host_ed25519_key; [ -s "$k" ] && ssh-keygen -y -f "$k"' 2>/dev/null | awk '$1=="ssh-ed25519" {print $1" "$2}' || true)
# Every step here ends in "|| warn": a failed write must not stop the run
# (set -e) before the package user, firewall and workspace steps.
if [[ -n "$sb_pub" ]]; then
  mkdir -p "$(dirname "$SB_KNOWN_HOSTS")" || warn "can't create $(dirname "$SB_KNOWN_HOSTS")."
  sb_known=$( [[ -f "$SB_KNOWN_HOSTS" ]] && ssh-keygen -F '[sandbox]:2222' -f "$SB_KNOWN_HOSTS" 2>/dev/null | awk '!/^#/ {print $2" "$3}' || true)
  if [[ "$sb_known" != "$sb_pub" ]]; then
    if [[ -f "$SB_KNOWN_HOSTS" ]]; then
      ssh-keygen -R '[sandbox]:2222' -f "$SB_KNOWN_HOSTS" >/dev/null 2>&1 \
        || warn "could not drop the old sandbox entry from $SB_KNOWN_HOSTS."
    fi
    rm -f "$SB_KNOWN_HOSTS.old" || true
    if printf '[sandbox]:2222 %s\n' "$sb_pub" >> "$SB_KNOWN_HOSTS" 2>/dev/null; then
      chmod 644 "$SB_KNOWN_HOSTS" 2>/dev/null || true
      say "Sandbox: pinned its SSH host key in $SB_KNOWN_HOSTS."
    else
      warn "could not write $SB_KNOWN_HOSTS (owner?): the sandbox SSH key is not pinned; fix its rights and run update.sh again."
    fi
  fi
  # key read from the $SB_KEYS mount: a rebuilt container serves the same one, nothing to re-pin
elif $sb_stale || [[ -z "$sb_running_id" ]]; then
  say "Sandbox: the old image runs (no /etc/ssh/keys), so its SSH key is not pinned yet."
  say "  After Update the stack, run update.sh again (pins the sandbox SSH key)."
  deferred+=("sandbox SSH key pin")
else
  warn "could not read the host key of $SB_CONTAINER (it runs this build): known_hosts left as is."
fi

# Package user (pyadmin): its key pair
# (private half for the app, public half for the sandbox) and its venv folder.
if [[ ! -s "$DATA/ssh/sandbox_pkg_ed25519" ]]; then
  ssh-keygen -q -t ed25519 -N '' -C outis-pkg -f "$DATA/ssh/sandbox_pkg_ed25519" \
    && say "Package user: made $DATA/ssh/sandbox_pkg_ed25519."
fi
if [[ -s "$DATA/ssh/sandbox_pkg_ed25519.pub" ]] \
   && ! cmp -s "$DATA/ssh/sandbox_pkg_ed25519.pub" "$ROOT/sandbox/authorized_keys/pyadmin" 2>/dev/null; then
  as_root install -m 644 "$DATA/ssh/sandbox_pkg_ed25519.pub" "$ROOT/sandbox/authorized_keys/pyadmin" \
    && say "Package user: installed its key for the sandbox's pyadmin."
fi
if [[ ! -d "$SB_PYENV" || "$(stat -c %u "$SB_PYENV" 2>/dev/null)" != 1002 ]]; then
  as_root install -d -m 755 -o 1002 -g 1002 "$SB_PYENV" && say "Package user: $SB_PYENV ready (1002, 755)." || true
fi

# ---- WebExplorer firewall script ------------------------------------------
if [[ -f "$FW_SRC" ]]; then
  if ! cmp -s "$FW_SRC" "$FW_DST" 2>/dev/null; then
    if sudo -n true 2>/dev/null; then
      sudo install -m 0755 "$FW_SRC" "$FW_DST"
      for unit in sandbox-firewall outis-firewall; do
        if systemctl cat "$unit" >/dev/null 2>&1; then sudo systemctl restart "$unit"; fi
      done
      say "Firewall: installed the new $FW_DST."
    else
      warn "the WebExplorer firewall script changed. Run (needs sudo):"
      say  "  sudo install -m 0755 $FW_SRC $FW_DST && sudo systemctl restart sandbox-firewall"
    fi
  fi
  if [[ -f "$FW_PARENT" ]] && ! grep -q "webexplorer-firewall.sh" "$FW_PARENT"; then
    warn "$FW_PARENT does not call $FW_DST yet. Add that line at its end, then: sudo systemctl restart sandbox-firewall"
  fi
fi

# The sandbox's agent keeps uid 1001 with primary group outis-ws (gid 1500); the app (uid 1000) is in
# that group through the stack's group_add. Target
# state: every workspace entry of the app or the agent has group 1500 and every folder is group rwx +
# setgid; every file is group rw. pyadmin's (1002) entries and .outis/pyenv are left alone. Only
# groups change and bits are added, never an owner or an existing right, so this is safe while the old
# containers still run; idempotent; one quick find decides whether anything needs doing. Each owner's
# entries are fixed inside its own container first (no root; the app and the agent write with umask
# 0002, so a recurring list means some writer bypasses that: the printed entries name owner and mode).
WS_DIR="$ROOT/sandbox/workspace"
SB_HOME="$ROOT/sandbox/home"
SB_CONTAINER=outis-sandbox
APP_UID=1000
AGENT_UID=1001
PKG_UID=1002
WS_GID=1500

# Moves $DATA/projects/<id>/files for every project not in the workspace yet (idempotent; prints what
# it did). The app has no fallback to the old place: Update the stack right after this run. Roll back
# to an older image: move WS/Projects/<id> back to files/ by hand.
if [[ -d "$WS_DIR" && -f "$SRC/scripts/homebox/move-project-files.sh" ]]; then
  WS_GID=$WS_GID APP_UID=$APP_UID bash "$SRC/scripts/homebox/move-project-files.sh" "$DATA" "$WS_DIR" \
    || warn "moving project files into $WS_DIR/Projects needs root for some steps: run the lines above with sudo."
fi

# The chat of an attachment is in the app database, so the step is an app command
# (scripts/move_chat_uploads.py: copy, check, rewrite uploads.json, remove; idempotent; --dry-run). It
# needs the new image: the first update.sh run only says so; run update.sh again (or the command
# below) after Update the stack. Until then old attachments stay where they are and are still shown
# (nothing is lost).
if docker inspect -f '{{.State.Running}}' "$APP_CONTAINER" 2>/dev/null | grep -qx true; then
  if docker exec "$APP_CONTAINER" test -f /app/scripts/move_chat_uploads.py 2>/dev/null; then
    # exec skips the entrypoint: umask 0002 by hand (group-writable workspace entries)
    docker exec -u "$APP_UID:$WS_GID" "$APP_CONTAINER" sh -c 'umask 0002; exec python -m scripts.move_chat_uploads "$@"' \
        _ --data /app/data --workspace /workspace \
      || warn "moving chat attachments into the chats' workspace folders left some alone (see above)."
  else
    say "Chat attachments: after Update the stack, run update.sh again (or:"
    say "  docker exec -u $APP_UID:$WS_GID $APP_CONTAINER sh -c 'umask 0002; exec python -m scripts.move_chat_uploads --data /app/data --workspace /workspace')"
    deferred+=("chat attachments move")
  fi
fi

if [[ -d "$WS_DIR" ]]; then
  agent_ok=false
  a_uid=$(docker exec "$SB_CONTAINER" id -u agent 2>/dev/null || true)
  a_gid=$(docker exec "$SB_CONTAINER" id -g agent 2>/dev/null || true)
  if [[ -z "$a_uid" ]]; then
    warn "can't read the agent user of $SB_CONTAINER (not running?): the workspace group check covers the files only."
    deferred+=("agent uid/gid check" "workspace owner change")
  elif [[ "$a_uid" != "$AGENT_UID" || "$a_gid" != "$WS_GID" ]]; then
    if $sb_stale; then
      # This run built the new image (agent 1001:1500); the old one still runs.
      say "Sandbox: the running (old) container's agent is uid $a_uid / gid $a_gid; this build has $AGENT_UID:$WS_GID."
      say "  Update the stack, then run update.sh again (checks the agent and hands the workspace over)."
      deferred+=("agent uid/gid check" "workspace owner change")
    else
      warn "the sandbox's agent is uid $a_uid / gid $a_gid, want uid $AGENT_UID with primary gid $WS_GID, and the running image is this build: check the 'Agent user' lines of docker/sandbox."
    fi
  else
    agent_ok=true
  fi
  if docker inspect -f '{{.State.Running}}' "$APP_CONTAINER" 2>/dev/null | grep -qx true \
     && ! docker exec "$APP_CONTAINER" awk '/^Groups:/' /proc/1/status 2>/dev/null | grep -qw "$WS_GID"; then
    warn "the app container is not in group $WS_GID yet: the outis service needs group_add: [\"$WS_GID\"] (docker/portainer-stack.yml), then Update the stack."
  fi
  finder=(find)
  if sudo -n true 2>/dev/null; then finder=(sudo -n find); fi
  # Lists what is off, fixes each owner's entries inside its own container (no root), root only for
  # the rest.
  WS_GID=$WS_GID APP_UID=$APP_UID AGENT_UID=$AGENT_UID PKG_UID=$PKG_UID \
    APP_CONTAINER=$APP_CONTAINER SB_CONTAINER=$SB_CONTAINER \
    bash "$SRC/scripts/homebox/workspace-group.sh" "$WS_DIR" \
    || warn "the workspace group setup needs root for the entries listed: run the sudo lines above."
  # Owner changes wait for the rebuilt sandbox (agent in the group), so the
  # running agent never loses access.
  if $agent_ok; then
    ws_owner=$(stat -c %u "$WS_DIR" 2>/dev/null || true)
    if [[ "$ws_owner" != "$APP_UID" ]]; then
      if as_root chown "$APP_UID:$WS_GID" "$WS_DIR" && as_root chmod 2775 "$WS_DIR"; then
        say "Workspace: $WS_DIR is now $APP_UID:$WS_GID, mode 2775."
      else
        warn "$WS_DIR should be $APP_UID:$WS_GID mode 2775: run the sudo lines above."
      fi
    fi
    if [[ -d "$SB_HOME" && -n "$("${finder[@]}" "$SB_HOME" ! -uid "$AGENT_UID" -print -quit 2>/dev/null || true)" ]]; then
      if as_root chown -R "$AGENT_UID:$WS_GID" "$SB_HOME"; then
        say "Sandbox home: handed to the agent ($AGENT_UID:$WS_GID)."
      else
        warn "$SB_HOME holds files of another account: run the sudo line above."
      fi
    fi
  fi
fi

# ---- WebExplorer network ------------------
if net_subnet=$(docker network inspect -f '{{range .IPAM.Config}}{{.Subnet}}{{end}}' "$WX_NET" 2>/dev/null); then
  if [[ "$net_subnet" != "$WX_SUBNET" ]]; then
    warn "$WX_NET has subnet '${net_subnet:-none}', the stack wants $WX_SUBNET."
    say  "  Before Update the stack: stop the stack, docker network rm $WX_NET, then deploy."
  fi
fi

# ---- default network (pinned since the Outis rename) ----------------------
if net_gw=$(docker network inspect -f '{{range .IPAM.Config}}{{.Gateway}}{{end}}' "$DEFAULT_NET" 2>/dev/null); then
  if [[ "$net_gw" != "$DEFAULT_GATEWAY" ]]; then
    warn "$DEFAULT_NET has gateway '${net_gw:-none}', FORWARDED_ALLOW_IPS in the stack expects $DEFAULT_GATEWAY."
    say  "  Fix the stack's networks.default.ipam (or FORWARDED_ALLOW_IPS) before deploying."
  fi
fi

# ---- wake proxy  ---- The old separate Portainer stack "wake-proxy" binds the same ports (11236):
# while its container runs, the stack's outis-wake-proxy cannot start.
if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'wake-proxy'; then
  warn "the old wake-proxy stack is still running (container wake-proxy)."
  say  "  Before Update the stack: Portainer -> stack wake-proxy -> Stop (then delete it)."
  say  "  Set the stack env WAKE_WOL_MAC to its WOL_MAC first (Portainer: stack wake-proxy -> Environment)."
fi

# ---- what changed ---------------------------------------------------------
echo
if [[ -n "$running_sha" ]] && git cat-file -e "$running_sha^{commit}" 2>/dev/null; then
  count=$(git rev-list --count "$running_sha..HEAD")
  say "Changes since the running image ($running_sha): $count commit(s)."
  git log --oneline "$running_sha..HEAD" | head -20
  # Files whose change usually means a hand edit in Portainer or on the host.
  hand=$(git diff --name-only "$running_sha..HEAD" -- \
    docker-compose.yml 'docker-compose.*.yml' 'docker/*.yml' docker/entrypoint.sh \
    Dockerfile docker/webexplorer.Dockerfile docker/webexplorer-firewall.sh docker/sandbox docker/egress-proxy docker/wake-proxy \
    scripts/homebox/update.sh 2>/dev/null || true)
  if [[ -n "$hand" ]]; then
    warn "deploy files changed; check the Portainer stack / host against docker/portainer-stack.yml:"
    printf '  %s\n' $hand
  fi
else
  say "Running image sha unknown (first run or rolled back): no change list."
fi

# ---- prune old image tags -------------------------------------------------
prune() {
  local repo=$1 keep_id cur_id
  cur_id=$(docker image inspect -f '{{.Id}}' "$repo:current" 2>/dev/null || true)
  keep_id=$(docker inspect -f '{{.Image}}' "$2" 2>/dev/null || true)
  docker image ls "$repo" --format '{{.Tag}} {{.ID}} {{.CreatedAt}}' \
    | { grep -E '^[0-9a-f]{7,} ' || true; } | sort -k3 -r | tail -n +$((KEEP_IMAGES + 1)) \
    | while read -r tag _; do
        id=$(docker image inspect -f '{{.Id}}' "$repo:$tag")
        [[ "$id" == "$cur_id" || "$id" == "$keep_id" ]] && continue
        if docker rmi "$repo:$tag" >/dev/null 2>&1; then say "Pruned $repo:$tag"; fi
      done
}
prune "$IMAGE" "$APP_CONTAINER"
prune "$WX_IMAGE" "$WX_CONTAINER"
prune "$SB_IMAGE" "$SB_CONTAINER"
prune "$EG_IMAGE" "$EG_CONTAINER"

echo
say "Built $IMAGE:$sha, $WX_IMAGE:$sha, $SB_IMAGE:$sha and $EG_IMAGE:$sha (all also :current)."
say "Running now: $(docker inspect -f '{{.Config.Image}}' "$APP_CONTAINER" 2>/dev/null || echo none)"
say "Deploy: Portainer -> stack outis -> Update the stack. Then hard-reload the browser."
if (( ${#deferred[@]} )); then
  # Unique, in order.
  todo=$(printf '%s\n' "${deferred[@]}" | awk '!seen[$0]++' | paste -sd, - | sed 's/,/, /g')
  say "Run again after Update the stack: update.sh (waiting for the new containers: $todo)."
fi
say "Roll back: update.sh <old sha>, then Update the stack (docker images $IMAGE lists tags)."
