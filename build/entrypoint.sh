#!/bin/sh
set -e

if [ -z "${ip}" ]; then
  echo "IP is mandatory, please run with -e ip=xxxx"
  exit 1
fi

envsubst '${fe_port}' < /etc/nginx/nginx.conf.sample > /etc/nginx/nginx.conf

# Inject runtime backend configuration into the built SPA
CONFIG_SCRIPT="<script>window.__STREAMIFY_CONFIG__={\"ip\":\"${ip}\",\"port\":${be_port}};</script>"
sed -i "s|<!--APP_CONFIG-->|${CONFIG_SCRIPT}|" /web/index.html

nginx
cron
exec gunicorn -b "0.0.0.0:${be_port}" run:app
