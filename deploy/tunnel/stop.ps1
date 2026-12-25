# Closes the public link. The project itself keeps running on this machine.
$env:SITE_USER = "x"; $env:SITE_PASSWORD_HASH = "x"
docker compose -f (Join-Path $PSScriptRoot "docker-compose.yaml") down
Remove-Item (Join-Path $PSScriptRoot "access.local.txt") -ErrorAction SilentlyContinue
