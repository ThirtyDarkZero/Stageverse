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

APP="$(find "$OUT" -maxdepth 3 -name '*.app' -type d | head -n1)"
echo "Done: $APP"
echo "Double-click it to test. Before fans download it, it must be signed and notarized with an Apple Developer account."
