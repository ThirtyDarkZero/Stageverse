#!/bin/bash
# The concert special: the whole night (DJ, Arizona Rae, the changeover, Rob Hayes) built, cut and rendered.
#
#   unreal/Scripts/render_concert.sh final all            # THE WHOLE SHOW, one command, one MP4 (runs for days)
#   RES=3840x2160 unreal/Scripts/render_concert.sh final all   # the same in 4K (about 4x the time and disk)
#   SAMPLES=1 unreal/Scripts/render_concert.sh final all       # 1080p, one sample a frame: about 1/30 of the 4K time
#                                     (on the 2013 Mac Pro: 4K at 8 samples measured ~76 days, this ~3 days)
#   unreal/Scripts/render_concert.sh preview 1060-1130    # a minute of it at 720p (Rob's walk-on), to check
#   unreal/Scripts/render_concert.sh final 1100-1360      # one song at 1080p
#
# Close the Unreal editor first. Steps: build_concert.py (every act into /Game/Shows/Concerts/LS_ObsidianStadiumLive),
# plan_concert.py (the broadcast cut, content/video/obsidian_live.cut.md is the shot list), build_video.py (the
# cameras over the show), Movie Render Queue, then the MP4 with the songs (ObsidianLive_<quality>.mp4 next to the repo).
#
# "all": builds once, then renders the night in 2-minute parts, each in a fresh editor (a crash or a reboot loses at
# most one part: run the same command again and it carries on from the first unfinished part). The Mac is kept awake,
# the time per frame and the time left are printed after each part, and it stops before the disk fills
# (MIN_FREE_GB, default 15). When every part is done, the frames and the songs become one MP4.
# No bad shot gets through (Rob 2026-12-08): before anything renders, build_video.py traces every shot's line from
# the lens to its subject and any blocked shot is re-planned on another rig (plan_concert.py --retakes); after each
# part, qc_frames.py checks every frame (missing, black, flat: a lens inside something) and a bad shot is re-planned,
# its frames deleted and re-rendered, up to 3 rounds. Everything is logged in <Name>_<quality>_qc.txt.
set -euo pipefail
export CONCERT="${CONCERT:-content/show/obsidian_live.setlist.json}"
export CUT="${CUT:-content/video/obsidian_live.cut.json}"
export NAME="${NAME:-ObsidianLive${RES:+_$RES}${SAMPLES:+_s$SAMPLES}}"
HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
QUALITY="${1:-preview}"
if [ "${2:-}" != "all" ]; then
  exec "$HERE/render_video.sh" "$@"
fi
# keep the Mac awake for the whole run (display may sleep)
if command -v caffeinate >/dev/null && [ -z "${CAFFEINATED:-}" ]; then
  export CAFFEINATED=1
  exec caffeinate -ims "$0" "$@"
fi
PROJECT="${PROJECT:-$HOME/Documents/Unreal Projects/MyProject2/MyProject2.uproject}"
UE_DIR="${UE_DIR:-/Users/Shared/Epic Games/UE_5.3/Engine/Binaries/Mac}"
UE_CMD="${UE_CMD:-$UE_DIR/UnrealEditor-Cmd}"
LEVEL="${LEVEL:-/Game/Venues/Stadium_Main/Stadium_Main_Blockout}"
LINK="/tmp/stageverse_repo"
FRAMES="$(dirname "$PROJECT")/Saved/MovieRenders/${NAME}_${QUALITY}"
[ -n "${RES:-}" ] && echo "== resolution ${RES}"
STATE="$REPO/../${NAME}_${QUALITY}_parts.txt"   # parts already rendered and checked (start seconds), survives a reboot
RETAKES="${CUT%.cut.json}.retakes.json"            # shots that failed a check, with the rigs tried
LOG_QC="$REPO/../${NAME}_${QUALITY}_qc.txt"        # every check and re-shoot, for the record
PART="${PART_SECONDS:-120}"
touch "$STATE" "$LOG_QC"
cd "$REPO"
ln -sfn "$REPO" "$LINK"

# re-plan only the failed shots on other rigs (every other shot stays put) and rebuild the camera sequence
recut() {
  python3 pipeline/video/plan_concert.py --concert "$CONCERT" --out "$CUT" --retakes "$RETAKES" | tee -a "$LOG_QC"
  "$UE_CMD" "$PROJECT" -run=pythonscript -unattended -nosplash \
    -script="$LINK/unreal/Scripts/build_video.py --level $LEVEL --cut $CUT --name $NAME"
}
sum_retakes() { [ -f "$RETAKES" ] && md5 -q "$RETAKES" 2>/dev/null || ([ -f "$RETAKES" ] && md5sum "$RETAKES" | cut -d' ' -f1) || echo none; }

