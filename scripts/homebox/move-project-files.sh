#!/usr/bin/env bash
# one-off, idempotent host step run by update.sh. Project files moved from the app's data folder
# (DATA/projects/<id>/files) into the shared workspace (WS/Projects/<id>), where the sandbox shell
# sees them. App state of a project (history/, trash/) stays in DATA/projects/<id>.
#
#   move-project-files.sh [--dry-run] DATA_DIR WORKSPACE_DIR
#
# Per project: nothing happens when WS/Projects/<id> exists already (moved
# before, or the new app made it); else the contents of files/ move there and
# the empty files/ folder goes. Moved entries get the workspace group
# (WS_GID, default 1500), folders group rwx + setgid, files group rw, like
# everything else in the workspace. Uses sudo -n when it works, else runs as
# the calling user. Prints what it did; exit 1 when a step failed.
set -uo pipefail

dry=false
if [[ "${1:-}" == "--dry-run" ]]; then dry=true; shift; fi
if [[ $# -ne 2 ]]; then
  printf 'usage: %s [--dry-run] DATA_DIR WORKSPACE_DIR\n' "$0" >&2
  exit 2
fi
DATA=$1
WS=$2
WS_GID=${WS_GID:-1500}
APP_UID=${APP_UID:-1000}
SRC_DIR="$DATA/projects"
DST_DIR="$WS/Projects"

say() { printf '%s\n' "$*"; }

# Run "$@": as root through sudo -n when that works, else as this user.
run() {
  if $dry; then say "  would run: $(printf '%q ' "$@")"; return 0; fi
  if sudo -n true 2>/dev/null; then sudo -n "$@"; else "$@"; fi
}

[[ -d "$SRC_DIR" && -d "$WS" ]] || exit 0
status=0
shopt -s nullglob
for files in "$SRC_DIR"/pj-*/files; do
  [[ -d "$files" && ! -L "$files" ]] || continue
  id=$(basename "$(dirname "$files")")
  [[ "$id" =~ ^pj-[0-9a-f]{12}$ ]] || continue
  dst="$DST_DIR/$id"
  if [[ -e "$dst" || -L "$dst" ]]; then
    say "Projects: $id is in the workspace already; $files left alone (check it, then remove it by hand)."
    continue
  fi
  say "Projects: moving $files -> $dst"
  if [[ ! -d "$DST_DIR" ]]; then
    if ! run install -d -m 2775 -o "$APP_UID" -g "$WS_GID" "$DST_DIR" 2>/dev/null; then
      run mkdir "$DST_DIR" || { status=1; continue; }
      run chgrp "$WS_GID" "$DST_DIR" || status=1
      run chmod 2775 "$DST_DIR" || status=1
    fi
  fi
  # A move inside one file system keeps owners; across file systems mv copies
  # them (as root) or the calling user owns the copy.
  run mv -T "$files" "$dst" || { say "Projects: move of $id failed."; status=1; continue; }
  run chgrp -R "$WS_GID" "$dst" || { say "Projects: chgrp $WS_GID on $dst failed."; status=1; }
  run find "$dst" -type d -exec chmod g+rwxs {} + || status=1
  run find "$dst" -type f -exec chmod g+rw {} + || status=1
done
[[ $status -eq 0 ]] || say "Projects: some steps failed (see above); run them again with sudo."
exit $status
