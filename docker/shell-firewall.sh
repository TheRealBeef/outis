#!/bin/sh
# Host firewall for docker/sandbox.yml: the sandbox reaches the egress proxy and nothing else.
# Idempotent; own chains only. Install and start at boot: README.md, "Add the firewall".
# Remove: shell-firewall.sh --remove
set -eu

SB_IP="${SANDBOX_IP:-172.30.99.10}"
PROXY_IP="${SANDBOX_PROXY_IP:-172.30.99.3}"
IPT="${IPTABLES:-iptables}"

remove() {
    while $IPT -D DOCKER-USER -s "$SB_IP" -j OUTIS-SHELL-FWD 2>/dev/null; do :; done
    while $IPT -D INPUT -s "$SB_IP" -j OUTIS-SHELL-IN 2>/dev/null; do :; done
    for c in OUTIS-SHELL-FWD OUTIS-SHELL-IN; do
        $IPT -F "$c" 2>/dev/null || true
        $IPT -X "$c" 2>/dev/null || true
    done
}

if [ "${1:-}" = "--remove" ]; then
    remove
    exit 0
fi

$IPT -N OUTIS-SHELL-FWD 2>/dev/null || $IPT -F OUTIS-SHELL-FWD
$IPT -N OUTIS-SHELL-IN 2>/dev/null || $IPT -F OUTIS-SHELL-IN

$IPT -A OUTIS-SHELL-FWD -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
$IPT -A OUTIS-SHELL-FWD -d "$PROXY_IP" -p tcp --dport 8888 -j RETURN
$IPT -A OUTIS-SHELL-FWD -j DROP

$IPT -A OUTIS-SHELL-IN -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
$IPT -A OUTIS-SHELL-IN -j DROP

$IPT -C DOCKER-USER -s "$SB_IP" -j OUTIS-SHELL-FWD 2>/dev/null \
    || $IPT -I DOCKER-USER 1 -s "$SB_IP" -j OUTIS-SHELL-FWD
$IPT -C INPUT -s "$SB_IP" -j OUTIS-SHELL-IN 2>/dev/null \
    || $IPT -I INPUT 1 -s "$SB_IP" -j OUTIS-SHELL-IN
