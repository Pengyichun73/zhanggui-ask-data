#!/bin/sh
set -eu

config=/etc/nginx/conf.d/default.conf
secret=${ZHANGGUI_GATEWAY_SECRET:-}

escaped_secret=$(printf '%s' "$secret" | sed 's/[\\&|]/\\&/g')
sed -i "s|__ZHANGGUI_GATEWAY_SECRET__|$escaped_secret|g" "$config"
