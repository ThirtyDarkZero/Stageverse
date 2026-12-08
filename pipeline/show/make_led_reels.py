"""LED screen reels: each song's own edit of the artist's visual package, cut on the song's downbeats.

    python pipeline/show/make_led_reels.py content/artists/<slug>/artist.json --visuals <folder of packages> \
        [--only key ...] [--size 1280x720] [--work /tmp/led_work]

artist.json "ledVisuals" names the package (a sub-folder of --visuals) for each song key, plus a default:
    "ledVisuals": {"default": "DTS_THE_LEADER_VIDEO", "cuban_thrones": "DTS_MICRO_Videos", ...,
                   "brand": "AUTHORITY_GFX", "brandEvery": {"authority_intro": 2}}
"brand" is a package of the artist's own graphics (pipeline/show/make_brand_clips.py): it opens every song and every
hook; "brandEvery" puts it on every Nth shot of a song as well.

Each song gets unreal/SourceArt/Media/<Id>/LED_<Song>.mp4 (H.264, no sound, exactly the song's length), plus
LED_<Id>.json with every shot (ms from the song start), which build_show.py plays on the LED wall in time with the song.
The cut follows the plan: a new shot every 4 bars on calm sections (intro, verse, breakdown), every 2 bars on hooks and
anything with energy 0.8 or more, and every bar on drops and dance breaks. Upright (phone) clips sit centred over a
blurred, darkened copy of themselves so the wide wall stays full. Clips play from a different point each time they
come back, and loop if a shot is longer than the clip.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
VIDEO = (".mp4", ".mov", ".m4v")


def camel(title: str) -> str:
    return "".join(w[:1].upper() + w[1:] for w in re.findall(r"[A-Za-z0-9]+", re.sub(r"\(.*?\)", "", title)))


def probe(p: Path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", str(p)],
                         capture_output=True, text=True, check=True).stdout
    j = json.loads(out)
    s = j["streams"][0]
    w, h = s["width"], s["height"]
    rot = next((abs(int(d.get("rotation", 0))) for d in s.get("side_data_list", []) if "rotation" in d), 0)
    if rot in (90, 270):
        w, h = h, w
    return w, h, float(j["format"]["duration"])


def intermediate(src: Path, dst: Path, W: int, H: int):
    """One clip at the wall's size and 30 fps, every frame a keyframe so shots can be cut anywhere without re-encoding."""
    if dst.exists():
        return
    w, h, _ = probe(src)
    if w * H >= h * W * 0.9:  # wide: fill and crop
        vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps=30,format=yuv420p"
    else:  # upright: centred over a blurred, darkened copy of itself
        vf = (f"split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=24:2,"
              f"eq=brightness=-0.18[bg];[b]scale=-2:{H}[fg];[bg][fg]overlay=(W-w)/2:0,fps=30,format=yuv420p")
    dst.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-an", "-filter_complex", vf, "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "18", "-g", "1", str(dst)], check=True)


def bars_per_shot(sec) -> int:
    lab, e = sec.get("label", "verse"), sec.get("energy", 0.5)
    if lab in ("drop", "dance_break"):
        return 1
    if lab in ("chorus", "hook") or e >= 0.8:
        return 2
    return 4


def brand_shots(plan, shots, every=0):
    """Which shots carry the brand: the song's first shot and the first shot of every hook (chorus/drop); with every=N
    also every Nth shot in between."""
    starts = [s["startMs"] for s in plan["sections"] if s.get("label") in ("chorus", "hook", "drop")]
    at = {0}
    for t in starts:
        at |= {i for i, (a, _) in enumerate(shots) if a == t or (a <= t < shots[i][1])}
    if every:
        at |= set(range(0, len(shots), every))
    return at


def shot_list(plan, beats, end_ms):
    """Cut points on downbeats: [(startMs, endMs)], the section's pace deciding how many bars each shot holds."""
    downs = [d for d in beats["downbeats"] if d < end_ms]
    cuts = [0]
    for sec in plan["sections"]:
        n = bars_per_shot(sec)
        inside = [d for d in downs if sec["startMs"] <= d < sec["endMs"]]
        cuts += inside[::n]
    cuts = sorted(set(c for c in cuts if c < end_ms - 400)) + [end_ms]
    return [(a, b) for a, b in zip(cuts, cuts[1:]) if b - a >= 200]


