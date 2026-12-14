# Builds dist/OBS-Clicker-Setup.exe with PyInstaller.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File installer/build.ps1

$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

$lua = (Resolve-Path "src\obs-scene-cycle.lua").Path
$icon = (Resolve-Path "installer\icon.ico").Path
$version = (Resolve-Path "installer\version_info.txt").Path
$entry = "installer\setup_clicker.py"

python -m PyInstaller `
    --noconfirm `
    --onefile `
    --noconsole `
    --name "OBS-Clicker-Setup" `
    --icon "$icon" `
    --version-file "$version" `
    --add-data "$lua;." `
    --distpath "dist" `
    --workpath "build" `
    --specpath "build" `
    $entry

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed"
}

Write-Host "Built: dist\OBS-Clicker-Setup.exe"
