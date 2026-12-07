"""Rob Hayes's four dancers (Rob 2026-12-06): Hyper3D Rodin Gen-2.5 Max models, cleaned up in Blender.

    python pipeline/band/hyper_dancers.py -- --prep <folder with d<N>_rig.fbx, d<N>_diffuse.png, d<N>_normal.png>
                                            [--only 1 3] [--no-moves]

Each dancer is an original woman (not the retail models in Rob's outfit photos) in one of his four black looks
(photos in /mnt/project-files/assets/rob-hayes/dancers/), pictured in an A-pose with Higgsfield and modelled by Rodin:
  1 flocked-velvet burnout jumpsuit, plunging neckline
  2 strapless sweetheart jumpsuit, separate lace sleeves, lace side panels
  3 crochet-lace catsuit, flared cuffs, over an opaque base
  4 floral-lace catsuit with a satin wrap mini-skirt
Writes unreal/SourceArt/Characters/RobDancers/SK_RobDancer<N>_UE4.fbx (texture embedded) and carries Rob's stage
moves (hyper_rob.MOVES, from Arizona's clips) onto each as A_RobDancer<N>_*.
"""
from __future__ import annotations

import sys
from pathlib import Path

import bpy  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hyper_people as hp  # noqa: E402
import hyper_rob as hr  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Characters/RobDancers"
# dancer: (look, height in metres, in heels)
DANCERS = {1: ("velvet jumpsuit", 1.70), 2: ("strapless lace-sleeve jumpsuit", 1.72),
           3: ("crochet-lace catsuit", 1.74), 4: ("lace catsuit, satin wrap skirt", 1.71)}


def prep_dancer(raw: Path, n: int, out: Path = OUT, moves=True, faces=150000):
    look, h = DANCERS[n]
    name = f"RobDancer{n}"
    arm, mesh = hp.normalize(raw / f"d{n}_rig.fbx", h, faces)
    hp.tuck_flaps(arm, mesh)
    hp.reweight(arm, mesh)
    out.mkdir(parents=True, exist_ok=True)
    tex, nrm = out / f"T_{name}.png", out / f"T_{name}_N.png"
    hp.save_texture(raw / f"d{n}_diffuse.png", tex)
    if (raw / f"d{n}_normal.png").exists():
        hp.save_texture(raw / f"d{n}_normal.png", nrm)
    m = hp.person_material(f"M_{name}", tex, nrm)
    mesh.data.materials.clear()
    mesh.data.materials.append(m)
    mesh.name = f"SK_{name}"
    sk = out / f"SK_{name}_UE4.fbx"
    hp.export_person(arm, mesh, sk, embed=True)
    print(f"dancer {n} ({look}): {sk}")
    if not moves:
        return
    sys.path.insert(0, str(REPO / "pipeline/motion"))
    import retarget_rot as rr
    for mv in hr.MOVES:
        f = hr.AZ_ANIMS / f"A_ArizonaRae_{mv}.fbx"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = rr.load_rig(sk)
        clip = rr.retarget(rig, f, in_place=False)
        rr.write_fbx(rig, clip, out / "Anims" / f"A_{name}_{mv}.fbx", name=f"A_{name}_{mv}")
    hr.write_clips(out / "Anims", name)
    print(f"dancer {n}: {len(hr.MOVES)} moves")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", type=Path, required=True)
    ap.add_argument("--only", nargs="*", type=int, default=())
    ap.add_argument("--no-moves", action="store_true")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(argv)
    for n in DANCERS:
        if a.only and n not in a.only:
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        prep_dancer(a.prep, n, moves=not a.no_moves)


if __name__ == "__main__":
    main()
