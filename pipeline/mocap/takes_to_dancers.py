"""Put the artist's own takes that the dancers mirror (the choruses: make_routines copies his routine onto them)
on each dancer's own rig, so every dancer dances his moves with her own body.

    python3 pipeline/mocap/takes_to_dancers.py --artist content/artists/rob_hayes/artist.json \
        --dancers unreal/SourceArt/Characters/RobDancers --work <folder with each take's GEM-X npz> \
        --blender-python <python with bpy>

For every take named in a dancer routine of the artist's plans, writes <dancers>/Anims/A_<Dancer>_<Take>.fbx for each
SK_<Dancer>_UE4.fbx in the folder (mocap_to_clip.py from the same capture as the artist's clip, without his mic grip)
and adds it to that folder's clips.json. build_show.py --dancer-dir plays these on the dancers.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def mirrored_takes(art: dict) -> list[str]:
    takes = {t["name"] for t in json.loads((REPO / "content/artists" / art["slug"] / "takes.json").read_text())["takes"]}
    used = set()
    for sg in art["songs"]:
        plan = json.loads((REPO / "content/choreo" / art["slug"] / sg["plan"]).read_text())
        for s in plan["sections"]:
            for p in (s.get("dancers") or {}).get("routine") or []:
                if p["move"] in takes:
                    used.add(p["move"])
    return sorted(used)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artist", required=True, type=Path)
    ap.add_argument("--dancers", required=True, type=Path)
    ap.add_argument("--work", required=True, type=Path)
    ap.add_argument("--blender-python", required=True)
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    art = json.loads(a.artist.read_text())
    main_clips = json.loads((REPO / "unreal/SourceArt/Characters" / art["id"] / "Anims/clips.json").read_text())
    rigs = sorted(a.dancers.glob("SK_*_UE4.fbx"))
    out = a.dancers / "Anims"
    side = out / "clips.json"
    clips = json.loads(side.read_text()) if side.exists() else {}
    takes = mirrored_takes(art)
    print(f"{len(takes)} mirrored takes x {len(rigs)} dancers")
    for rig in rigs:
        who = rig.stem[3:-4]  # SK_RobDancer1_UE4 -> RobDancer1
        for t in takes:
            clip = f"A_{who}_{t}"
            npz = a.work / f"{t}.npz"
            if not npz.exists():
                print(f"{t}: no capture in {a.work}")
                continue
            if clip in clips and (out / f"{clip}.fbx").exists() and not a.force:
                continue
            subprocess.run([a.blender_python, str(REPO / "pipeline/mocap/mocap_to_clip.py"), "--npz", str(npz),
                            "--rig", str(rig), "--out", str(out / f"{clip}.fbx"), "--cache", f"/tmp/{clip}.npz", "--planted"],
                           check=True, stdout=subprocess.DEVNULL)
            src = main_clips.get(f"A_{art['id']}_{t}", {})
            clips[clip] = {**{k: v for k, v in src.items() if k != "source"},
                           "source": f"{src.get('source', t)}, on {who} (mirrors {art['name']})"}
            side.write_text(json.dumps(clips, indent=2, sort_keys=True) + "\n")
            print(f"{clip}")


if __name__ == "__main__":
    main()
