# The allowlist is mounted from the host (/srv/outis/egress/allowlist; docker/egress-proxy/allowlist
# is the default update.sh installs when the host file is missing).  entrypoint.sh writes URL filter
# rules (allowlist hosts on :443, plus the git forge of the stack env FORGEJO_URL: its one scheme and
# host:port) into a tmpfs config at every start (docker/portainer-stack.yml mounts /tmp as tmpfs).
FROM docker.io/library/alpine:3.22
RUN apk add --no-cache tinyproxy
COPY tinyproxy.conf /etc/tinyproxy/tinyproxy.conf
COPY entrypoint.sh /usr/local/bin/outis-egress-entrypoint
RUN chmod 0755 /usr/local/bin/outis-egress-entrypoint
USER tinyproxy
EXPOSE 8888
ENTRYPOINT ["/usr/local/bin/outis-egress-entrypoint"]
