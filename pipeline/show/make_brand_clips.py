"""Animated LED clips from an artist's brand graphics (transparent PNGs), for make_led_reels.py.

    python pipeline/show/make_brand_clips.py <brand folder of PNGs> <out folder> [--seconds 8] [--size 1920x1080]

Each graphic becomes two short loops on a stage-dark background: a slow push-in on black, and a push-in over a deep red
glow that breathes. A graphic drawn in black (a "black" file name) is left out when a "white" version of the same
design exists; otherwise it only gets the red-glow version, so it never vanishes into a black screen. Light graphics stay as they are: on an LED wall light grey reads as bright white.
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path


def red_glow(path: Path, W: int, H: int):
    if not path.exists():
        subprocess.run(["convert", "-size", f"{W}x{H}", "radial-gradient:#7a0a10-#050102", str(path)], check=True)


def clip(png: Path, bg: Path | None, out: Path, W: int, H: int, secs: float, fill=0.78):
    """The graphic fitted to `fill` of the frame height, pushing in 12% over the clip, centred."""
    z = f"(1+0.12*t/{secs})"
    graphic = (f"[1:v]format=rgba,scale=-1:{int(H * fill)}[g0];"
               f"[g0]scale=w='iw*{z}':h='ih*{z}':eval=frame[g]")
    if bg is None:
        inputs = ["-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:r=30:d={secs}"]
        graph = f"{graphic};[0:v][g]overlay=(W-w)/2:(H-h)/2:eval=frame,format=yuv420p"
    else:  # the glow breathes once every 4 s
        inputs = ["-loop", "1", "-t", str(secs), "-framerate", "30", "-i", str(bg)]
        graph = (f"[0:v]eq=brightness='-0.08+0.08*sin(2*PI*t/4)':eval=frame[bg];{graphic};"
                 f"[bg][g]overlay=(W-w)/2:(H-h)/2:eval=frame,format=yuv420p")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-loop", "1", "-t", str(secs), "-framerate", "30",
                    "-i", str(png), "-filter_complex", graph, "-t", str(secs), "-r", "30", "-c:v", "libx264",
                    "-crf", "18", "-preset", "veryfast", str(out)], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("brand", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--size", default="1920x1080")
    a = ap.parse_args()
    W, H = (int(x) for x in a.size.split("x"))
    glow = a.out / "_red_glow.png"
    a.out.mkdir(parents=True, exist_ok=True)
    red_glow(glow, W, H)
    n = 0
    pngs = sorted(a.brand.glob("*.png"))
    for png in pngs:
        dark = "black" in png.stem.lower()
        if dark and any(p.stem.lower() == png.stem.lower().replace("black", "white") for p in pngs):
            continue  # the light version of the same design reads better on a dark screen
        fill = 0.6 if "jersey" in png.stem.lower() else 0.72  # the wide wordmark fills less height
        if not dark:
            clip(png, None, a.out / f"{png.stem}_black.mp4", W, H, a.seconds, fill)
            n += 1
        clip(png, glow, a.out / f"{png.stem}_redglow.mp4", W, H, a.seconds, fill)
        n += 1
    print(f"{n} brand clips -> {a.out}")


if __name__ == "__main__":
    main()
