#!/usr/bin/env bash
# Whisker desktop: Velopack release builder for macOS (Apple Silicon osx-arm64).
#
# Produces a Velopack macOS release pack (.pkg, -Portable.zip, .nupkg, and
# releases.osx.json) under desktop/Releases/. Bundles the PyInstaller --onedir
# whisker-engine directory alongside the .NET shell so engine and shell
# auto-update together through GitHub Releases.
#
# Usage:
#   bash desktop/build-release-macos.sh
#   bash desktop/build-release-macos.sh --prepare-only  # stage the app for signing
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CSPROJ="$SCRIPT_DIR/Whisker.Desktop.csproj"
ENGINE_DIR="$REPO_ROOT/build/_pyinstaller-dist/whisker-engine"
ENGINE_BIN="$ENGINE_DIR/whisker-engine"
RELEASE_DIR="$SCRIPT_DIR/Releases"
PUBLISH_DIR="$SCRIPT_DIR/publish-macos"
RID="osx-arm64"
CHANNEL="osx"
VERSION=""
SKIP_ENGINE=0
PREPARE_ONLY=0
APP_DIR="$PUBLISH_DIR/Whisker.app"
RESOURCES="$APP_DIR/Contents/Resources"

require_arg() {
  if [[ $# -lt 2 ]]; then
    echo "Missing value for $1" >&2
    exit 1
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --version) require_arg "$@"; VERSION="$2"; shift 2 ;;
    --rid) require_arg "$@"; RID="$2"; shift 2 ;;
    --channel) require_arg "$@"; CHANNEL="$2"; shift 2 ;;
    --output-dir) require_arg "$@"; RELEASE_DIR="$2"; shift 2 ;;
    --prepare-only) PREPARE_ONLY=1; shift ;;
    --skip-engine) SKIP_ENGINE=1; shift ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "$VERSION" ]]; then
  VERSION="$(sed -n 's:.*<Version>\(.*\)</Version>.*:\1:p' "$CSPROJ" | head -n 1 | tr -d '[:space:]')"
  if [[ -z "$VERSION" ]]; then
    echo "Could not read <Version> from $CSPROJ" >&2
    exit 1
  fi
fi

echo "[whisker] building macOS $VERSION ($RID / $CHANNEL)"

if [[ "$SKIP_ENGINE" -eq 0 ]]; then
  if [[ ! -f "$ENGINE_BIN" ]]; then
    echo "Engine binary missing at $ENGINE_BIN. Run PyInstaller first." >&2
    exit 1
  fi
  chmod +x "$ENGINE_BIN"
  "$ENGINE_BIN" --help >/dev/null
  echo "[whisker] engine bundle: $(du -sh "$ENGINE_DIR" | cut -f1)"
fi

rm -rf "$PUBLISH_DIR"
dotnet publish "$CSPROJ" \
  -c Release \
  -r "$RID" \
  --self-contained true \
  -p:PublishSingleFile=false \
  -p:DebugType=None \
  -p:DebugSymbols=false \
  -p:Version="$VERSION" \
  -o "$APP_DIR/Contents/MacOS"

# Keep Python package data out of the directory macOS validates as nested code.
mkdir -p "$RESOURCES"

if [[ "$SKIP_ENGINE" -eq 0 ]]; then
  mkdir -p "$RESOURCES/engine"
  cp -R "$ENGINE_DIR/." "$RESOURCES/engine/"
  chmod +x "$RESOURCES/engine/whisker-engine"
fi

TMP_BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_BUILD_DIR"' EXIT

PLIST="$APP_DIR/Contents/Info.plist"
cp "$SCRIPT_DIR/Info.plist" "$PLIST"
plutil -insert CFBundleShortVersionString -string "${VERSION%%[-+]*}" "$PLIST"
plutil -insert CFBundleVersion -string "${VERSION%%[-+]*}" "$PLIST"

ICONSET_DIR="$TMP_BUILD_DIR/Whisker.iconset"
ICNS_PATH="$RESOURCES/Whisker.icns"
mkdir -p "$ICONSET_DIR"
swift "$SCRIPT_DIR/build-icon-macos.swift" "$REPO_ROOT/frontend/public/favicon.svg" "$ICONSET_DIR"
iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"
plutil -insert CFBundleIconFile -string "${ICNS_PATH##*/}" "$PLIST"

plutil -lint "$PLIST"
if [[ "$PREPARE_ONLY" -eq 1 ]]; then
  echo "[whisker] staged $APP_DIR for signing"
  exit 0
fi

mkdir -p "$RELEASE_DIR"
vpk pack \
  --packId Whisker \
  --packTitle "Whisker" \
  --packVersion "$VERSION" \
  --packDir "$APP_DIR" \
  --mainExe Whisker \
  --outputDir "$RELEASE_DIR" \
  --channel "$CHANNEL" \
  --delta BestSize

echo "[whisker] macOS release pack ready at $RELEASE_DIR"
