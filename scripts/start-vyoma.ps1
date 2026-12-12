# Start VYOMA on the host laptop (Laptop 1).
#   .\scripts\start-vyoma.ps1          -> dev mode: FastAPI :8000 + Vite :3000 (proxy)
#   .\scripts\start-vyoma.ps1 -Prod    -> builds frontend, FastAPI serves everything on :3000  (RECOMMENDED for the
#                                         two-laptop demo: one process, real client IPs reach the private-network guard)
#   -Online         also check CelesTrak reachability and clock skew in preflight
#   -SkipPreflight  start even if preflight reports a failure (not recommended)
param([switch]$Prod, [switch]$Online, [switch]$SkipPreflight)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv")) { python -m venv .venv; .\.venv\Scripts\python -m pip install -r backend\requirements.txt }
if (-not (Test-Path "frontend\node_modules")) { Push-Location frontend; npm install; Pop-Location }

# LAN address = IPv4 of the adapter that owns the default route (Wi-Fi or Ethernet), never a virtual adapter.
$ip = (Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } |
       Select-Object -First 1).IPv4Address.IPAddress
if (-not $ip) { $ip = "localhost"; Write-Warning "No LAN adapter with a default gateway found - other laptops cannot connect." }
$profile = (Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -First 1).NetworkCategory
if ($profile -and $profile -ne 'Private') { Write-Warning "Network profile is '$profile'. Set it to Private, or the firewall may block Laptop 2." }
if (-not (Get-NetFirewallRule -DisplayName "VYOMA 3000" -ErrorAction SilentlyContinue)) {
    Write-Host "Firewall: allow Laptop 2 once (admin PowerShell):"
    Write-Host '  New-NetFirewallRule -DisplayName "VYOMA 3000" -Direction Inbound -Protocol TCP -LocalPort 3000 -Profile Private -Action Allow'
}
$envFile = Join-Path $Root ".env"
if (-not (Test-Path $envFile) -or -not (Select-String -Path $envFile -Pattern '^VYOMA_OPERATOR_TOKEN=(?!change-me\s*$).+' -Quiet)) {
    Write-Warning "Operator token is the default 'change-me'. Set VYOMA_OPERATOR_TOKEN in .env before a public demo."
}

if ($Prod) { Push-Location frontend; npm run build; Pop-Location }

# Preflight (Phase 10 step 6): stop before starting if anything would break the demo.
$pf = @("scripts\preflight.py")
if ($Prod) { $pf += "--prod" }
if ($Online) { $pf += "--online" }
.\.venv\Scripts\python @pf
if ($LASTEXITCODE -ne 0 -and -not $SkipPreflight) { Write-Error "Preflight failed - fix the FAIL lines above (or pass -SkipPreflight)."; exit 1 }

if ($Prod) {
    $port = 3000
    $env:VYOMA_CORS_ORIGINS = "http://${ip}:3000"
    Write-Host "`nVYOMA  http://${ip}:$port/   simulator: /simulator   ground station: /ground-station`n"
    .\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port $port
} else {
    $api = Start-Process -PassThru -NoNewWindow .\.venv\Scripts\python -ArgumentList "-m","uvicorn","app.main:app","--app-dir","backend","--host","127.0.0.1","--port","8000"
    try {
        Start-Sleep -Seconds 2
        .\.venv\Scripts\python scripts\check-readiness.py --base http://127.0.0.1:8000
        Write-Host "`nHomepage:       http://${ip}:3000/"
        Write-Host "Space Simulator: http://${ip}:3000/simulator"
        Write-Host "Ground Station:  http://${ip}:3000/ground-station"
        Write-Host "API:             http://${ip}:3000/api`n"
        Push-Location frontend; npm run dev; Pop-Location
    } finally { Stop-Process -Id $api.Id -ErrorAction SilentlyContinue }
}
