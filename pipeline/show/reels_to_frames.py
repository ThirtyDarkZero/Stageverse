"""Turn every act's LED reels (unreal/SourceArt/Media/<Id>/LED_*.mp4) into JPG image sequences inside the Unreal
project, so the stadium screens play them in a Movie Render Queue render.

Why: Unreal plays an MP4 on a Media Track only as "experimental" and Movie Render Queue does not wait for its frames:
the screens' Media Texture had no picture and every LED surface rendered the engine's grey checkerboard (Rob's
renders, 2026-12-10/11: "the led screens are not showing in the renders"). An image sequence (Img Media Source) is
the documented frame-accurate source; sv_media.py (build_show.py --led-reels) uses one whenever this has made it.

    python3 pipeline/show/reels_to_frames.py --project "~/Documents/Unreal Projects/MyProject2" [--fps 24]

Writes <project>/Content/Movies/StageVerse/<Id>/<reel name>/f_000001.jpg ... (1280x720, the reels' own size) and a
done.json marker; a reel already converted (same size and fps) is skipped. Needs ffmpeg (Mac: brew install ffmpeg).
render_video.sh runs it before it builds the concert.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def frames_dir(project: str, ident: str, movie: str) -> str:
    """Where sv_media.py looks for a reel's frames (keep in step with it)."""
    return os.path.join(project, "Content", "Movies", "StageVerse", ident, os.path.splitext(os.path.basename(movie))[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="the Unreal project folder (holds Content/)")
    ap.add_argument("--fps", type=int, default=24, help="the film's frame rate (plan_concert: 24)")
    ap.add_argument("--quality", type=int, default=3, help="ffmpeg JPG quality, 2 (best) .. 31")
    a = ap.parse_args()
    project = os.path.expanduser(a.project)
    ff = shutil.which("ffmpeg") or next((p for p in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg")
                                         if os.path.isfile(p)), None)
    if not ff:
        sys.exit("ffmpeg is not installed (Mac: brew install ffmpeg)")
    movies = sorted(glob.glob(os.path.join(REPO, "unreal/SourceArt/Media/*/LED_*.mp4")))
    done = 0
    for mv in movies:
        if os.path.getsize(mv) < 1000:
            print(f"{os.path.relpath(mv, REPO)}: not pulled (git lfs pull)")
            continue
        ident = os.path.basename(os.path.dirname(mv))
        out = frames_dir(project, ident, mv)
        mark = os.path.join(out, "done.json")
        want = {"size": os.path.getsize(mv), "fps": a.fps}
        if os.path.isfile(mark) and json.load(open(mark)) == want:
            done += 1
            continue
        if os.path.isdir(out):
            shutil.rmtree(out)
        os.makedirs(out)
        subprocess.run([ff, "-v", "error", "-y", "-i", mv, "-vf", f"fps={a.fps}", "-q:v", str(a.quality),
                        "-start_number", "1", os.path.join(out, "f_%06d.jpg")], check=True)
        json.dump(want, open(mark, "w"))
        n = len(glob.glob(os.path.join(out, "f_*.jpg")))
        print(f"{ident}/{os.path.basename(mv)}: {n} frames")
        done += 1
    print(f"{done} of {len(movies)} reels are image sequences in {os.path.join(project, 'Content/Movies/StageVerse')}")


if __name__ == "__main__":
    main()
