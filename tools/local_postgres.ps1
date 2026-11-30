#requires -Version 5.1
<#
  Local PostgreSQL helper for development/verification (no Docker, no admin).
  Uses portable PostgreSQL binaries and a data directory you choose.

  Examples:
    .\tools\local_postgres.ps1 -PgBin C:\Temp\pg16\pgsql\bin -Action start
    .\tools\local_postgres.ps1 -PgBin C:\Temp\pg16\pgsql\bin -Action stop
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$PgBin,
    [ValidateSet('start', 'stop', 'status')][string]$Action = 'start',
    [string]$DataDir = 'C:\Users\w\AppData\Local\Temp\opencode\pg16\data',
    [int]$Port = 55432
)

$ErrorActionPreference = 'Stop'
$initdb = Join-Path $PgBin 'initdb.exe'
$pgctl = Join-Path $PgBin 'pg_ctl.exe'
$psql = Join-Path $PgBin 'psql.exe'
foreach ($exe in @($initdb, $pgctl, $psql)) {
    if (-not (Test-Path $exe)) { throw "Missing binary: $exe" }
}

if ($Action -eq 'status') {
    & $pgctl -D $DataDir status
    return
}

if ($Action -eq 'stop') {
    & $pgctl -D $DataDir -m fast stop
    return
}

if (-not (Test-Path (Join-Path $DataDir 'PG_VERSION'))) {
    New-Item -ItemType Directory -Force $DataDir | Out-Null
    & $initdb -D $DataDir -U postgres --auth=trust --encoding=UTF8 --no-instructions
    if ($LASTEXITCODE -ne 0) { throw 'initdb failed' }
}

# Start-Process (not pg_ctl start) keeps the server alive after this script exits.
$postgres = Join-Path $PgBin 'postgres.exe'
$listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    Start-Process -FilePath $postgres `
        -ArgumentList '-D', $DataDir, '-p', "$Port", '-h', '127.0.0.1' `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $DataDir 'server.out') `
        -RedirectStandardError (Join-Path $DataDir 'server.err') | Out-Null
    for ($i = 0; $i -lt 40; $i++) {
        if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { break }
        Start-Sleep -Milliseconds 250
    }
}
if (-not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) {
    throw "PostgreSQL did not listen on :$Port - see $DataDir\server.err"
}

$root = Split-Path -Parent $PSScriptRoot
$db = 'nexus_lead_suite'
$exists = (& $psql -h 127.0.0.1 -p $Port -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$db'" 2>$null | Out-String).Trim()
if ($exists -ne '1') {
    & $psql -h 127.0.0.1 -p $Port -U postgres -c "CREATE DATABASE $db" | Out-Null
}
& $psql -h 127.0.0.1 -p $Port -U postgres -d $db -v ON_ERROR_STOP=1 -f (Join-Path $root 'database\init_db.sql') | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'init_db.sql failed' }

Write-Host "PostgreSQL ready: postgresql://postgres@127.0.0.1:$Port/$db" -ForegroundColor Green
& $psql -h 127.0.0.1 -p $Port -U postgres -d $db -tAc "SELECT count(*) FROM nexus_service_state"
