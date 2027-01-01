#!/usr/bin/env bash
# Runs ON the VM (Ubuntu 24.04), from the project root:
#   bash deploy/azure/setup-vm.sh <public-host-name>
# Installs Docker, creates fresh secrets for this server, starts the stack.
set -euo pipefail
HOST="${1:?usage: setup-vm.sh <public-host-name>}"
cd "$(dirname "$0")/../.."
for f in Dataset_Clean_ML.csv Lower_Layer_Data.db; do
  [ -f "$f" ] || { echo "$f is missing" >&2; exit 1; }
done

if ! command -v docker >/dev/null; then
    curl -fsSL https://get.docker.com | sudo sh
fi

if [ ! -f .env ]; then
    # Secrets are generated here and never leave the VM.
    umask 077
    rnd() { openssl rand -hex 24; }
    site_password="$(openssl rand -hex 10)"
    hash="$(sudo docker run --rm caddy:2-alpine caddy hash-password --plaintext "$site_password")"
    api_key="$(rnd)"
    grafana_password="$(rnd)"
    {
        echo "INFLUXDB_PASSWORD=$(rnd)"
        echo "INFLUXDB_TOKEN=$(rnd)"
        echo "GRAFANA_ADMIN_PASSWORD=$grafana_password"
        echo "API_KEY=$api_key"
        echo "SITE_HOST=$HOST"
        echo "SITE_USER=oran"
        # Single quotes: compose must not expand the $ signs of the hash.
        echo "SITE_PASSWORD_HASH='$hash'"
    } > .env
    {
        echo "Site:     https://$HOST"
        echo "User:     oran"
        echo "Password: $site_password"
        echo "Service API key (scripts and the live connector): $api_key"
        echo "Grafana (SSH tunnel to port 3001): admin / $grafana_password"
    } > "$HOME/oran-access.txt"
fi

mkdir -p incoming
sudo chown 10001:10001 incoming   # the connector's user moves the files it has read
sudo docker compose -f docker-compose.yaml -f docker-compose.oran5g.yaml -f docker-compose.cloud.yaml up -d --build

# First application account, only when there is none yet. The password goes through standard input.
if ! grep -q '^App account:' "$HOME/oran-access.txt" 2>/dev/null; then
    until curl -sf http://127.0.0.1:8000/health >/dev/null; do sleep 5; done
    app_password="$(openssl rand -hex 10)"
    printf '%s\n' "$app_password" | sudo docker exec -i -u 1000 oran-fastapi python -m core.users admin admin
    echo "App account: admin / $app_password (asked after the site login)" >> "$HOME/oran-access.txt"
fi
echo "Started. Access details: ~/oran-access.txt on this VM"
