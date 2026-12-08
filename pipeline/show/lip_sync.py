"""Lip sync from the vocals (Rob 2026-12-07: "i want the lips on arizona and myself to move syncd to the music").

Each song's lead vocal (separated from the master with Demucs htdemucs, two stems) drives the jaw that
pipeline/band/hyper_face.py adds to the Hyper3D people: loud syllables open the mouth, gaps close it, quick attack and
a slightly slower close, like a singer or a rapper on the mic. One clip per song with only the jaw moving, imported
in Unreal as additive animation (build_show.py lays it over whatever the body plays, on its own row).

    <blender python> pipeline/show/lip_sync.py -- --rig unreal/SourceArt/Characters/RobHayes/SK_RobHayes_UE4.fbx \
        --prefix A_RobHayes_ --vocals <dir of <key>.mp3/.wav vocal stems> --songs <key>=<plan.json> ... \
        --out unreal/SourceArt/Characters/RobHayes/Lips [--max-deg 9]

Writes <out>/<prefix>Lips_<PlanStem>.fbx and <out>/lips.json, and sets "lips" on each plan (the clip's name).
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
FPS = 30.0


def load_mono(path: Path, sr=16000) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le",
                          "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def mouth_curve(y: np.ndarray, sr=16000) -> np.ndarray:
    """0..1 mouth opening per video frame (30 fps) from a vocal stem."""
    hop = sr / FPS
    win = int(0.04 * sr)
    n = int(len(y) / hop)
    rms = np.empty(n)
    for i in range(n):
        a = int(i * hop)
        seg = y[a:a + win]
        rms[i] = math.sqrt(float(np.mean(seg * seg))) if len(seg) else 0.0
    db = 20 * np.log10(rms + 1e-6)
    loud = np.percentile(db[db > -80], 95) if (db > -80).any() else -20.0
    floor = loud - 28.0  # quieter than this is breath, bleed or reverb tail: mouth closed
    level = np.clip((db - floor) / 14.0, 0.0, 1.0)
    # syllables: how far above the quietest moment of the last ~quarter second (a held note stays open, but each
    # new syllable closes and reopens the mouth)
    k = int(0.25 * FPS)
    pad = np.pad(db, (k, 0), mode="edge")
    lo = np.array([pad[i:i + k + 1].min() for i in range(len(db))])
    syll = np.clip((db - lo) / 10.0, 0.0, 1.0)
    o = level * (0.25 + 0.75 * syll)
    out = np.empty_like(o)
    v = 0.0
    for i, x in enumerate(o):  # opens fast (one frame), closes over ~3 frames
        v = x if x > v else v + (x - v) * 0.45
        out[i] = v
    return out


def write_clip(sk: Path, curve: np.ndarray, max_deg: float, path: Path, name: str):
    import bpy  # type: ignore
    sys.path.insert(0, str(REPO / "pipeline/motion"))
    import retarget_rot as rr
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = rr.load_rig(sk)
    if "jaw" not in rig.names:
        raise SystemExit(f"{sk} has no jaw bone: rebuild it (hyper_rob.py / hyper_people.py --arizona add one)")
    F = len(curve)
    quat = np.zeros((F, len(rig.names), 4))
    quat[:, :, 0] = 1.0
    ang = -np.radians(max_deg) * curve / 2  # opening is a negative turn about the jaw's X (across the face)
    j = rig.names.index("jaw")
    quat[:, j, 0], quat[:, j, 1] = np.cos(ang), np.sin(ang)
    clip = rr.Clip(FPS, quat, np.zeros((F, 3)), 0.0, 0.0, np.zeros(F))
    rr.write_fbx(rig, clip, path, name=name)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True, type=Path)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--vocals", required=True, type=Path)
    ap.add_argument("--songs", nargs="+", required=True, help="<vocal key>=<plan json>")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--max-deg", type=float, default=9.0)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    side = a.out / "lips.json"
    info = json.loads(side.read_text()) if side.exists() else {}
    for pair in a.songs:
        key, plan_path = pair.split("=", 1)
        plan_path = Path(plan_path)
        voc = next((p for p in (a.vocals / f"{key}.mp3", a.vocals / f"{key}.wav") if p.exists()), None)
        if not voc:
            print(f"{key}: no vocal stem")
            continue
        curve = mouth_curve(load_mono(voc))
        plan = json.loads(plan_path.read_text())
        song_s = plan["sections"][-1]["endMs"] / 1000.0
        curve = np.pad(curve, (0, max(0, int(song_s * FPS) + 1 - len(curve))))[: int(song_s * FPS) + 1]
        stem = "".join(w.title() for w in plan_path.stem.split("_"))
        name = f"{a.prefix}Lips_{stem}"
        write_clip(a.rig, curve, a.max_deg, a.out / f"{name}.fbx", name)
        info[name] = {"fps": FPS, "frames": [1, len(curve)], "seconds": round((len(curve) - 1) / FPS, 3),
                      "additive": True, "bone": "jaw", "maxDeg": a.max_deg,
                      "openFrac": round(float((curve > 0.15).mean()), 3), "source": f"vocal stem of {voc.name} (Demucs)"}
        plan["lips"] = name
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")
        print(f"{name}: {len(curve)} frames, mouth open {info[name]['openFrac'] * 100:.0f}% of the song")
    side.write_text(json.dumps(info, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
