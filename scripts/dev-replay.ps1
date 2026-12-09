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

# One secrets file per container (see docker-compose.yml). Missing ones are copied from their .example.
$envFiles = @(
    'infra\env\db.env',
    'infra\env\mosquitto.env',
    'infra\env\migrate.env',
    'infra\env\api.env',
    'infra\env\jobs.env',
    'infra\env\ingest.env',
    'infra\env\replay.env',
    'infra\env\collector.env',
    'services\rca-service\.env'
)
$created = @()
$unfinished = @()
foreach ($rel in $envFiles) {
    $file = Join-Path $root $rel
    if (-not (Test-Path $file)) {
        Copy-Item "$file.example" $file
        $created += $rel
    }
    if (Select-String -Path $file -Pattern '^[^#]*REPLACE_ME' -Quiet) { $unfinished += $rel }
}
if ($created) { Write-Host ('Created from their .example files: ' + ($created -join ', ')) }
if ($unfinished) {
    Write-Host ('Replace every REPLACE_ME in: ' + ($unfinished -join ', '))
    Write-Host 'The passwords in infra\env must match across files (BLYZK_OWNER_PASSWORD in db.env and migrate.env, BLYZK_API_PASSWORD in db.env and api.env,'
    Write-Host 'the broker password in mosquitto.env, MQTT_PASSWORD in ingest.env, REPLAY_BROKER_PASSWORD in replay.env and BUS_PASSWORD in services\rca-service\.env; JOBS_SIGNING_SECRET in jobs.env must equal the one in the web app''s .env.local).'
    Write-Host 'Generate a value with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
    Write-Host 'Then run this script again.'
    exit 1
}

docker compose up -d --build db mosquitto migrate rca-api ingest-mqtt rca-detect rca-jobs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:REPLAY_SPEED = "$Speed"
docker compose --profile replay up -d --build replay
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ''
Write-Host "Replay running at ${Speed}x. Follow it with: docker compose logs -f replay"
Write-Host 'Sign in for a session token, then call the API:'
Write-Host '  $body = ''{"email":"<admin email>","password":"<password>"}'''
Write-Host '  $token = (Invoke-RestMethod -Method Post -ContentType application/json -Body $body http://127.0.0.1:8080/v1/auth/sign-in).token'
Write-Host '  curl.exe -H "Authorization: Bearer $token" http://127.0.0.1:8080/v1/assets'
