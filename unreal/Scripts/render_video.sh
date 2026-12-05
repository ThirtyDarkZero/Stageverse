#!/bin/bash
# Build, render and mux a StageVerse video on the Mac in one go (close the Unreal editor first).
#
#   unreal/Scripts/render_video.sh preview            # 1280x720, quick, the whole video
#   unreal/Scripts/render_video.sh preview 0-60       # just the first minute
#   unreal/Scripts/render_video.sh final              # 1920x1080, 8 samples, motion blur (overnight)
#
# Steps: plan the cut (pipeline/video/plan_cut.py) -> build the Level Sequence headless (build_video.py) ->
# render with Movie Render Queue in the editor (render_video.py; the editor opens and quits by itself) ->
# mux the frames and the songs into an MP4 (pipeline/video/mux_video.py, needs ffmpeg).
# Override UE, PROJECT, LEVEL or CUT in the environment if yours differ.
set -euo pipefail
QUALITY="${1:-preview}"
SECONDS_ARG="${2:-}"
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
UE_DIR="${UE_DIR:-/Users/Shared/Epic Games/UE_5.3/Engine/Binaries/Mac}"
UE="${UE:-$UE_DIR/UnrealEditor.app/Contents/MacOS/UnrealEditor}"
UE_CMD="${UE_CMD:-$UE_DIR/UnrealEditor-Cmd}"
PROJECT="${PROJECT:-$HOME/Documents/Unreal Projects/MyProject2/MyProject2.uproject}"
LEVEL="${LEVEL:-/Game/Venues/Stadium_Main/Stadium_Main_Blockout}"
CUT="${CUT:-content/video/preshow_dj.cut.json}"
NAME="${NAME:-PreshowDJ}"

cd "$REPO"
# Unreal splits -script="<file> <args>" on spaces, and "Unreal Projects" has one: point at the repo by a link without
LINK="/tmp/stageverse_repo"
ln -sfn "$REPO" "$LINK"
python3 pipeline/video/plan_cut.py --video "${CUT%.cut.json}.json" --out "$CUT"
"$UE_CMD" "$PROJECT" -run=pythonscript -unattended -nosplash \
  -script="$LINK/unreal/Scripts/build_video.py --level $LEVEL --cut $CUT --name $NAME"
EXTRA=""
[ -n "$SECONDS_ARG" ] && EXTRA="--seconds $SECONDS_ARG"
"$UE" "$PROJECT" -windowed -resx=1280 -resy=720 -nosplash \
  -ExecutePythonScript="$LINK/unreal/Scripts/render_video.py --level $LEVEL --cut $CUT --name $NAME --quality $QUALITY $EXTRA"
FRAMES="$(dirname "$PROJECT")/Saved/MovieRenders/${NAME}_${QUALITY}"
OUT="$REPO/../${NAME}_${QUALITY}${SECONDS_ARG:+_$SECONDS_ARG}.mp4"
python3 pipeline/video/mux_video.py --frames "$FRAMES" --cut "$CUT" --out "$OUT" ${SECONDS_ARG:+--seconds $SECONDS_ARG}
echo "Done: $OUT"
