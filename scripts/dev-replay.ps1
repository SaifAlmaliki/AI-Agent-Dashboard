# Starts the twin stack and replays the CSV export into the local dev broker (Windows; same steps as `make replay`).
# Usage: scripts\dev-replay.ps1 [-Speed 10]
param(
    [int]$Speed = 10
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$dockerUp = $false
try {
    docker info *> $null
    $dockerUp = ($LASTEXITCODE -eq 0)
} catch {
    $dockerUp = $false
}
if (-not $dockerUp) {
    Write-Host 'Docker is not running. Start Docker Desktop and run this script again.'
    exit 1
}

$envFile = Join-Path $root 'services\rca-service\.env'
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $root 'services\rca-service\.env.example') $envFile
    Write-Host "Created $envFile from .env.example."
    Write-Host 'Replace every REPLACE_ME (passwords and RCA_SHARED_SECRET), then run this script again.'
    Write-Host 'Generate a value with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
    exit 1
}

docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:REPLAY_SPEED = "$Speed"
docker compose --profile replay up -d --build replay
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ''
Write-Host "Replay running at ${Speed}x. Follow it with: docker compose logs -f replay"
Write-Host 'Create a dev token (valid 60 s), then call the API:'
Write-Host '  $token = docker compose exec -T rca-api python -m rca.core.auth dev-token'
Write-Host '  curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8080/v1/assets'
