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
# Light editing mode (edit_mode.py) makes Unreal start with cheap shadows, no haze and short draw distances:
# render in full mode, then put light mode back if it was on
EDIT_MODE="$REPO/unreal/Scripts/edit_mode.py"
if [ -f "$EDIT_MODE" ]; then
  if python3 "$EDIT_MODE" --mode status --project "$(dirname "$PROJECT")" | grep -q "edit mode: light "; then
    trap 'python3 "$EDIT_MODE" --mode light --project "$(dirname "$PROJECT")"' EXIT
  fi
  python3 "$EDIT_MODE" --mode full --project "$(dirname "$PROJECT")"
fi
if [ -n "${SKIP_BUILD:-}" ]; then
  : # render_concert.sh all: built once before the first part
elif [ -n "${CONCERT:-}" ]; then
  # the whole concert (render_concert.sh): build every act into one show sequence, then plan its broadcast cut
  # the screens' song videos as image frames (an MP4 does not render on the LED screens; done once, then skipped)
  python3 pipeline/show/reels_to_frames.py --project "$(dirname "$PROJECT")"
  "$UE_CMD" "$PROJECT" -run=pythonscript -unattended -nosplash \
    -script="$LINK/unreal/Scripts/build_concert.py --concert $LINK/$CONCERT --level $LEVEL"
  python3 pipeline/video/plan_concert.py --concert "$CONCERT" --out "$CUT" --retakes "${CUT%.cut.json}.retakes.json"
else
  python3 pipeline/video/plan_cut.py --video "${CUT%.cut.json}.json" --out "$CUT"
fi
if [ -z "${SKIP_BUILD:-}" ]; then
  "$UE_CMD" "$PROJECT" -run=pythonscript -unattended -nosplash \
    -script="$LINK/unreal/Scripts/build_video.py --level $LEVEL --cut $CUT --name $NAME"
fi
[ -n "${BUILD_ONLY:-}" ] && exit 0
EXTRA=""
[ -n "$SECONDS_ARG" ] && EXTRA="--seconds $SECONDS_ARG"
[ -n "${RES:-}" ] && EXTRA="$EXTRA --res $RES"   # e.g. RES=3840x2160 for 4K (final only)
[ -n "${SAMPLES:-}" ] && EXTRA="$EXTRA --samples $SAMPLES"   # SAMPLES=1: 8x faster final (post-process motion blur)
# -ExecCmds "py ..." and not -ExecutePythonScript: with the latter the editor quits as soon as the script returns, which
# stops Movie Render Queue during its warm-up; render_video.py quits the editor itself when the render is done
"$UE" "$PROJECT" -windowed -resx=1280 -resy=720 -nosplash \
  -ExecCmds="py $LINK/unreal/Scripts/render_video.py --level $LEVEL --cut $CUT --name $NAME --quality $QUALITY $EXTRA"
FRAMES="$(dirname "$PROJECT")/Saved/MovieRenders/${NAME}_${QUALITY}"
OUT="$REPO/../${NAME}_${QUALITY}${SECONDS_ARG:+_$SECONDS_ARG}.mp4"
if [ -z "${NO_MUX:-}" ]; then
  python3 pipeline/video/mux_video.py --frames "$FRAMES" --cut "$CUT" --out "$OUT" ${SECONDS_ARG:+--seconds $SECONDS_ARG}
  echo "Done: $OUT"
fi
