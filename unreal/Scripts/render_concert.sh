#!/bin/bash
# The concert special: the whole night (DJ, Arizona Rae, the changeover, Rob Hayes) built, cut and rendered.
#
#   unreal/Scripts/render_concert.sh preview 1080-1140   # a minute of it at 720p (Rob's walk-on), to check
#   unreal/Scripts/render_concert.sh final 1100-1360     # one song at 1080p (Authority intro)
#   unreal/Scripts/render_concert.sh final               # the whole 59 minutes (several nights on an Intel Mac)
#
# Close the Unreal editor first. Steps: build_concert.py (every act into /Game/Shows/Concerts/LS_ObsidianStadiumLive),
# plan_concert.py (the broadcast cut, content/video/obsidian_live.cut.md is the shot list), build_video.py (the
# cameras over the show), Movie Render Queue, then the MP4 with the songs (ObsidianLive_<quality>.mp4 next to the repo).
set -euo pipefail
export CONCERT="${CONCERT:-content/show/obsidian_live.setlist.json}"
export CUT="${CUT:-content/video/obsidian_live.cut.json}"
export NAME="${NAME:-ObsidianLive}"
exec "$(dirname "$0")/render_video.sh" "$@"
