<#
.SYNOPSIS
    Packages hal-9000-system into a clean copy-anywhere portable folder (and optional .zip).
#>
param(
    [string]$OutDir = "dist\HAL-9000-Portable",
    [switch]$Zip
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "[1/4] Building UI bundle..."
Push-Location "$Root\src\ui"
npm.cmd run build
Pop-Location

$Dest = Join-Path $Root $OutDir
if (Test-Path $Dest) { Remove-Item $Dest -Recurse -Force }
New-Item -ItemType Directory -Path $Dest -Force | Out-Null

Write-Host "[2/4] Copying portable HAL 9000 runtime, models, config, and data..."
$Items = @("HAL.bat", "README.md", "pyproject.toml", "config", "models", "assets", "scripts", "specs", "src\hal_core", "src\ui\dist")
foreach ($item in $Items) {
    $srcPath = Join-Path $Root $item
    if (Test-Path $srcPath) {
        $dstPath = Join-Path $Dest $item
        New-Item -ItemType Directory -Path (Split-Path -Parent $dstPath) -Force | Out-Null
        Copy-Item $srcPath $dstPath -Recurse -Force
    }
}

# Copy portable .venv if present
if (Test-Path "$Root\.venv") {
    Write-Host "[3/4] Copying self-contained .venv..."
    Copy-Item "$Root\.venv" "$Dest\.venv" -Recurse -Force
}

New-Item -ItemType Directory -Path "$Dest\data\logs" -Force | Out-Null
New-Item -ItemType Directory -Path "$Dest\bin" -Force | Out-Null

if ($Zip) {
    $ZipPath = "$Dest.zip"
    if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
    Write-Host "[4/4] Creating portable archive $ZipPath..."
    Compress-Archive -Path "$Dest\*" -DestinationPath $ZipPath -Force
    Write-Host "Portable archive ready: $ZipPath"
} else {
    Write-Host "[4/4] Portable folder ready: $Dest"
}
