#!/bin/sh
set -eu

: "${SERVER_SSH_HOST:?Set SERVER_SSH_HOST in the local .env}"
: "${SERVER_SSH_USER:?Set SERVER_SSH_USER in the local .env}"
test -f /run/ssh/client_key
test -s /run/ssh/known_hosts
umask 077
cp /run/ssh/client_key /tmp/client_key
chmod 0600 /tmp/client_key

exec ssh -N -T -F /dev/null \
  -o BatchMode=yes \
  -o StrictHostKeyChecking=yes \
  -o "HostKeyAlias=${SERVER_SSH_HOST_KEY_ALIAS:-$SERVER_SSH_HOST}" \
  -o UserKnownHostsFile=/run/ssh/known_hosts \
  -o IdentitiesOnly=yes \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -i /tmp/client_key \
  -p "${SERVER_SSH_PORT:-22}" \
  -l "$SERVER_SSH_USER" \
  -L "0.0.0.0:13306:127.0.0.1:${SERVER_MYSQL_PORT:-3308}" \
  -L "0.0.0.0:19530:127.0.0.1:${SERVER_MILVUS_PORT:-19530}" \
  -L "0.0.0.0:19200:127.0.0.1:${SERVER_ELASTICSEARCH_PORT:-19200}" \
  -L "0.0.0.0:19000:127.0.0.1:${SERVER_MINIO_PORT:-9000}" \
  "$SERVER_SSH_HOST"
