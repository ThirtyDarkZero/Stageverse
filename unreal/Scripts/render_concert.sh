#!/bin/bash
# The concert special: the whole night (DJ, Arizona Rae, the changeover, Rob Hayes) built, cut and rendered.
#
#   unreal/Scripts/render_concert.sh final all            # THE WHOLE SHOW, one command, one MP4 (runs for days)
#   RES=3840x2160 unreal/Scripts/render_concert.sh final all   # the same in 4K (about 4x the time and disk)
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
set -euo pipefail
export CONCERT="${CONCERT:-content/show/obsidian_live.setlist.json}"
export CUT="${CUT:-content/video/obsidian_live.cut.json}"
export NAME="${NAME:-ObsidianLive${RES:+_$RES}}"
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
FRAMES="$(dirname "$PROJECT")/Saved/MovieRenders/${NAME}_${QUALITY}"
[ -n "${RES:-}" ] && echo "== resolution ${RES}"
STATE="$REPO/../${NAME}_${QUALITY}_parts.txt"   # parts already rendered (start seconds), survives a reboot
PART="${PART_SECONDS:-120}"
touch "$STATE"
cd "$REPO"
if [ ! -s "$STATE" ] && [ -z "${SKIP_BUILD:-}" ]; then
  # first run: build the concert, plan the cut, build the cameras (render_video.sh does all three, then renders the
  # first part)
  echo "== building the concert and its camera cut"
  NO_MUX=1 "$HERE/render_video.sh" "$QUALITY" "0-$PART"
  echo 0 >> "$STATE"
fi
END_S="$(python3 -c "import json;print(int(json.load(open('$CUT'))['endMs']/1000)+1)")"
FPS="$(python3 -c "import json;print(json.load(open('$CUT'))['fps'])")"
s=0
while [ "$s" -lt "$END_S" ]; do
  e=$(( s + PART )); [ "$e" -gt "$END_S" ] && e="$END_S"
  if grep -qx "$s" "$STATE"; then s="$e"; continue; fi
  free_gb="$(df -g "$(dirname "$PROJECT")" 2>/dev/null | awk 'NR==2{print $4}')"
  if [ -n "$free_gb" ] && [ "$free_gb" -lt "${MIN_FREE_GB:-15}" ]; then
    echo "Stopping: only ${free_gb} GB free on the disk. Free some space and run the same command again."
    exit 1
  fi
  t0="$(date +%s)"
  echo "== part ${s}-${e} s of ${END_S} s ($(date))"
  SKIP_BUILD=1 NO_MUX=1 "$HERE/render_video.sh" "$QUALITY" "${s}-${e}"
  n="$(find "$FRAMES" -name '*.jp*g' | wc -l | tr -d ' ')"
  want=$(( e * FPS - 1 ))
  if [ "$n" -lt $(( want * 95 / 100 )) ]; then
    echo "Part ${s}-${e} s looks short (${n} frames so far): Unreal may have crashed. Run the same command again."
    exit 1
  fi
  echo "$s" >> "$STATE"
  dt=$(( $(date +%s) - t0 ))
  left=$(( (END_S - e) * dt / (e - s) ))
  echo "== part done in $(( dt / 60 )) min ($(( dt * 1000 / ((e - s) * FPS) )) ms a frame); about $(( left / 3600 )) h left"
  s="$e"
done
OUT="$REPO/../${NAME}_${QUALITY}.mp4"
python3 pipeline/video/mux_video.py --frames "$FRAMES" --cut "$CUT" --out "$OUT"
echo "Done: $OUT"