if [ ! -s "$STATE" ] && [ -z "${SKIP_BUILD:-}" ]; then
  # first run: build the concert, plan the cut, build the cameras (build_video checks every shot's sightline)
  echo "== building the concert and its camera cut"
  BUILD_ONLY=1 "$HERE/render_video.sh" "$QUALITY"
  # blocked shots found by the sightline check: re-shoot them on other rigs until the check passes (4 rounds max)
  for round in 1 2 3 4; do
    before="$(sum_retakes)"
    [ "$before" = none ] && break
    recut
    [ "$(sum_retakes)" = "$before" ] && break
    echo "== sightline check round $round: more shots re-planned" | tee -a "$LOG_QC"
  done
fi
END_S="$(python3 -c "import json;print(int(json.load(open('$CUT'))['endMs']/1000)+1)")"
FPS="$(python3 -c "import json;print(json.load(open('$CUT'))['fps'])")"
s=0
while [ "$s" -lt "$END_S" ]; do
  e=$(( s + PART )); [ "$e" -gt "$END_S" ] && e="$END_S"
  if grep -qx "$s" "$STATE"; then s="$e"; continue; fi
  free_gb="$( (df -g "$(dirname "$PROJECT")" 2>/dev/null || true) | awk 'NR==2{print $4}')"
  if [ -n "$free_gb" ] && [ "$free_gb" -lt "${MIN_FREE_GB:-15}" ]; then
    echo "Stopping: only ${free_gb} GB free on the disk. Free some space and run the same command again."
    exit 1
  fi
  t0="$(date +%s)"
  echo "== part ${s}-${e} s of ${END_S} s ($(date))"
  SKIP_BUILD=1 NO_MUX=1 "$HERE/render_video.sh" "$QUALITY" "${s}-${e}"
  # quality check: every shot in the part, frame by frame; bad shots are re-shot on another rig and re-rendered
  tries=0
  last_sum="$(sum_retakes)"
  while true; do
    set +e
    qc="$(python3 pipeline/video/qc_frames.py --frames "$FRAMES" --cut "$CUT" --seconds "${s}-${e}" --retakes "$RETAKES")"
    code=$?
    set -e
    echo "$qc" | tee -a "$LOG_QC"
    [ "$code" -eq 0 ] && break
    if [ "$code" -ne 3 ]; then echo "The quality check failed to run (code $code)."; exit 1; fi
    tries=$(( tries + 1 ))
    if [ "$tries" -gt 3 ]; then
      if echo "$qc" | grep -q "frames missing"; then
        echo "Stopping: Unreal is not writing the frames for ${s}-${e} s (see the log above). Run the same command again."
        exit 1
      fi
      echo "== part ${s}-${e}: kept after 3 rounds of re-shoots" | tee -a "$LOG_QC"; break
    fi
    win="$(echo "$qc" | sed -n 's/^RETAKE_WINDOW //p')"
    echo "== re-shooting ${win} s (round $tries)"
    [ "$(sum_retakes)" != "${last_sum:-}" ] && recut   # a re-shoot changes the cut; missing frames only re-render
    last_sum="$(sum_retakes)"
    for r in $(echo "$qc" | sed -n 's/^RETAKE_FRAMES //p'); do  # drop the bad shots' frames, then render them again
      for f in $(seq "${r%-*}" $(( ${r#*-} - 1 ))); do rm -f "$FRAMES/$(printf %05d "$f")".jp*g; done
    done
    SKIP_BUILD=1 NO_MUX=1 "$HERE/render_video.sh" "$QUALITY" "$win"
  done
  echo "$s" >> "$STATE"
  dt=$(( $(date +%s) - t0 ))
  left=$(( (END_S - e) * dt / (e - s) ))
  echo "== part done in $(( dt / 60 )) min ($(( dt * 1000 / ((e - s) * FPS) )) ms a frame); about $(( left / 3600 )) h left"
  s="$e"
done
OUT="$REPO/../${NAME}_${QUALITY}.mp4"
python3 pipeline/video/mux_video.py --frames "$FRAMES" --cut "$CUT" --out "$OUT"
echo "Done: $OUT (quality log: $LOG_QC)"
