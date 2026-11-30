#Requires -Version 5.1
<#
.SYNOPSIS
    إيقاف كل خدمات Nexus Lead & Social Suite المحلية.

.DESCRIPTION
    يوقف أي عملية تستمع على المنافذ 8001 / 8002 / 8003 / 8004 / 8080.
#>
param([int[]]$Ports = @(8001, 8002, 8003, 8004, 8080))

try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$stopped = 0
foreach ($port in $Ports) {
    $conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        try {
            $p = Get-Process -Id $c.OwningProcess -ErrorAction Stop
            Stop-Process -Id $c.OwningProcess -Force
            Write-Host "  أُوقفت $($p.ProcessName) (PID $($c.OwningProcess)) على المنفذ $port" -ForegroundColor Yellow
            $stopped++
        } catch {
            Write-Host "  تعذّر إيقاف العملية على المنفذ $port" -ForegroundColor Red
        }
    }
}

if ($stopped -eq 0) {
    Write-Host "لا توجد خدمات تعمل على المنافذ: $($Ports -join ', ')" -ForegroundColor Gray
} else {
    Write-Host "`nتم إيقاف $stopped عملية." -ForegroundColor Green
}
