"""Build the whole move library on a UE4-mannequin rig with the rotation retarget (retarget_rot.py), in one bpy run.

For Arizona Rae (her rig from pipeline/characters/rig_ue4.py) and for the dancers (a scanned person's rig: every
scanned person shares the UE4 mannequin skeleton, so one set plays on all of them):
- every Mixamo move in mixamo_moves.MOVES (Rob's Mixamo files stay out of the repo; point --mixamo at them),
- the clips that only exist on her old Meshy rig (Telephone from the class video, the Meshy mocap walks), from
  --meshy-clips, a folder of those FBX files with their old clips.json.
Writes <out>/<prefix><Move>.fbx (armature only), clips.json (length, travel speed, beat) and, for Arizona, refreshes
content/choreo/moves.json (adds each move's own beat, so routines can play it in time with a song).

    python pipeline/motion/build_moves.py --rig SK_ArizonaRae.fbx --prefix A_ArizonaRae_ --out <Anims> \
        --mixamo <folder> --meshy-clips <folder> [--only HipHopFull Telephone] [--library]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import retarget_rot as rr  # noqa: E402
from mixamo_moves import MOVES  # noqa: E402

REPO = HERE.parents[1]
# clips that only exist on the old Meshy rig: name -> (kind, style, energy, tags)
MESHY = {"Telephone": ("dance", "pop", 4, ["chorus", "hook", "signature"]),
         "StageWalk": ("walk", "walk", 1, ["walk"]), "ConfidentStrut": ("walk", "walk", 2, ["walk", "strut"]),
         "RedCarpetWalk": ("walk", "walk", 1, ["walk", "slow"]), "Idle": ("idle", "idle", 1, ["idle"]),
         "PopDance": ("dance", "pop", 3, ["verse", "groove"]), "HipHopDance": ("dance", "hip hop", 3, ["verse", "groove"]),
         "Walk": ("walk", "walk", 1, ["walk"])}


def beat_of(z: np.ndarray, fps: float) -> float:
    """The clip's own beat (s): the strongest repeat of the hips' up-down bounce between 0.33 and 1.3 s, or 0."""
    if len(z) < fps * 2:
        return 0.0
    x = z - np.convolve(z, np.ones(15) / 15, mode="same")  # bounce only, no slow drift
    x = x[7:-7] - x[7:-7].mean()
    if x.std() < 1e-4:
        return 0.0
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    ac /= ac[0]
    lo, hi = int(0.33 * fps), int(1.3 * fps)
    lag = lo + int(np.argmax(ac[lo:hi]))
    return round(lag / fps, 4) if ac[lag] > 0.25 else 0.0


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True, type=Path)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--mixamo", type=Path)
    ap.add_argument("--meshy-clips", type=Path)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--library", action="store_true", help="also refresh content/choreo/moves.json")
    ap.add_argument("--cache", type=Path, help="folder for .npz copies (for routine previews)")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = []  # (name, src, kind, style, energy, tags, source label)
    if a.mixamo:
        files = {p.stem: p for p in a.mixamo.rglob("*.fbx") if "__MACOSX" not in p.parts}
        for stem, (name, kind, style, energy, tags) in MOVES.items():
            if stem in files:
                jobs.append((name, files[stem], kind, style, energy, tags, f"Mixamo: {stem}"))
            else:
                print(f"skip {stem}: not in {a.mixamo}")
    old = {}
    if a.meshy_clips:
        side = a.meshy_clips / "clips.json"
        old = json.loads(side.read_text()) if side.exists() else {}
        for name, (kind, style, energy, tags) in MESHY.items():
            p = a.meshy_clips / f"A_ArizonaRae_{name}.fbx"
            if p.exists():
                src = "Telephone class video (Nakyung)" if name == "Telephone" else f"Meshy mocap: {name}"
                jobs.append((name, p, kind, style, energy, tags, src))
    side_path = a.out / "clips.json"
    clips = json.loads(side_path.read_text()) if side_path.exists() else {}
    for name, src, kind, style, energy, tags, label in jobs:
        if a.only and name not in a.only:
            continue
        clip_name = f"{a.prefix}{name}"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = rr.load_rig(a.rig)
        in_place = kind in ("walk", "dance", "idle", "pose")
        c = rr.retarget(rig, src, None, in_place)
        o = old.get(f"A_ArizonaRae_{name}", {})
        speed, stride = c.speed_mps, c.stride_m
        if kind == "walk" and not speed and o.get("speed_mps"):  # Meshy walks were already in place
            speed, stride = o["speed_mps"], o.get("stride_m", 0.0)
        rr.write_fbx(rig, c, a.out / f"{clip_name}.fbx", clip_name)
        if a.cache:
            a.cache.mkdir(parents=True, exist_ok=True)
            rr.save_npz(c, a.cache / f"{clip_name}.npz")
        F = len(c.quat)
        beat = beat_of(c.hips_z, c.fps) if kind == "dance" else 0.0
        clips[clip_name] = {"fps": round(c.fps, 3), "frames": [1, F], "kind": kind, "seconds": round((F - 1) / c.fps, 3),
                            "source": label, "speed_mps": round(speed, 3), "stride_m": round(stride, 3), "beat_s": beat,
                            "retarget": "rotation (retarget_rot.py)"}
        print(f"MOVE {clip_name}: {F} frames, {clips[clip_name]['seconds']} s, travel {speed:.2f} m/s, beat {beat} s")
        side_path.write_text(json.dumps(clips, indent=2, sort_keys=True) + "\n")
        if a.library:
            lib_path = REPO / "content/choreo/moves.json"
            lib = json.loads(lib_path.read_text())
            m = lib["moves"].get(name, {})
            m.update({"clip": f"A_ArizonaRae_{name}", "kind": kind, "style": m.get("style", style),
                      "energy": m.get("energy", energy), "tags": m.get("tags", tags), "seconds": clips[clip_name]["seconds"],
                      "travel_mps": round(speed, 3), "beat_s": beat, "source": label})
            lib["moves"][name] = m
            lib["about"] = ("Arizona Rae's move library on the UE4 mannequin skeleton (rotation retarget; the dancers have the "
                            "same moves as A_Dancer_*). Plans name moves in a section's clips map, moves list or routine; "
                            "energy 1-5; tags say which sections and moments it suits; beat_s is the move's own beat "
                            "(routines play it at the song's tempo). Built by pipeline/motion/build_moves.py.")
            lib_path.write_text(json.dumps(lib, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
