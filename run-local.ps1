#Requires -Version 5.1
<#
.SYNOPSIS
    تشغيل بيئة Nexus Lead & Social Suite محلياً بدون Docker.

.DESCRIPTION
    يشغّل الخدمات الثلاث (FastAPI) + سيرفر الواجهة الأمامية الثابتة
    كعمليات مستقلة (detached) تعيش بعد إغلاق هذه النافذة.

    - يتخطى أي خدمة تعمل بالفعل على منفذها.
    - ينتظر جاهزيتها فعلياً عبر /health بدل انتظار زمني ثابت.
    - السجلات في مجلد logs\  (8001.out / 8001.err …).

.EXAMPLE
    .\run-local.ps1
    .\run-local.ps1 -NoInstall      # تخطّي تثبيت الحزم
    .\run-local.ps1 -NoPreview      # بدون سيرفر الواجهة
    .\run-local.ps1 -Restart        # إعادة تشغيل كل شيء من جديد
#>
param(
    [switch]$NoInstall,
    [switch]$NoPreview,
    [switch]$Restart,
    [int]$PreviewPort = 8080,
    [int]$ReadyTimeoutSec = 60,
    [string]$DatabaseUrl = ""
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }
$Root = $PSScriptRoot
if ($DatabaseUrl) {
    $env:DATABASE_URL = $DatabaseUrl
    Write-Host "   حالة الخدمات ستُحفظ في PostgreSQL (DATABASE_URL مُمرَّر للعمليات)" -ForegroundColor Cyan
}
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$LogDir = Join-Path $Root "logs"
New-Item -ItemType Directory -Force $LogDir | Out-Null

function Write-Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "   OK  $msg" -ForegroundColor Green }
function Write-Warn2($msg){ Write-Host "   !   $msg" -ForegroundColor Yellow }

function Test-Port($port) {
    return [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

# ---------------------------------------------------------------------------
if ($Restart) {
    Write-Step "إعادة تشغيل: إيقاف الخدمات الحالية"
    & (Join-Path $Root "stop-local.ps1") | Out-Host
}

Write-Step "تهيئة بيئة Python"
if (-not (Test-Path $VenvPython)) {
    Write-Host "   إنشاء .venv …"
    python -m venv (Join-Path $Root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "فشل إنشاء .venv — تأكد من تثبيت Python 3.11+" }
}

if (-not $NoInstall) {
    $reqs = @(
        "fastapi==0.110.0", "uvicorn[standard]==0.28.0", "pydantic==2.6.4",
        "pyotp==2.9.0", "celery==5.3.6", "redis==5.0.3", "pandas==2.2.1",
        "openpyxl==3.1.2", "packaging==24.0", "httpx==0.27.0",
        "websockets==12.0", "requests==2.31.0"
    )
    Write-Host "   تثبيت الحزم (قد يأخذ دقيقة) …"
    & $VenvPython -m pip install -q --disable-pip-version-check @reqs
    if ($LASTEXITCODE -ne 0) { throw "فشل تثبيت الحزم" }
}
Write-Ok $VenvPython

# ---------------------------------------------------------------------------
Write-Step "تشغيل الخدمات المصغّرة"
$services = @(
    @{ Name = "anti_ban_gateway";    Port = 8001; Path = "backend\services\anti_ban_gateway" },
    @{ Name = "scraping_queues";     Port = 8002; Path = "backend\services\scraping_queues" },
    @{ Name = "whatsapp_dispatcher"; Port = 8003; Path = "backend\services\whatsapp_dispatcher" },
    @{ Name = "backup_dr";           Port = 8004; Path = "backend\services\backup_dr" }
)

$started = @()
foreach ($svc in $services) {
    if (Test-Port $svc.Port) {
        Write-Warn2 "$($svc.Name) يعمل بالفعل على $($svc.Port) — تم تخطيه"
        continue
    }
    $workdir = Join-Path $Root $svc.Path
    Start-Process -FilePath $VenvPython `
        -ArgumentList "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "$($svc.Port)" `
        -WorkingDirectory $workdir -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $LogDir "$($svc.Port).out") `
        -RedirectStandardError  (Join-Path $LogDir "$($svc.Port).err") | Out-Null
    $started += $svc
    Write-Ok "$($svc.Name)  →  http://127.0.0.1:$($svc.Port)   (PID يُسجَّل في logs)"
}

# ---------------------------------------------------------------------------
if (-not $NoPreview) {
    Write-Step "تشغيل سيرفر الواجهة"
    if (Test-Port $PreviewPort) {
        Write-Warn2 "الواجهة تعمل بالفعل على $PreviewPort — تم تخطيها"
    } else {
        # Same-origin gateway: serves frontend/ and proxies /api + /ws to 8001-8004
        Start-Process -FilePath $VenvPython `
            -ArgumentList "-m", "uvicorn", "local_gateway:app", "--app-dir", "tools", "--host", "127.0.0.1", "--port", "$PreviewPort" `
            -WorkingDirectory $Root -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $LogDir "$PreviewPort.out") `
            -RedirectStandardError  (Join-Path $LogDir "$PreviewPort.err") | Out-Null
        Write-Ok "الواجهة      →  http://127.0.0.1:$PreviewPort/screens/index.html"
    }
}

# ---------------------------------------------------------------------------
Write-Step "انتظار الجاهزية (حتى $ReadyTimeoutSec ثانية)"
$targets = @(
    @{ Label = "anti-ban"; Url = "http://127.0.0.1:8001/health" },
    @{ Label = "scraping"; Url = "http://127.0.0.1:8002/health" },
    @{ Label = "whatsapp"; Url = "http://127.0.0.1:8003/health" },
    @{ Label = "backup";   Url = "http://127.0.0.1:8004/health" }
)
if (-not $NoPreview) {
    $targets += @{ Label = "frontend"; Url = "http://127.0.0.1:$PreviewPort/index.html" }
}

$pending = @{}
foreach ($t in $targets) { $pending[$t.Label] = $t.Url }

$sw = [Diagnostics.Stopwatch]::StartNew()
while ($pending.Count -gt 0 -and $sw.Elapsed.TotalSeconds -lt $ReadyTimeoutSec) {
    foreach ($label in @($pending.Keys)) {
        try {
            $null = Invoke-WebRequest $pending[$label] -UseBasicParsing -TimeoutSec 2
            Write-Ok ("{0,-10} جاهز بعد {1:N1}s" -f $label, $sw.Elapsed.TotalSeconds)
            $pending.Remove($label)
        } catch { }
    }
    if ($pending.Count -gt 0) { Start-Sleep -Milliseconds 400 }
}

if ($pending.Count -gt 0) {
    Write-Warn2 "لم تجهز: $($pending.Keys -join ', ') — راجع logs\"
    exit 1
}

# ---------------------------------------------------------------------------
Write-Step "جاهز"
Write-Host @"
   Swagger:
     http://127.0.0.1:8001/docs
     http://127.0.0.1:8002/docs
     http://127.0.0.1:8003/docs
     http://127.0.0.1:8004/docs

   فحص صحة شامل:
     .\.venv\Scripts\python.exe tools\smoke_test.py

   السجلات:      logs\
   لإيقاف كل شيء: .\stop-local.ps1
"@ -ForegroundColor Gray
