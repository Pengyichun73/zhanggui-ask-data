#!/bin/sh
set -eu

: "${SERVER_SSH_HOST:?Set SERVER_SSH_HOST in the local .env}"
: "${SERVER_SSH_USER:?Set SERVER_SSH_USER in the local .env}"
test -f /run/ssh/client_key
test -s /run/ssh/known_hosts
umask 077
cp /run/ssh/client_key /tmp/client_key
chmod 0600 /tmp/client_key

ssh_pid=""
attempt=0

stop() {
  trap - TERM INT
  if [ -n "$ssh_pid" ]; then
    kill -TERM "$ssh_pid" 2>/dev/null || true
    wait "$ssh_pid" 2>/dev/null || true
  fi
  exit 0
}

trap stop TERM INT

while :; do
  attempt=$((attempt + 1))
  if [ "$attempt" -gt 5 ]; then
    printf '%s tunnel_reconnect_failed attempts=5\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >&2
    exit 1
  fi

  printf '%s tunnel_connect attempt=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$attempt" >&2
  ssh -N -T -F /dev/null \
    -o BatchMode=yes \
    -o StrictHostKeyChecking=yes \
    -o "HostKeyAlias=${SERVER_SSH_HOST_KEY_ALIAS:-$SERVER_SSH_HOST}" \
    -o UserKnownHostsFile=/run/ssh/known_hosts \
    -o IdentitiesOnly=yes \
    -o ExitOnForwardFailure=yes \
    -o TCPKeepAlive=yes \
    -o ServerAliveInterval=20 \
    -o ServerAliveCountMax=3 \
    -i /tmp/client_key \
    -p "${SERVER_SSH_PORT:-22}" \
    -l "$SERVER_SSH_USER" \
    -L "0.0.0.0:13306:127.0.0.1:${SERVER_MYSQL_PORT:-3308}" \
    -L "0.0.0.0:19530:127.0.0.1:${SERVER_MILVUS_PORT:-19530}" \
    -L "0.0.0.0:19200:127.0.0.1:${SERVER_ELASTICSEARCH_PORT:-19200}" \
    -L "0.0.0.0:19000:127.0.0.1:${SERVER_MINIO_PORT:-9000}" \
    "$SERVER_SSH_HOST" &
  ssh_pid=$!
  status=0
  wait "$ssh_pid" || status=$?
  ssh_pid=""
  printf '%s tunnel_disconnected attempt=%s exit=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$attempt" "$status" >&2

  case "$status" in
    0|255) ;;
    *) exit "$status" ;;
  esac

  case "$attempt" in
    1|2) sleep 5 ;;
    *) sleep 20 ;;
  esac
done
