#!/usr/bin/env bash
# Host step run by update.sh on every update.
#
#   workspace-group.sh WORKSPACE_DIR
#
# Target state: every
# workspace entry of the app (APP_UID) or the agent (AGENT_UID) has the
# workspace group (WS_GID), every folder is group rwx + setgid, every file
# group rw. pyadmin's (PKG_UID) entries and .outis/pyenv are left alone. Only
# groups change and bits are added, never an owner or an existing right.
#
# Quiet when nothing needs doing. Otherwise it lists the first entries that
# need a fix (owner:group mode type path: tells which side made them), then
# repairs without root: the app's entries as the app user inside the app
# container, the agent's as the agent inside the sandbox container (each
# owner may chgrp/chmod its own files). Root (sudo -n, else printed sudo
# lines) is only for what is left after that. Exit 1 when sudo lines were
# printed.
#
# Env: WS_GID APP_UID AGENT_UID PKG_UID APP_CONTAINER SB_CONTAINER WS_MOUNT (the workspace path inside
# both containers) WS_SHOW (entries listed).
set -uo pipefail

if [[ $# -ne 1 ]]; then
  printf 'usage: %s WORKSPACE_DIR\n' "$0" >&2
  exit 2
fi
WS_DIR=$1
WS_GID=${WS_GID:-1500}
APP_UID=${APP_UID:-1000}
AGENT_UID=${AGENT_UID:-1001}
PKG_UID=${PKG_UID:-1002}
APP_CONTAINER=${APP_CONTAINER:-outis}
SB_CONTAINER=${SB_CONTAINER:-outis-sandbox}
WS_MOUNT=${WS_MOUNT:-/workspace}
WS_SHOW=${WS_SHOW:-10}

say()  { printf '%s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }

# Run "$@" as root with sudo -n; without sudo, or when sudo refuses it, print it.
as_root() {
  if sudo -n true 2>/dev/null && sudo -n "$@" 2>/dev/null; then return 0; fi
  say "  sudo $(printf '%q ' "$@")"
  return 1
}

[[ -d "$WS_DIR" ]] || exit 0

# Entries of OWNERS (find -uid tests) under ROOT that are off target.
#   sel ROOT OWNER_TEST...  -> find arguments up to the owner test
sel() {
  local root=$1; shift
  printf '%s\0' "$root" \( -path "$root/.outis/pyenv" -o -uid "$PKG_UID" \) -prune -o ! -type l "$@"
}
OWNERS=( \( -uid "$APP_UID" -o -uid "$AGENT_UID" \) )
OFF=( \( ! -gid "$WS_GID" -o \( -type d ! -perm -2070 \) -o \( -type f ! -perm -060 \) \) )

finder=(find)
if sudo -n true 2>/dev/null; then finder=(sudo -n find); fi

mapfile -d '' HOST < <(sel "$WS_DIR" "${OWNERS[@]}")

off_entries() {   # up to $1 lines: owner:group mode type path
  "${finder[@]}" "${HOST[@]}" "${OFF[@]}" -printf '%U:%G %#m %y %p\n' 2>/dev/null | head -n "$1"
}

first=$(off_entries "$WS_SHOW")
[[ -n "$first" ]] || exit 0
say "Workspace: entries off the shared group $WS_GID / group rw / folder setgid (first $WS_SHOW; uid:gid mode type path):"
printf '%s\n' "$first" | sed 's/^/  /'

running() { docker inspect -f '{{.State.Running}}' "$1" 2>/dev/null | grep -qx true; }

# Fix UID's own entries inside CONTAINER, as UID (no root needed).
fix_in() {
  local container=$1 uid=$2 label=$3
  local -a s
  mapfile -d '' s < <(sel "$WS_MOUNT" -uid "$uid")
  if ! running "$container"; then
    say "Workspace: $container is not running; the $label's entries need the sudo lines below."
    return 1
  fi
  local -a ex=(docker exec -u "$uid:$WS_GID" "$container")
  "${ex[@]}" find "${s[@]}" ! -gid "$WS_GID" -exec chgrp "$WS_GID" {} + 2>/dev/null
  "${ex[@]}" find "${s[@]}" -type d ! -perm -2070 -exec chmod g+rwxs {} + 2>/dev/null
  "${ex[@]}" find "${s[@]}" -type f ! -perm -060 -exec chmod g+rw {} + 2>/dev/null
  return 0
}

fix_in "$APP_CONTAINER" "$APP_UID" app
fix_in "$SB_CONTAINER" "$AGENT_UID" agent

if [[ -z "$(off_entries 1)" ]]; then
  say "Workspace: group $WS_GID set up (fixed inside the containers, no root needed)."
  exit 0
fi
say "Workspace: left after the in-container fix:"
off_entries "$WS_SHOW" | sed 's/^/  /'
ok=true
as_root find "${HOST[@]}" ! -gid "$WS_GID" -exec chgrp "$WS_GID" {} + || ok=false
as_root find "${HOST[@]}" -type d ! -perm -2070 -exec chmod g+rwxs {} + || ok=false
as_root find "${HOST[@]}" -type f ! -perm -060 -exec chmod g+rw {} + || ok=false
if $ok; then
  say "Workspace: group $WS_GID set up."
  exit 0
fi
exit 1
