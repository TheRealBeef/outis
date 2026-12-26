#!/bin/bash
# Keys and folders for docker/sandbox.yml; keeps what exists.
set -euo pipefail
keys=${SETUP_KEYS:-/keys} auth=${SETUP_AUTH:-/auth} sshd=${SETUP_SSHD:-/sshd}
workspace=${SETUP_WORKSPACE:-/workspace} home=${SETUP_HOME:-/home/agent}
puid=${PUID:-1000} pgid=${PGID:-1000}

login_key() {   # <key file> <sandbox user>
  [ -s "$keys/$1" ] || ssh-keygen -q -t ed25519 -N '' -C "outis-$2" -f "$keys/$1"
  ssh-keygen -y -f "$keys/$1" > "$auth/$2"
  chmod 644 "$auth/$2"
  chown "$puid:$pgid" "$keys/$1"
  chmod 600 "$keys/$1"
}

mkdir -p "$keys" "$auth" "$sshd" "$workspace" "$home"
login_key sandbox_ed25519 agent
login_key sandbox_pkg_ed25519 pyadmin

[ -s "$sshd/ssh_host_ed25519_key" ] || ssh-keygen -q -t ed25519 -N '' -C outis-sandbox -f "$sshd/ssh_host_ed25519_key"
printf '[sandbox]:2222 %s\n' "$(ssh-keygen -y -f "$sshd/ssh_host_ed25519_key" | cut -d' ' -f1,2)" > "$keys/known_hosts_sandbox"
chown "$puid:$pgid" "$keys" "$keys/known_hosts_sandbox"
chmod 700 "$keys" "$sshd"

chown "$puid:1500" "$workspace"
chmod 2775 "$workspace"
chown 1001:1500 "$home"
echo "sandbox-setup: ready."
