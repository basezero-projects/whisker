# Whisker desktop: Velopack release builder for Windows (win-x64).
#
# Produces a Velopack release pack (Setup.exe + nupkg + releases.win.json) under
# desktop/Releases/. Bundles the PyInstaller-built whisker-engine.exe alongside
# the .NET shell so the engine and shell install and auto-update together.
#
# Usage:
#   pwsh ./build-release.ps1                  # uses Whisker.Desktop.csproj <Version>
#   pwsh ./build-release.ps1 -Version 0.19.0  # explicit override
#   pwsh ./build-release.ps1 -Delta normal    # shell-only release, engine unchanged
#
# Prereqs:
#   - dotnet tool install --global vpk
#   - build/_pyinstaller-dist/whisker-engine.exe must exist. From the repo root:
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
    # Delta generation is OFF by default because it cannot survive an engine
    # rebuild. whisker-engine.exe is ~1.4 GB and vpk's zstd differ refuses it
    # outright ("file is too large for delta compression"), which fails the
    # whole pack, not just the delta. It only ever worked for 0.17.0 to 0.17.2
    # because those were shell-only releases where the engine bytes were
    # identical and there was nothing to diff.
    #
    # Pass -Delta normal for a shell-only release (engine binary untouched since
    # the previous version) to get the ~0.1 MB delta instead of a 1.4 GB full
    # download. If the engine changed, leave this alone.
    [ValidateSet("none", "normal", "best")]
    [string]$Delta = "none"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Resolve-Path "$PSScriptRoot/.."
$csprojPath = "$PSScriptRoot/Whisker.Desktop.csproj"
$enginePath = "$repoRoot/build/_pyinstaller-dist/whisker-engine.exe"

# Resolve version from csproj if not passed
if (-not $Version) {
    [xml]$csproj = Get-Content $csprojPath
    $Version = $csproj.Project.PropertyGroup.Version | Select-Object -First 1
    if (-not $Version) { throw "Could not read <Version> from $csprojPath" }
}

Write-Host "[whisker] building $Version ($Channel)" -ForegroundColor Cyan

# 1. Verify engine binary exists
if (-not $SkipEngine) {
    if (-not (Test-Path $enginePath)) {
        throw "Engine binary missing at $enginePath. Run PyInstaller first or pass -SkipEngine for shell-only test packs."
    }
    $engineSize = [math]::Round((Get-Item $enginePath).Length / 1MB, 1)
    Write-Host "[whisker] engine binary: $engineSize MB" -ForegroundColor DarkGray
}

# 2. Clean publish dir + .NET publish
if (Test-Path $PublishDir) { Remove-Item -Recurse -Force $PublishDir }
Write-Host "[whisker] dotnet publish -> $PublishDir" -ForegroundColor Cyan
dotnet publish $csprojPath `
    -c Release `
    -r win-x64 `
    --self-contained true `
    -p:PublishSingleFile=false `
    -p:Version=$Version `
    -o $PublishDir
if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }

# 3. Drop the engine binary into the publish dir under Resources/engine/
if (-not $SkipEngine) {
    $engineTargetDir = Join-Path $PublishDir "Resources/engine"
    New-Item -ItemType Directory -Force -Path $engineTargetDir | Out-Null
    Copy-Item $enginePath $engineTargetDir
    Write-Host "[whisker] copied engine into $engineTargetDir" -ForegroundColor DarkGray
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
Write-Host "[whisker] upload Setup.exe + RELEASES + *.nupkg to GitHub releases tag v$Version" -ForegroundColor Green
