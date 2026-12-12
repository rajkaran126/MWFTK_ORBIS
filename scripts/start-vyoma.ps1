# Start VYOMA on the host laptop (Laptop 1).
#   .\scripts\start-vyoma.ps1          -> dev mode: FastAPI :8000 + Vite :3000 (proxy)
#   .\scripts\start-vyoma.ps1 -Prod    -> builds frontend, FastAPI serves everything on :3000
param([switch]$Prod)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not (Test-Path ".venv")) { python -m venv .venv; .\.venv\Scripts\python -m pip install -r backend\requirements.txt }
if (-not (Test-Path "frontend\node_modules")) { Push-Location frontend; npm install; Pop-Location }

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.PrefixOrigin -in 'Dhcp','Manual' -and $_.IPAddress -notlike '169.*' } | Select-Object -First 1).IPAddress
if (-not $ip) { $ip = "localhost" }

if ($Prod) {
    Push-Location frontend; npm run build; Pop-Location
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
