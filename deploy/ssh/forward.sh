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
sleep_pid=""
attempt=0
control_socket=/tmp/ssh-control
error_log=/tmp/ssh-error.log

stop() {
  trap - TERM INT
  if [ -n "$sleep_pid" ]; then
    kill -TERM "$sleep_pid" 2>/dev/null || true
    wait "$sleep_pid" 2>/dev/null || true
  fi
  if [ -n "$ssh_pid" ]; then
    kill -TERM "$ssh_pid" 2>/dev/null || true
    wait "$ssh_pid" 2>/dev/null || true
  fi
  exit 0
}

trap stop TERM INT

while :; do
  attempt=$((attempt + 1))
  printf '%s tunnel_connect attempt=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$attempt" >&2
  : > "$error_log"
  reverse_args=""
  if [ "${SERVER_LLM_REVERSE_FORWARD_ENABLED:-false}" = "true" ]; then
    reverse_args="-R 127.0.0.1:${SERVER_LLM_REVERSE_PORT:-13425}:${LOCAL_LLM_GATEWAY_HOST:-host.docker.internal}:${LOCAL_LLM_GATEWAY_PORT:-3425}"
  fi
  # shellcheck disable=SC2086
  LC_ALL=C ssh -N -T -F /dev/null -M -S "$control_socket" \
    -o BatchMode=yes \
    -o StrictHostKeyChecking=yes \
    -o "HostKeyAlias=${SERVER_SSH_HOST_KEY_ALIAS:-$SERVER_SSH_HOST}" \
    -o UserKnownHostsFile=/run/ssh/known_hosts \
    -o IdentitiesOnly=yes \
    -o ExitOnForwardFailure=yes \
    -o ConnectTimeout=10 \
    -o ConnectionAttempts=1 \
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
    -L "0.0.0.0:16379:127.0.0.1:${SERVER_REDIS_PORT:-6379}" \
    $reverse_args \
    "$SERVER_SSH_HOST" 2> "$error_log" &
  ssh_pid=$!
  while kill -0 "$ssh_pid" 2>/dev/null; do
    if [ -S "$control_socket" ] && ssh -F /dev/null -S "$control_socket" -O check "$SERVER_SSH_HOST" >/dev/null 2>&1; then
      attempt=0
      break
    fi
    sleep 1 &
    sleep_pid=$!
    wait "$sleep_pid" || true
    sleep_pid=""
  done
  status=0
  wait "$ssh_pid" || status=$?
  ssh_pid=""
  printf '%s tunnel_disconnected attempt=%s exit=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$attempt" "$status" >&2

  case "$status" in
    0|255) ;;
    *) exit "$status" ;;
  esac
  if grep -Eq 'Permission denied|Host key verification failed|REMOTE HOST IDENTIFICATION HAS CHANGED|Load key .*:|Bad configuration option' "$error_log"; then
    exit "$status"
  fi
  if [ "$attempt" -ge 5 ]; then
    printf '%s tunnel_reconnect_failed attempts=5\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >&2
    exit 1
  fi

  case "$attempt" in
    0|1|2) delay=5 ;;
    *) delay=20 ;;
  esac
  sleep "$delay" &
  sleep_pid=$!
  wait "$sleep_pid" || true
  sleep_pid=""
done
