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
#   bash desktop/build-release-macos.sh --version 0.19.3 --rid osx-arm64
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
  -o "$PUBLISH_DIR"

if [[ "$SKIP_ENGINE" -eq 0 ]]; then
  mkdir -p "$PUBLISH_DIR/Resources/engine"
  cp -R "$ENGINE_DIR/." "$PUBLISH_DIR/Resources/engine/"
  chmod +x "$PUBLISH_DIR/Resources/engine/whisker-engine"
fi

TMP_BUILD_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_BUILD_DIR"' EXIT

# Velopack copies a custom plist verbatim, including the Finder version and icon.
PLIST="$TMP_BUILD_DIR/Info.plist"
cp "$SCRIPT_DIR/Info.plist" "$PLIST"
plutil -insert CFBundleShortVersionString -string "${VERSION%%[-+]*}" "$PLIST"
plutil -insert CFBundleVersion -string "${VERSION%%[-+]*}" "$PLIST"

# Generate a macOS .icns bundle from Assets/icon.png using built-in sips + iconutil.
ICON_PNG="$SCRIPT_DIR/Assets/icon.png"
ICNS_PATH="$TMP_BUILD_DIR/whisker-build.icns"
ICON_ARGS=()
if [[ -f "$ICON_PNG" ]] && command -v sips >/dev/null && command -v iconutil >/dev/null; then
  ICONSET_DIR="$TMP_BUILD_DIR/Whisker.iconset"
  mkdir -p "$ICONSET_DIR"
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "$ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
    dbl=$((sz * 2))
    sips -z "$dbl" "$dbl" "$ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"
  plutil -insert CFBundleIconFile -string "${ICNS_PATH##*/}" "$PLIST"
  ICON_ARGS=(--icon "$ICNS_PATH")
fi

mkdir -p "$RELEASE_DIR"
vpk pack \
  --packId Whisker \
  --packTitle "Whisker" \
  --packVersion "$VERSION" \
  --packDir "$PUBLISH_DIR" \
  --mainExe Whisker \
  --outputDir "$RELEASE_DIR" \
  --channel "$CHANNEL" \
  --delta BestSize \
  --plist "$PLIST" \
  ${ICON_ARGS[@]+"${ICON_ARGS[@]}"}

echo "[whisker] macOS release pack ready at $RELEASE_DIR"
