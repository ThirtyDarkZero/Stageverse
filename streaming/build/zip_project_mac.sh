#!/usr/bin/env bash
# Zip the Unreal project on Rob's Mac so a Windows cloud PC can package it.
# Leaves out folders Unreal rebuilds by itself (Binaries, Intermediate, Saved,
# DerivedDataCache), which are big and Mac-only anyway.
#
# Usage:
#   bash streaming/build/zip_project_mac.sh "$HOME/Documents/Unreal Projects/MyProject2"
# Writes ~/Desktop/StageVerse_project.zip and prints its size.
set -euo pipefail

PROJECT_DIR="${1:-$HOME/Documents/Unreal Projects/MyProject2}"
OUT="${2:-$HOME/Desktop/StageVerse_project.zip}"

if ! ls "$PROJECT_DIR"/*.uproject >/dev/null 2>&1; then
  echo "No .uproject in: $PROJECT_DIR" >&2
  exit 1
fi

NAME="$(basename "$PROJECT_DIR")"
PARENT="$(dirname "$PROJECT_DIR")"
rm -f "$OUT"

echo "Zipping $NAME (this can take a while for a big project)..."
cd "$PARENT"
zip -r -q "$OUT" "$NAME" \
  -x "$NAME/Binaries/*" \
  -x "$NAME/Intermediate/*" \
  -x "$NAME/Saved/*" \
  -x "$NAME/DerivedDataCache/*" \
  -x "$NAME/.git/*" \
  -x "*/.DS_Store" \
  -x "$NAME/*.bak"

echo "Done: $OUT ($(du -h "$OUT" | cut -f1))"
