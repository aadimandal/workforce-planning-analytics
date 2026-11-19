# Run the Streamlit app in your browser (Windows).
#
#   powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1 --server.port 8600
#
# First run creates .venv (Python 3.12 via the py launcher) and installs requirements.txt.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root
$Py = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $Py)) {
    Write-Host "==> Creating .venv and installing requirements (first run only)"
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 not found. Install it from python.org (tick 'Add to PATH')." }
    & $Py -m pip install --quiet --upgrade pip
    & $Py -m pip install --quiet -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "pip install failed" }
}

$env:PYTHONDONTWRITEBYTECODE = "1"
$env:PYTHONPATH = "src;app"
& $Py -B -m streamlit run app/sogility_stage2_v2.py `
    --server.address 127.0.0.1 --server.port 8502 --server.headless true `
    --browser.gatherUsageStats false @args
