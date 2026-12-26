#!/bin/sh
# Start sshd (root, few caps). The host key lives in a mounted folder (/etc/ssh/keys =
# /srv/outis/sandbox/sshd), so a rebuilt image keeps the key the app's known_hosts_sandbox trusts; the
# first start makes one. The package venv root is handed to pyadmin when a fresh volume comes up
# root-owned.
#
#   entrypoint.sh            write the env file, prepare sshd, exec it
#   entrypoint.sh env-only   write the env file only (tests)
set -eu
# Ssh sessions don't see the container env, so the git forge's URL (stack env FORGEJO_URL, passed as
# OUTIS_FORGE_URL) goes to a file /etc/profile.d/agent.sh reads. Only a plain http(s)://host[:port] is
# written (the file is sourced by every login shell): no user@, no path (one trailing slash dropped),
# no other characters.  http:// too (a forge on this host reached over docker0);
# git's http_proxy is set.
env_file=${OUTIS_SANDBOX_ENV_FILE:-/run/outis-sandbox.env}
: > "$env_file"
forge=${OUTIS_FORGE_URL:-}
forge=${forge%/}
bad_forge() { echo "outis-sandbox: OUTIS_FORGE_URL $1; ignored." >&2; }
case $forge in
  '') ;;
  http://*|https://*)
    hp=${forge#*://}
    host=${hp%%:*} port=""
    case $hp in *:*) port=${hp#*:} ;; esac
    case $host in
      ''|.*|*.|*..*|*[!A-Za-z0-9.-]*) bad_forge "must be http(s)://host[:port] (no user, no path)" ;;
      *) case $port in
           *[!0-9]*|0*) bad_forge "has a port that is not a number" ;;
           *) if [ -n "$port" ] && [ "$port" -gt 65535 ]; then bad_forge "has a port out of range"
              elif [ -n "$port" ] || [ "$hp" = "$host" ]; then printf "export OUTIS_FORGE_URL='%s'\n" "$forge" > "$env_file"
              else bad_forge "has an empty port"
              fi ;;
         esac ;;
    esac ;;
  *) bad_forge "must start with https:// or http://" ;;
esac
chmod 644 "$env_file"
[ "${1:-}" = env-only ] && exit 0

mkdir -p /run/sshd && chmod 755 /run/sshd
key=/etc/ssh/keys/ssh_host_ed25519_key
if [ ! -s "$key" ]; then
  ssh-keygen -q -t ed25519 -N '' -f "$key"
fi
chmod 600 "$key"
if [ -d /srv/outis-pyenv ] && [ "$(stat -c %u /srv/outis-pyenv)" != 1002 ]; then
  chown 1002:1002 /srv/outis-pyenv && chmod 755 /srv/outis-pyenv
fi
exec /usr/sbin/sshd -D -e -f /etc/ssh/sshd_config
