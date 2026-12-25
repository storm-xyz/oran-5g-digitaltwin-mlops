# Opens a temporary public link to the running stack, protected by a new random password.
# The link works while this machine and Docker are on. Close it with stop.ps1.
$ErrorActionPreference = "Stop"
$compose = Join-Path $PSScriptRoot "docker-compose.yaml"
$access = Join-Path $PSScriptRoot "access.local.txt"

$bytes = New-Object byte[] 10
$rng = [Security.Cryptography.RandomNumberGenerator]::Create(); $rng.GetBytes($bytes); $rng.Dispose()
$password = -join ($bytes | ForEach-Object { $_.ToString("x2") })
$hash = docker run --rm caddy:2-alpine caddy hash-password --plaintext $password
if ($LASTEXITCODE -ne 0) { throw "could not hash the password" }

# Process variables only: nothing secret is written to an env file.
$env:SITE_USER = "oran"; $env:SITE_PASSWORD_HASH = $hash
$ErrorActionPreference = "Continue"
docker compose -f $compose up -d --force-recreate
if ($LASTEXITCODE -ne 0) { throw "could not start the tunnel" }

$url = $null
for ($i = 0; $i -lt 30 -and -not $url; $i++) {
    Start-Sleep 1
    $log = (cmd /c "docker compose -f `"$compose`" logs --no-color cloudflared 2>&1") -join "`n"
    if ($log -match "https://[a-z0-9]+(-[a-z0-9]+)+\.trycloudflare\.com") { $url = $Matches[0] }
}
if (-not $url) { docker compose -f $compose down; throw "Cloudflare did not return a link" }

"Link:     $url", "User:     oran", "Password: $password" | Out-File $access -Encoding ascii
Write-Host "Link: $url"
Write-Host "Login details: $access"
