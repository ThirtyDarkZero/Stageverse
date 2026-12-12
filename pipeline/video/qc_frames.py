"""Check rendered frames shot by shot and send the bad shots back to be re-shot (Rob 2026-12-08: "any bad shots must be
re shot").

    python3 pipeline/video/qc_frames.py --frames "<project>/Saved/MovieRenders/ObsidianLive_final" \
        --cut content/video/obsidian_live.cut.json --seconds 120-240 [--retakes content/video/obsidian_live.retakes.json]

For every shot that overlaps the window, each frame is measured with ffmpeg (signalstats on a small copy): a frame is
bad when it is missing or unreadable, black (average level under 6), or flat (the 10th to 90th percentile spread
under 14 levels: the lens inside a wall, a riser or the floor, or a solid colour filling the frame). Frames in the
gaps between songs (the planned blackouts) do not count. A shot with a third or more of its frames bad is a retake:
it goes into the retakes file with its rig (plan_concert.py --retakes puts it on another rig), and its window is
printed so render_concert.sh can re-render just that. Exit code 3 when there are retakes, 0 when the window is clean.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def frame_stats(frames: Path, ext: str, f0: int, f1: int, fps: int):
    """{frame: (avg, spread)} for frames f0..f1-1 that exist."""
    ff = shutil.which("ffmpeg")
    if not ff:
        sys.exit("ffmpeg is not installed (Mac: brew install ffmpeg)")
    cmd = [ff, "-v", "error", "-framerate", str(fps), "-start_number", str(f0), "-i", str(frames / f"%05d{ext}"),
           "-frames:v", str(f1 - f0), "-vf", "scale=192:-2,signalstats,metadata=print:file=-", "-f", "null", "-"]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout
    stats, n, cur = {}, -1, {}
    for line in out.splitlines():
        if line.startswith("frame:"):
            if n >= 0 and cur:
                stats[f0 + n] = (cur.get("YAVG", 0.0), cur.get("YHIGH", 0.0) - cur.get("YLOW", 0.0))
            n, cur = int(re.search(r"frame:(\d+)", line).group(1)), {}
        else:
            m = re.match(r"lavfi\.signalstats\.(YAVG|YLOW|YHIGH)=([\d.]+)", line)
            if m:
                cur[m.group(1)] = float(m.group(2))
    if n >= 0 and cur:
        stats[f0 + n] = (cur.get("YAVG", 0.0), cur.get("YHIGH", 0.0) - cur.get("YLOW", 0.0))
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=Path, required=True)
    ap.add_argument("--cut", type=Path, required=True)
    ap.add_argument("--seconds", required=True, help="the window just rendered, e.g. 120-240")
    ap.add_argument("--retakes", type=Path)
    ap.add_argument("--max-tries", type=int, default=3, help="rigs to try on one shot before keeping the best")
    a = ap.parse_args()
    cut = json.loads(a.cut.read_text())
    fps = cut["fps"]
    retakes_p = a.retakes or a.cut.with_name(a.cut.name.replace(".cut.json", ".retakes.json"))
    retakes = json.loads(retakes_p.read_text()) if retakes_p.exists() else {}
    s0, s1 = (float(x) for x in a.seconds.split("-"))
    f0, f1 = int(s0 * fps), int(s1 * fps)
    files = {int(p.stem): p for p in a.frames.glob("*.jp*g") if p.stem.isdigit()}
    ext = next(iter(files.values())).suffix if files else ".jpeg"
    stats, run0 = {}, None  # ffmpeg stops at the first missing frame: measure each unbroken run on its own
    for f in range(f0, f1 + 1):
        if f < f1 and f in files:
            run0 = f if run0 is None else run0
        elif run0 is not None:
            stats.update(frame_stats(a.frames, ext, run0, f, fps))
            run0 = None
    gaps = []
    for x, y in zip(cut["songs"], cut["songs"][1:]):
        gaps.append((x["offsetMs"] + x["durMs"], y["offsetMs"]))
    in_gap = lambda ms: any(g0 <= ms < g1 for g0, g1 in gaps)  # noqa: E731
    windows, report = [], []
    for s in cut["shots"]:
        a0, a1 = max(int(s["t0"] * fps / 1000), f0), min(int(s["t1"] * fps / 1000), f1)
        if a1 <= a0:
            continue
        counted = bad = missing = 0
        for f in range(a0, a1):
            if in_gap(f * 1000 / fps):
                continue
            counted += 1
            st = stats.get(f)
            if f not in files or st is None:
                missing += 1
                bad += 1
            elif st[0] < 6 or st[1] < 14:
                bad += 1
        if counted and bad * 3 >= counted and missing * 2 >= bad:  # the render stopped: same shot, render it again
            windows.append((a0, a1))
            report.append(f"re-render {s['rig']} at {s['t0'] / 1000:.1f}-{s['t1'] / 1000:.1f} s: {missing}/{counted} frames missing")
            continue
        if counted and bad * 3 >= counted:
            tried = retakes.setdefault(str(s["t0"]), [])
            if s["rig"] not in tried:
                tried.append(s["rig"])
            if len(tried) > a.max_tries:
                report.append(f"kept {s['rig']} at {s['t0'] / 1000:.1f} s after {len(tried) - 1} re-shoots ({bad}/{counted} bad frames)")
                continue
            windows.append((a0, a1))
            report.append(f"re-shoot {s['rig']} at {s['t0'] / 1000:.1f}-{s['t1'] / 1000:.1f} s: {bad}/{counted} black or "
                          "flat frames (lens blocked?)")
    for r in report:
        print(r)
    if windows:
        if retakes:
            retakes_p.write_text(json.dumps(retakes, indent=1) + "\n")
        w0, w1 = min(w[0] for w in windows), max(w[1] for w in windows)
        print(f"RETAKE_WINDOW {w0 / fps:.3f}-{w1 / fps:.3f}")
        print("RETAKE_FRAMES " + " ".join(f"{x}-{y}" for x, y in windows))
        sys.exit(3)
    print(f"qc: {a.seconds} s clean")


if __name__ == "__main__":
    main()
