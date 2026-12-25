#!/usr/bin/env bash
# Runs ON the VM (Ubuntu 24.04), from the project root:
#   bash deploy/azure/setup-vm.sh <public-host-name>
# Installs Docker, creates fresh secrets for this server, starts the stack.
set -euo pipefail
HOST="${1:?usage: setup-vm.sh <public-host-name>}"
cd "$(dirname "$0")/../.."
[ -f Dataset_Clean_ML.csv ] || { echo "Dataset_Clean_ML.csv is missing" >&2; exit 1; }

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
        echo "Operator API key (for the buttons in the UI): $api_key"
        echo "Grafana (SSH tunnel to port 3001): admin / $grafana_password"
    } > "$HOME/oran-access.txt"
fi

sudo docker compose -f docker-compose.yaml -f docker-compose.cloud.yaml up -d --build
echo "Started. Access details: ~/oran-access.txt on this VM"
