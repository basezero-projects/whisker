# Whisker desktop: Velopack release builder for Windows (win-x64).
#
# Produces a Velopack release pack (Setup.exe + nupkg + releases.win.json +
# assets.win.json) under desktop/Releases/. Bundles the PyInstaller --onedir
# whisker-engine directory alongside the .NET shell so the engine and shell
# install and auto-update together.
#
# Usage:
#   pwsh ./build-release.ps1                  # uses Whisker.Desktop.csproj <Version>
#   pwsh ./build-release.ps1 -Version 0.19.3  # explicit override
#   pwsh ./build-release.ps1 -Delta None      # disable delta generation
#
# Prereqs:
#   - dotnet tool install --global vpk --version 0.0.1298
#   - build/_pyinstaller-dist/whisker-engine/whisker-engine.exe must exist. From repo root:
#       backend/.venv/Scripts/python.exe -m PyInstaller --noconfirm `
#           --distpath build/_pyinstaller-dist --workpath build/_pyinstaller-work `
#           build/whisker-engine.spec
#     --distpath is required; without it PyInstaller writes to ./dist and the
#     engine check below fails. Needs frontend/dist built first.

[CmdletBinding()]
param(
    [string]$Version = $null,
    # Velopack's default Windows channel is "win" (produces releases.win.json),
    # which lets Windows and macOS ("osx") share one GitHub Release cleanly.
    [string]$Channel = "win",
    [string]$ReleaseDir = "$PSScriptRoot/Releases",
    [string]$PublishDir = "$PSScriptRoot/publish",
    [switch]$SkipEngine,
    # With PyInstaller --onedir, individual files stay small so Velopack's zstd
    # delta differ works cleanly across engine rebuilds.
    [ValidateSet("None", "BestSpeed", "BestSize")]
    [string]$Delta = "BestSize"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Resolve-Path "$PSScriptRoot/.."
$csprojPath = "$PSScriptRoot/Whisker.Desktop.csproj"
$engineDir = "$repoRoot/build/_pyinstaller-dist/whisker-engine"
$engineExe = Join-Path $engineDir "whisker-engine.exe"

# Resolve version from csproj if not passed
if (-not $Version) {
    [xml]$csproj = Get-Content $csprojPath
    $Version = $csproj.Project.PropertyGroup.Version | Select-Object -First 1
    if (-not $Version) { throw "Could not read <Version> from $csprojPath" }
}

Write-Host "[whisker] building $Version ($Channel)" -ForegroundColor Cyan

# 1. Verify engine --onedir bundle exists
if (-not $SkipEngine) {
    if (-not (Test-Path $engineExe)) {
        throw "Engine binary missing at $engineExe. Run PyInstaller first or pass -SkipEngine for shell-only test packs."
    }
    $totalBytes = (Get-ChildItem -Path $engineDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
    $engineSize = [math]::Round($totalBytes / 1MB, 1)
    Write-Host "[whisker] engine bundle: $engineSize MB ($engineDir)" -ForegroundColor DarkGray
}

# 2. Clean publish dir + .NET publish
if (Test-Path $PublishDir) { Remove-Item -Recurse -Force $PublishDir }
Write-Host "[whisker] dotnet publish -> $PublishDir" -ForegroundColor Cyan
dotnet publish $csprojPath `
    -c Release `
    -r win-x64 `
    --self-contained true `
    -p:PublishSingleFile=false `
    -p:DebugType=None `
    -p:DebugSymbols=false `
    -p:Version=$Version `
    -o $PublishDir
if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }

# 3. Copy the entire engine --onedir bundle into Resources/engine/ (preserving _internal/)
if (-not $SkipEngine) {
    $engineTargetDir = Join-Path $PublishDir "Resources/engine"
    New-Item -ItemType Directory -Force -Path $engineTargetDir | Out-Null
    Copy-Item -Path (Join-Path $engineDir "*") -Destination $engineTargetDir -Recurse -Force
    Write-Host "[whisker] copied engine bundle into $engineTargetDir" -ForegroundColor DarkGray
}

# 4. vpk pack
if (-not (Test-Path $ReleaseDir)) { New-Item -ItemType Directory -Path $ReleaseDir | Out-Null }
Write-Host "[whisker] vpk pack -> $ReleaseDir" -ForegroundColor Cyan

$vpkArgs = @(
    "pack",
    "--packId", "Whisker",
    "--packVersion", $Version,
    "--packDir", $PublishDir,
    "--mainExe", "Whisker.exe",
    "--outputDir", $ReleaseDir,
    "--channel", $Channel,
    "--delta", $Delta
)
$iconPath = Join-Path $PSScriptRoot "Assets/icon.ico"
if (Test-Path $iconPath) {
    $vpkArgs += @("--icon", $iconPath)
}

# Optional: pass -SignParams via $env:VELOPACK_SIGN_PARAMS for Azure Trusted Signing
if ($env:VELOPACK_SIGN_PARAMS) {
    $vpkArgs += @("--signParams", $env:VELOPACK_SIGN_PARAMS)
    Write-Host "[whisker] signing enabled (VELOPACK_SIGN_PARAMS set)" -ForegroundColor Green
} else {
    Write-Host "[whisker] WARNING: building unsigned. Set VELOPACK_SIGN_PARAMS to sign." -ForegroundColor Yellow
}

vpk @vpkArgs
if ($LASTEXITCODE -ne 0) { throw "vpk pack failed" }

Write-Host "[whisker] release pack ready at $ReleaseDir" -ForegroundColor Green
Write-Host "[whisker] upload Setup.exe + releases.win.json + assets.win.json + *.nupkg to GitHub releases tag v$Version" -ForegroundColor Green
