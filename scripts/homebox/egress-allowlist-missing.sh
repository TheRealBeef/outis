#!/usr/bin/env bash
# Lines of the repo's default egress allowlist that the live one (the user's, never overwritten)
# lacks, one per line on stdout. A live line "# skip <line>" marks one as not wanted.
#
#   egress-allowlist-missing.sh <repo default> <live allowlist>
#
# update.sh names them; sandbox-admin.sh allowlist adds them.
set -euo pipefail
default=${1:?repo default allowlist}
live=${2:?live allowlist}
while IFS= read -r line || [[ -n "$line" ]]; do
  line=${line%$'\r'}
  line=${line%"${line##*[![:space:]]}"}
  [[ -z "$line" || "$line" == \#* ]] && continue
  grep -qxF -- "$line" "$live" || grep -qxF -- "# skip $line" "$live" || printf '%s\n' "$line"
done < "$default"
