#!/usr/bin/env bash
# Hand administration of the agent-shell sandbox (outis-sandbox), for the
# person who runs the host; the agent never gets this.
#
#   sandbox-admin.sh shell [root|agent|pyadmin]   interactive shell (default root;
#                                                 root gets full caps for this shell)
#   sandbox-admin.sh run <user> <command...>      one command as that user
#   sandbox-admin.sh packages                     edit the extra apt packages list
#   sandbox-admin.sh build                        rebuild outis-sandbox:current only
#   sandbox-admin.sh allowlist                    edit the egress allowlist, restart outis-egress
#   sandbox-admin.sh status                       users, image, egress (PyPI, Forgejo), venv owner
#
# The root filesystem is read-only: a package installed in a shell is gone at the next restart.
# Lasting system packages go in /srv/outis/sandbox/extra-apt.txt (built into the image), Python
# packages through Settings > Agent Tools > Python packages (venvs owned by pyadmin).
set -euo pipefail
ROOT=${OUTIS_ROOT:-/srv/outis}
SRC=$ROOT/src
SB=outis-sandbox
EG=outis-egress
EXTRA_APT=$ROOT/sandbox/extra-apt.txt
ALLOWLIST=$ROOT/egress/allowlist
EDITOR=${EDITOR:-nano}

user_flag() {
  case "${1:-root}" in
    root) echo "-u 0 --privileged" ;;
    agent) echo "-u agent -w /workspace" ;;
    pyadmin) echo "-u pyadmin -w /srv/outis-pyenv" ;;
    *) echo "unknown user '$1' (root, agent, pyadmin)" >&2; exit 2 ;;
  esac
}

cmd=${1:-help}; shift || true
case "$cmd" in
  shell)
    # shellcheck disable=SC2046
    exec docker exec -it $(user_flag "${1:-root}") "$SB" bash -l ;;
  run)
    u=${1:?user}; shift
    # shellcheck disable=SC2046
    exec docker exec $(user_flag "$u") "$SB" bash -lc "$*" ;;
  packages)
    [[ -f "$EXTRA_APT" ]] || printf '# Extra Debian packages for outis-sandbox, words separated by spaces or lines.\n# Then: sandbox-admin.sh build (or update.sh), then Update the stack.\n' | sudo tee "$EXTRA_APT" >/dev/null
    sudo "$EDITOR" "$EXTRA_APT"
    echo "Now: $0 build, then Portainer: Update the stack." ;;
  build)
    extra=$(sed 's/#.*//' "$EXTRA_APT" 2>/dev/null | tr -s '[:space:]' ' ' | sed 's/^ //; s/ $//' || true)
    docker build --build-arg "EXTRA_APT=$extra" -t outis-sandbox:current "$SRC/docker/sandbox"
    echo "Built outis-sandbox:current. Portainer: stack outis -> Update the stack." ;;
  allowlist)
    sudo "$EDITOR" "$ALLOWLIST"
    docker restart "$EG" >/dev/null && echo "Restarted $EG. Refused hosts: docker logs $EG | grep -i refused" ;;
  status)
    docker inspect -f 'image {{.Config.Image}}  started {{.State.StartedAt}}' "$SB"
    docker exec "$SB" sh -c 'id agent; id pyadmin; stat -c "venvs: %U:%G %a %n" /srv/outis-pyenv; echo "proxy: https $https_proxy, http $http_proxy"'
    # A locked account ("!" password) refuses SSH keys too (UsePAM no): every agent shell call fails
    # "publickey".
    for u in agent pyadmin; do
      pw=$(docker exec -u 0 "$SB" getent shadow "$u" 2>/dev/null | cut -d: -f2)
      case "$pw" in
        '!'*) echo "login $u: LOCKED (sshd refuses its key): rebuild the sandbox image (update.sh), then Update the stack" ;;
        '') echo "login $u: unknown" ;;
        *) echo "login $u: ok" ;;
      esac
    done
    docker inspect -f 'egress image {{.Config.Image}}' "$EG"
    docker exec "$SB" sh -c 'curl -s -m 10 -o /dev/null -w "pypi via proxy: %{http_code}\n" https://pypi.org/simple/' || true
    # Plain HTTP goes only to an http:// forge: anything else is refused (403).
    docker exec "$SB" sh -c 'curl -s -m 10 -o /dev/null -w "plain http to pypi via proxy (403 expected): %{http_code}\n" http://pypi.org/simple/' || true
    # The forge is the stack env FORGEJO_URL, read from the running proxy. 200 = proxy, port and
    # FORGEJO_HOST_IP all right. An http:// URL goes through the same proxy as plain HTTP (curl reads
    # http_proxy; no TLS), https through CONNECT.
    forge=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$EG" 2>/dev/null | sed -n 's/^FORGEJO_URL=//p' | head -1 || true)
    if [[ -n "$forge" ]]; then
      docker exec "$SB" sh -c 'curl -s -m 10 -o /dev/null -w "forgejo via proxy ($1): %{http_code}\n" "$1/api/healthz"' _ "$forge" || true
      docker exec "$SB" sh -c '. /run/outis-sandbox.env 2>/dev/null; echo "sandbox OUTIS_FORGE_URL: ${OUTIS_FORGE_URL:-unset}"' || true
    else
      echo "forgejo: FORGEJO_URL not set in the stack (no agent git)."
    fi ;;
  *)
    sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
