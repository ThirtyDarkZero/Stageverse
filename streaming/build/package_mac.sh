#!/usr/bin/env bash
# Package StageVerse as a Mac app on Rob's Mac (UE 5.3 from the Epic launcher).
# This is the downloadable app for Mac fans. Pixel Streaming is not needed here.
#
# Usage:
#   bash streaming/build/package_mac.sh "$HOME/Documents/Unreal Projects/MyProject2"
# Optional 2nd argument: output folder (default ~/Desktop/StageVerseBuild).
# Close Unreal first. Takes 20-90 minutes the first time.
set -euo pipefail

PROJECT_DIR="${1:-$HOME/Documents/Unreal Projects/MyProject2}"
OUT="${2:-$HOME/Desktop/StageVerseBuild}"
ENGINE="${UE_ENGINE:-/Users/Shared/Epic Games/UE_5.3}"
CONFIG="${UE_CONFIG:-Shipping}"

UPROJECT="$(ls "$PROJECT_DIR"/*.uproject 2>/dev/null | head -n1 || true)"
[ -n "$UPROJECT" ] || { echo "No .uproject in: $PROJECT_DIR" >&2; exit 1; }
UAT="$ENGINE/Engine/Build/BatchFiles/RunUAT.sh"
[ -x "$UAT" ] || { echo "Unreal 5.3 not found at $ENGINE (set UE_ENGINE=...)" >&2; exit 1; }

echo "Packaging $(basename "$UPROJECT") for Mac ($CONFIG)..."
"$UAT" BuildCookRun \
  -project="$UPROJECT" -noP4 -utf8output -unattended \
  -platform=Mac -clientconfig="$CONFIG" \
  -build -cook -stage -pak -archive -archivedirectory="$OUT"

# UE 5.3 with modern Xcode archives the bare program from Binaries/Mac: no game data, no libraries (it dies at once
# with "Library not loaded: @rpath/libtbb.dylib"). The whole app is the staged one: put that in the archive instead.
NAME="$(basename "$UPROJECT" .uproject)"
STAGED="$PROJECT_DIR/Saved/StagedBuilds/Mac/$NAME-Mac-$CONFIG.app"
APP="$OUT/Mac/$NAME-Mac-$CONFIG.app"
[ -d "$STAGED/Contents/UE" ] || { echo "No staged app with game data at: $STAGED" >&2; exit 1; }
rm -rf "${APP:?}"
mkdir -p "$OUT/Mac"
ditto "$STAGED" "$APP"

# The web browser (CEF), which the WebBrowserWidget plugin starts at launch: staging leaves part of it out and the
# app crashes ("Failed to load the CEF framework"). Add the engine's copy where the engine looks for it, and any
# files missing from the copy in Contents/Frameworks (v8_context_snapshot.x86_64.bin).
CEF_SRC="$ENGINE/Engine/Binaries/ThirdParty/CEF3/Mac/Chromium Embedded Framework.framework"
if [ -d "$APP/Contents/Frameworks/Chromium Embedded Framework.framework" ] && [ -d "$CEF_SRC" ]; then
  CEF_UE="$APP/Contents/UE/Engine/Binaries/ThirdParty/CEF3/Mac"
  mkdir -p "$CEF_UE"
  [ -d "$CEF_UE/Chromium Embedded Framework.framework" ] || ditto "$CEF_SRC" "$CEF_UE/Chromium Embedded Framework.framework"
  rsync -a --ignore-existing "$CEF_SRC/" "$APP/Contents/Frameworks/Chromium Embedded Framework.framework/"
fi

# files were added after Unreal signed it: sign it again for this Mac (fans' copies need a Developer ID, below)
codesign --force --deep -s - "$APP"
echo "Done: $APP"
echo "Double-click it to test. Before fans download it, it must be signed and notarized with an Apple Developer account."
