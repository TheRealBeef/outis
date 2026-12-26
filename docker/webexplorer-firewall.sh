#!/bin/sh
# Host firewall for WebExplorer's egress network (second layer behind WebExplorer's own public-address
# checks). Internet only: traffic from the egress subnet to LAN, tailnet, link-local, other Docker
# networks and the host itself is dropped. Only the webexplorer container is on that subnet; outis
# talks to it over a separate internal network. On that network the parser's own address
# (WEBEXPLORER_INTERNAL_IP) may only answer (ESTABLISHED,RELATED); a new connection from it, to the
# app or the host, is dropped. Docker sets bridge-nf-call-iptables, so traffic between containers on
# one bridge passes DOCKER-USER.
#
# Safe to run again: owns three chains (WEBEXPLORER-FWD, -IN, -INT), refills them and adds the
# jumps once. Start at boot: README.md, "Add the firewall".
# Check: sudo iptables -S WEBEXPLORER-FWD; ... -S WEBEXPLORER-IN; ... -S WEBEXPLORER-INT
# Remove: webexplorer-firewall.sh --remove
set -eu

WX_NET="${WEBEXPLORER_EGRESS_SUBNET:-172.30.98.0/24}"
WX_INT_IP="${WEBEXPLORER_INTERNAL_IP:-172.30.97.10}"
IPT="${IPTABLES:-iptables}"
BLOCK="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16 127.0.0.0/8 0.0.0.0/8 224.0.0.0/4 240.0.0.0/4"

remove() {
    while $IPT -D DOCKER-USER -s "$WX_NET" -j WEBEXPLORER-FWD 2>/dev/null; do :; done
    while $IPT -D INPUT -s "$WX_NET" -j WEBEXPLORER-IN 2>/dev/null; do :; done
    while $IPT -D DOCKER-USER -s "$WX_INT_IP" -j WEBEXPLORER-INT 2>/dev/null; do :; done
    while $IPT -D INPUT -s "$WX_INT_IP" -j WEBEXPLORER-IN 2>/dev/null; do :; done
    for c in WEBEXPLORER-FWD WEBEXPLORER-IN WEBEXPLORER-INT; do
        $IPT -F "$c" 2>/dev/null || true
        $IPT -X "$c" 2>/dev/null || true
    done
}

if [ "${1:-}" = "--remove" ]; then
    remove
    exit 0
fi

$IPT -N WEBEXPLORER-FWD 2>/dev/null || $IPT -F WEBEXPLORER-FWD
$IPT -N WEBEXPLORER-IN 2>/dev/null || $IPT -F WEBEXPLORER-IN
$IPT -N WEBEXPLORER-INT 2>/dev/null || $IPT -F WEBEXPLORER-INT

# Forwarded traffic (DOCKER-USER sees it before Docker's own rules).
for net in $BLOCK; do
    $IPT -A WEBEXPLORER-FWD -d "$net" -j DROP                  # LAN, tailnet, other bridges
done
$IPT -A WEBEXPLORER-FWD -j RETURN                              # public internet

# Traffic addressed to the host itself (any of its addresses) arrives on INPUT.
# Docker's embedded DNS answers inside the container's namespace, so this does
# not break name resolution.
$IPT -A WEBEXPLORER-IN -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
$IPT -A WEBEXPLORER-IN -j DROP

# The internal network: answers to outis pass, nothing new leaves the parser.
$IPT -A WEBEXPLORER-INT -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
$IPT -A WEBEXPLORER-INT -j DROP

$IPT -C DOCKER-USER -s "$WX_NET" -j WEBEXPLORER-FWD 2>/dev/null \
    || $IPT -I DOCKER-USER 1 -s "$WX_NET" -j WEBEXPLORER-FWD
$IPT -C INPUT -s "$WX_NET" -j WEBEXPLORER-IN 2>/dev/null \
    || $IPT -I INPUT 1 -s "$WX_NET" -j WEBEXPLORER-IN
$IPT -C DOCKER-USER -s "$WX_INT_IP" -j WEBEXPLORER-INT 2>/dev/null \
    || $IPT -I DOCKER-USER 1 -s "$WX_INT_IP" -j WEBEXPLORER-INT
$IPT -C INPUT -s "$WX_INT_IP" -j WEBEXPLORER-IN 2>/dev/null \
    || $IPT -I INPUT 1 -s "$WX_INT_IP" -j WEBEXPLORER-IN
