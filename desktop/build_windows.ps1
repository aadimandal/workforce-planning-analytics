# Build the Windows desktop app (run on Windows 10/11 x64).
#
#   powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
#
# Output (in dist\desktop):
#   Sogility Staffing Planner\                       portable app folder
#   Sogility-Staffing-Planner-<VERSION>-Windows-x64.zip
#   Sogility-Staffing-Planner-<VERSION>-Setup.exe       (only if Inno Setup 6 is installed)
param(
    # Command used to create the virtual environment. Default: Python 3.12 via the py launcher.
    [string]$Python = "py -3.12"
)
$ErrorActionPreference = "Stop"
$Desktop = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = Split-Path -Parent $Desktop
Set-Location $Root

$AppName = "Sogility Staffing Planner"
$Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim()
$Venv = Join-Path $Root ".venv"
$Py = Join-Path $Venv "Scripts\python.exe"

if (-not (Test-Path $Py)) {
    Write-Host "==> Creating $Venv"
    $parts = $Python -split " "
    & $parts[0] @($parts[1..($parts.Length)] | Where-Object { $_ }) -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment with '$Python'" }
}
Write-Host "==> Installing dependencies"
& $Py -m pip install --quiet --upgrade pip
& $Py -m pip install --quiet -r requirements.txt -r desktop\requirements-desktop.txt
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

Write-Host "==> Building $AppName $Version"
& $Py desktop\make_icons.py
$env:PYTHONDONTWRITEBYTECODE = "1"
& $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath "$Root\dist\desktop" --workpath "$Root\build\desktop" desktop\sogility_desktop.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$AppDir = Join-Path $Root "dist\desktop\$AppName"
$Zip = Join-Path $Root "dist\desktop\Sogility-Staffing-Planner-$Version-Windows-x64.zip"
if (Test-Path $Zip) { Remove-Item $Zip }
Compress-Archive -Path $AppDir -DestinationPath $Zip
Write-Host "Portable app: $AppDir"
Write-Host "Portable zip: $Zip"

$Iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($Iscc) {
    & $Iscc "/DAppVersion=$Version" "/DSourceDir=$AppDir" "/DOutputDir=$Root\dist\desktop" desktop\windows_installer.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
    Write-Host "Installer:    $Root\dist\desktop\Sogility-Staffing-Planner-$Version-Setup.exe"
} else {
    Write-Host "Inno Setup 6 not found - skipped Setup.exe (install from https://jrsoftware.org/isinfo.php)."
}