def make_reel(name, shots, clips, work: Path, out: Path, brand=(), brand_at=frozenset()):
    """Concatenate the shots (stream copy from all-keyframe intermediates), then one final encode. Shots whose index
    is in brand_at show the artist's brand graphics (cycled) instead of the package."""
    lines, used, log = [], {}, []
    ci = bi = 0
    for i, (a, b) in enumerate(shots):
        if brand and i in brand_at:
            c = brand[bi % len(brand)]
            bi += 1
        else:
            c = clips[ci % len(clips)]
            ci += 1
        dur = (b - a) / 1000.0
        k = used.get(c["path"], 0)
        used[c["path"]] = k + 1
        start = (k * 3.7) % max(0.01, c["seconds"] - min(dur, c["seconds"]) + 0.01)  # a new point each time it returns
        t, left = start, dur
        while left > 0.02:
            take = min(left, c["seconds"] - t)
            lines += [f"file '{c['path']}'", f"inpoint {t:.3f}", f"outpoint {t + take:.3f}"]
            left -= take
            t = 0.0
        log.append({"startMs": a, "endMs": b, "clip": Path(c["src"]).name, "fromS": round(start, 2)})
    lst = work / f"{name}.txt"
    lst.write_text("\n".join(lines) + "\n")
    out.parent.mkdir(parents=True, exist_ok=True)
    total = shots[-1][1] / 1000.0
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-t", f"{total:.3f}",
                    "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "medium", "-crf", "26",
                    "-g", "60", "-movflags", "+faststart", "-an", str(out)], check=True)
    return log


def load_pack(folder: Path, work: Path, W: int, H: int):
    clips = []
    for p in sorted(p for p in folder.iterdir() if p.suffix.lower() in VIDEO):
        mid = work / "clips" / folder.name / f"{p.stem}_{W}x{H}.mp4"
        intermediate(p, mid, W, H)
        clips.append({"src": str(p), "path": str(mid), "seconds": probe(mid)[2]})
    return clips


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("artist", type=Path)
    ap.add_argument("--visuals", type=Path, required=True, help="folder holding one sub-folder per visual package")
    ap.add_argument("--only", nargs="*", default=())
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--work", type=Path, default=Path("/tmp/led_work"))
    a = ap.parse_args()
    W, H = (int(x) for x in a.size.split("x"))
    art = json.loads(a.artist.read_text())
    vis = art.get("ledVisuals") or {}
    slug, ident = art["slug"], art["id"]
    media = REPO / "unreal/SourceArt/Media" / ident
    index_path = media / f"LED_{ident}.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"artist": art["name"], "size": a.size, "songs": {}}
    packs = {}
    for s in art["songs"]:
        if a.only and s["key"] not in a.only:
            continue
        pack = vis.get(s["key"]) or vis.get("default")
        if not pack:
            print(f"{s['title']}: no ledVisuals package, skipped")
            continue
        if pack not in packs:
            packs[pack] = load_pack(a.visuals / pack, a.work, W, H)
            print(f"{pack}: {len(packs[pack])} clips")
        plan = json.loads((REPO / "content/choreo" / slug / (s.get("plan") or f"{s['key']}.json")).read_text())
        beats = json.loads((REPO / "content/analysis" / slug / f"{s['key']}.beats.json").read_text())
        end_ms = plan["sections"][-1]["endMs"]
        shots = shot_list(plan, beats, end_ms)
        # each song starts at its own place in the package so neighbouring songs don't open on the same clip
        k = sum(map(ord, s["key"])) % len(packs[pack])
        clips = packs[pack][k:] + packs[pack][:k]
        out = media / f"LED_{camel(s['title'])}.mp4"
        brand, at = [], set()
        if vis.get("brand"):
            if vis["brand"] not in packs:
                packs[vis["brand"]] = load_pack(a.visuals / vis["brand"], a.work, W, H)
                print(f"{vis['brand']} (brand): {len(packs[vis['brand']])} clips")
            brand = packs[vis["brand"]]
            # rotate the graphics per song too, so every song doesn't open on the same one
            brand = brand[k % len(brand):] + brand[:k % len(brand)]
            at = brand_shots(plan, shots, (vis.get("brandEvery") or {}).get(s["key"], 0))
        log = make_reel(s["key"], shots, clips, a.work, out, brand, at)
        index["songs"][s["key"]] = {"title": s["title"], "video": str(out.relative_to(REPO)), "package": pack,
                                    "lengthMs": end_ms, "shots": log}
        print(f"{s['title']}: {len(shots)} shots from {pack} -> {out.relative_to(REPO)} "
              f"({out.stat().st_size / 1e6:.0f} MB)", flush=True)
        # write after every song so a stopped run keeps what it finished
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(json.dumps(index, indent=1) + "\n")


if __name__ == "__main__":
    main()
