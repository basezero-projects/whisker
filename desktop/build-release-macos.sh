#!/usr/bin/env bash
# Whisker desktop: Velopack release builder for macOS (Apple Silicon osx-arm64).
#
# Produces a Velopack macOS release pack (.pkg, -Portable.zip, .nupkg, and
# releases.osx.json) under desktop/Releases/. Bundles the PyInstaller-built
# whisker-engine binary alongside the .NET shell so engine and shell auto-update
# together through GitHub Releases.
#
# Usage:
#   bash desktop/build-release-macos.sh
#   bash desktop/build-release-macos.sh --version 0.19.0 --rid osx-arm64
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
CSPROJ="$SCRIPT_DIR/Whisker.Desktop.csproj"
ENGINE_BIN="$REPO_ROOT/build/_pyinstaller-dist/whisker-engine"
RELEASE_DIR="$SCRIPT_DIR/Releases"
PUBLISH_DIR="$SCRIPT_DIR/publish-macos"
RID="osx-arm64"
CHANNEL="osx"
VERSION=""
SKIP_ENGINE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --version) VERSION="$2"; shift 2 ;;
    --rid) RID="$2"; shift 2 ;;
    --channel) CHANNEL="$2"; shift 2 ;;
    --output-dir) RELEASE_DIR="$2"; shift 2 ;;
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
  echo "[whisker] engine binary: $(du -h "$ENGINE_BIN" | cut -f1)"
fi

rm -rf "$PUBLISH_DIR"
dotnet publish "$CSPROJ" \
  -c Release \
  -r "$RID" \
  --self-contained true \
  -p:PublishSingleFile=false \
  -p:Version="$VERSION" \
  -o "$PUBLISH_DIR"

if [[ "$SKIP_ENGINE" -eq 0 ]]; then
  mkdir -p "$PUBLISH_DIR/Resources/engine"
  cp "$ENGINE_BIN" "$PUBLISH_DIR/Resources/engine/whisker-engine"
  chmod +x "$PUBLISH_DIR/Resources/engine/whisker-engine"
fi

# Generate a macOS .icns bundle from Assets/icon.png using built-in sips + iconutil.
ICON_PNG="$SCRIPT_DIR/Assets/icon.png"
ICNS_PATH="$PUBLISH_DIR/../whisker-build.icns"
ICON_ARGS=()
if [[ -f "$ICON_PNG" ]] && command -v sips >/dev/null && command -v iconutil >/dev/null; then
  ICONSET_DIR="$(mktemp -d)/Whisker.iconset"
  mkdir -p "$ICONSET_DIR"
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "$ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
    dbl=$((sz * 2))
    sips -z "$dbl" "$dbl" "$ICON_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET_DIR" -o "$ICNS_PATH"
  rm -rf "$(dirname "$ICONSET_DIR")"
  ICON_ARGS=(--icon "$ICNS_PATH")
fi

mkdir -p "$RELEASE_DIR"
vpk pack \
  --packId Whisker \
  --packVersion "$VERSION" \
  --packDir "$PUBLISH_DIR" \
  --mainExe Whisker \
  --outputDir "$RELEASE_DIR" \
  --channel "$CHANNEL" \
  --delta none \
  "${ICON_ARGS[@]}"

rm -f "$ICNS_PATH"
echo "[whisker] macOS release pack ready at $RELEASE_DIR"
