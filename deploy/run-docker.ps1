#requires -Version 5.1
<#
  Nexus Lead & Social Suite - Docker launcher for Windows (ASCII only).

  Examples:
    .\deploy\run-docker.ps1
    .\deploy\run-docker.ps1 -Dev
    .\deploy\run-docker.ps1 -Down
    .\deploy\run-docker.ps1 -Dev -Restart -VerboseOutput
#>
[CmdletBinding()]
param(
    [switch]$Dev,
    [switch]$Down,
    [switch]$Purge,
    [switch]$Restart,
    [switch]$NoSmoke
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$docker = Get-Command docker -ErrorAction SilentlyContinue
if (-not $docker) {
    Write-Error "Docker is not installed. Install Docker Desktop (WSL2), start it, then re-run this script."
}

$ver = & docker compose version 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker Compose plugin is missing: $ver"
}
Write-Host "Docker: $(& docker --version)" -ForegroundColor Cyan
Write-Host "Compose: $ver" -ForegroundColor Cyan

$envFile = Join-Path $root '.env'
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $root '.env.example') $envFile
    Write-Host "Created .env from .env.example (edit it before production use)." -ForegroundColor Yellow
}

$compose = @('--env-file', '.env', '-f', 'deploy/docker-compose.yml')
if ($Dev) {
    $compose += @('-f', 'deploy/docker-compose.dev.yml')
    Write-Host "Dev overlay: publishing :8001-:8004 and :8080 for smoke_test.py" -ForegroundColor Yellow
}

if ($Down -or $Restart) {
    Write-Host 'Stopping stack...' -ForegroundColor Yellow
    if ($Purge) { & docker compose @compose down -v } else { & docker compose @compose down }
    if ($LASTEXITCODE -ne 0) { Write-Error 'docker compose down failed' }
    if ($Down) { return }
}

Write-Host 'Building and starting stack...' -ForegroundColor Yellow
& docker compose @compose up -d --build
if ($LASTEXITCODE -ne 0) {
    Write-Error "docker compose up failed. If local services still hold :8001-:8004/:8080, run .\stop-local.ps1 first. Details: docker compose $($compose -join ' ') logs"
}

$httpPort = '80'
foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*NGINX_HTTP_PORT\s*=\s*(\d+)') { $httpPort = $Matches[1] }
}

$ready = $false
for ($i = 1; $i -le 40; $i++) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -Uri "http://localhost:$httpPort/health" -TimeoutSec 3
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch { Start-Sleep -Seconds 2 }
}
if (-not $ready) {
    Write-Error "Gateway did not become healthy. Check: docker compose $($compose -join ' ') logs"
}

Write-Host "Gateway ready: http://localhost:$httpPort/" -ForegroundColor Green
Write-Host 'Swagger: /docs/task1/ .. /docs/task4/' -ForegroundColor Green

if ($Dev -and -not $NoSmoke) {
    $py = Join-Path $root '.venv\Scripts\python.exe'
    if (-not (Test-Path $py)) { $py = 'python' }
    Write-Host 'Running smoke test through published ports...' -ForegroundColor Yellow
    & $py 'tools\smoke_test.py'
    if ($LASTEXITCODE -ne 0) { Write-Error 'smoke test failed' }
} elseif (-not $Dev) {
    Write-Host 'Tip: use -Dev to publish service ports and run the 15-check smoke test.' -ForegroundColor Yellow
}
