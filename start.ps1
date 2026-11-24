# Starts the Workforce Planning app with one command (Windows PowerShell):
#   .\start.ps1            or double-click "Start Planner.bat"
# First run sets everything up (a few minutes). Later runs start in seconds.
# Close this window or press Ctrl+C to stop the app.

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$Port = 8000

function Say($text) { Write-Host "  $text" -ForegroundColor Cyan }
function Fail($text) { Write-Host "`n  $text`n" -ForegroundColor Red; Read-Host "  Press Enter to close"; exit 1 }

# Pick up programs installed since this window opened (Node, Ollama, Python).
$env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")

Write-Host "`n  Workforce Planning`n" -ForegroundColor White

# 1. Python environment -------------------------------------------------------------
$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Say "First run: creating the Python environment..."
    $candidates = @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "C:\Python312\python.exe", "C:\Python313\python.exe"
    ) | Where-Object { Test-Path $_ }
    if (-not $candidates) { Fail "Python 3.12 or 3.13 is needed. Install it from python.org/downloads/windows, then run this again." }
    & $candidates[0] -m venv .venv
    if ($LASTEXITCODE -ne 0) { Fail "Could not create the Python environment." }
}
$stamp = Join-Path $PSScriptRoot ".venv\.requirements-installed"
$reqTime = @((Get-Item requirements.txt).LastWriteTime, (Get-Item backend\requirements.txt).LastWriteTime) | Sort-Object | Select-Object -Last 1
if (-not (Test-Path $stamp) -or (Get-Item $stamp).LastWriteTime -lt $reqTime) {
    Say "Installing Python packages (first run takes a few minutes)..."
    & $Python -m pip install --disable-pip-version-check -q -r requirements.txt -r backend\requirements.txt
    if ($LASTEXITCODE -ne 0) { Fail "Installing Python packages failed. Scroll up for the reason." }
    New-Item -ItemType File -Force $stamp | Out-Null
}

# 2. Website (React) build -----------------------------------------------------------
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
$index = Join-Path $PSScriptRoot "frontend\dist\index.html"
$newest = Get-ChildItem frontend\src, frontend\index.html, frontend\package.json -Recurse -File | Sort-Object LastWriteTime | Select-Object -Last 1
$needsBuild = -not (Test-Path $index) -or (Get-Item $index).LastWriteTime -lt $newest.LastWriteTime
if ($needsBuild) {
    if (-not $npm) { Fail "Node.js is needed to build the website. Install the LTS version from nodejs.org, then run this again." }
    Push-Location frontend
    try {
        if (-not (Test-Path node_modules)) {
            Say "Installing website packages..."
            & npm.cmd install --no-fund --no-audit
            if ($LASTEXITCODE -ne 0) { Fail "npm install failed. Scroll up for the reason." }
        }
        Say "Building the website..."
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { Fail "The website build failed. Scroll up for the reason." }
    } finally { Pop-Location }
}

# 3. AI model (optional) ------------------------------------------------------------
if (Test-Path .env) {
    if ((Get-Content .env -Raw) -match "(?m)^\s*WPA_CHAT_PROVIDER\s*=\s*ollama") {
        $ollama = Get-Command ollama -ErrorAction SilentlyContinue
        if (-not $ollama) { $ollama = Get-Item "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" -ErrorAction SilentlyContinue }
        if ($ollama) {
            try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:11434 | Out-Null }
            catch { Say "Starting Ollama..."; Start-Process -WindowStyle Hidden $ollama.Source "serve"; Start-Sleep 3 }
        } else { Say "Ollama is not installed, so the chat uses its built-in question rules." }
    }
} else { Say "No .env file, so the chat uses its built-in question rules. (Copy .env.example to .env to use Ollama.)" }

# 4. Start the app and open the browser ---------------------------------------------
$busy = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($busy) { Fail "Port $Port is already in use. Close the other terminal running the backend, then run this again." }

$open = "for (`$i = 0; `$i -lt 120; `$i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:$Port/api/health | Out-Null; Start-Process http://localhost:$Port; break } catch { Start-Sleep 1 } }"
$encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($open))
Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoProfile", "-EncodedCommand", $encoded

Write-Host ""
Say "The app opens at http://localhost:$Port"
Say "Keep this window open while you use it. Press Ctrl+C or close the window to stop."
Write-Host ""
& $Python -m uvicorn backend.main:app --host 127.0.0.1 --port $Port
