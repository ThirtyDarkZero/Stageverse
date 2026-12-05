"""Put the rendered frames and the songs together into an MP4 for YouTube (H.264 + AAC, ffmpeg).

    python3 pipeline/video/mux_video.py --frames "<project>/Saved/MovieRenders/PreshowDJ_final" \
        [--cut content/video/preshow_dj.cut.json] [--out PreshowDJ.mp4] [--seconds 0-60]

The songs are laid on the clock exactly as the cut has them (each at its offset); the picture is the JPEG
sequence Movie Render Queue wrote (00000.jpg, 00001.jpg, ...). Needs ffmpeg (Mac: brew install ffmpeg).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=Path, required=True)
    ap.add_argument("--cut", type=Path, default=REPO / "content/video/preshow_dj.cut.json")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--seconds", help="the part that was rendered, e.g. 0-60")
    ap.add_argument("--crf", type=int, default=16)
    a = ap.parse_args()
    ff = shutil.which("ffmpeg")
    if not ff:
        sys.exit("ffmpeg is not installed (Mac: brew install ffmpeg)")
    cut = json.loads(a.cut.read_text())
    fps = cut["fps"]
    jpgs = sorted(a.frames.glob("*.jpg")) or sorted(a.frames.glob("*.jpeg"))  # Movie Render Queue 5.3 writes .jpeg
    if not jpgs:
        sys.exit(f"no frames in {a.frames}")
    start = int(jpgs[0].stem)
    t0 = start / fps
    out = a.out or a.frames.with_suffix(".mp4")
    cmd = [ff, "-y", "-framerate", str(fps), "-start_number", str(start), "-i", str(a.frames / ("%05d" + jpgs[0].suffix))]
    parts = []
    for i, s in enumerate(cut["songs"]):
        cmd += ["-i", str(REPO / s["audio"])]
        d = s["offsetMs"] - t0 * 1000.0
        if d >= 0:
            parts.append(f"[{i + 1}:a]adelay={int(d)}|{int(d)},aresample=48000[a{i}]")
        else:
            parts.append(f"[{i + 1}:a]atrim=start={-d / 1000.0:.3f},asetpts=PTS-STARTPTS,aresample=48000[a{i}]")
    n = len(cut["songs"])
    mix = "".join(f"[a{i}]" for i in range(n)) + f"amix=inputs={n}:duration=longest:normalize=0[aout]"
    cmd += ["-filter_complex", ";".join(parts + [mix]), "-map", "0:v", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-c:a", "aac", "-b:a", "320k", "-shortest", str(out)]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    print(f"video: {out}")


if __name__ == "__main__":
    main()
