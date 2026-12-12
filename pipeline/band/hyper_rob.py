"""Rob Hayes for his set (Rob 2026-12-05): his Hyper3D Rodin Gen-2.5 High model in the set outfit, cleaned up in Blender.

    python pipeline/band/hyper_rob.py -- --prep <folder with rob_rig.fbx and rob_diffuse.png> [--no-moves]

Black taped-mesh jersey (AUTHORITY, 85; back "85 ROBHAYES" repainted from the product photo, which Rodin garbled),
black flared sweats, white sneakers, and his two TDZ Distribution iced pieces: the 2.5 in pendant on the 22 in chain
and the 3 in pendant on the 28 in chain (hyper_jewellery), and his Richard Mille on the left wrist (hyper_watch). Writes unreal/SourceArt/Characters/RobHayes/
SK_RobHayes_UE4.fbx (texture embedded, like Arizona's) and carries a set of Arizona's moves onto him.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hyper_jewellery as hj  # noqa: E402
import hyper_people as hp  # noqa: E402
import hyper_face as hf  # noqa: E402
import hyper_mic as hm  # noqa: E402
import hyper_watch as hw  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Characters/RobHayes"
AZ_ANIMS = REPO / "unreal/SourceArt/Characters/ArizonaRae/Anims"
OUTFIT = Path("/mnt/project-files/assets/rob-hayes/set-outfit")
HEIGHT = 1.727  # Rob 2026-12-06: 5 ft 8 in
# jersey_back.png (1400 px flat lay): back collar row, centre column, metres per pixel (flat-lay width = half his
# chest round), and the box round "85 ROBHAYES" with its card suits
BACK_PRINT = {"cx": 700.0, "top": 345.0, "k": 0.00083, "box": (530, 585, 900, 1005)}
# Arizona's moves that suit a male headliner working the stage (his own come later from his videos via onboard.py)
MOVES = ("Idle", "IdleBreathe", "Walk", "WalkStart", "WalkStop", "WalkTurn180", "WalkCircle", "StageWalk",
         "ConfidentStrut", "TurnLeft90", "TurnRight90", "FistPump", "ExcitedHype", "HappyBounce", "JoyJump",
         "ArmsWave", "HipHopArms", "HipHopBounce", "HipHopGroove", "HipHopStep", "HipHopHit", "HipHopTravel",
         "HipHopFootwork", "HipHopCombo", "HipHopDance", "HipHopFull", "Shuffle", "SlideStep", "StepTouch")


def write_clips(anims: Path, ident: str, names=MOVES):
    """clips.json for the moves carried over from Arizona (same timing, beat and travel as hers), so
    make_routines.py and build_show.py can use them."""
    import json
    az = json.loads((AZ_ANIMS / "clips.json").read_text())
    side = anims / "clips.json"
    have = json.loads(side.read_text()) if side.exists() else {}
    for n in names:
        src = az.get(f"A_ArizonaRae_{n}")
        if src and (anims / f"A_{ident}_{n}.fbx").exists():
            have[f"A_{ident}_{n}"] = dict(src, source=f"{src.get('source', '')} (from A_ArizonaRae_{n})")
    side.write_text(json.dumps(have, indent=2, sort_keys=True) + "\n")
    return side


def prep_rob(raw: Path, out: Path = OUT, moves=True, faces=200000):
    arm, mesh = hp.normalize(raw / "rob_rig.fbx", HEIGHT, faces)
    img = np.asarray(Image.open(raw / "rob_diffuse.png").convert("RGB")).astype(np.float32)
    p = dict(BACK_PRINT)
    n = hp.project(arm, mesh, img, OUTFIT / "jersey_back.png", "back", clear=True, hem_below_pelvis=0.05,
                   chest_half=0.2, **p)
    print(f"rob: back print on {n:,} texels")
    out.mkdir(parents=True, exist_ok=True)
    tex = out / "T_RobHayes.png"
    hp.save_texture(None, tex, img)
    nrm = out / "T_RobHayes_N.png"
    if (raw / "rob_normal.png").exists():
        hp.save_texture(raw / "rob_normal.png", nrm)
    m = hp.person_material("M_RobHayes", tex, nrm, roughness=0.7)
    mesh.data.materials.clear()
    mesh.data.materials.append(m)
    mesh.name = "SK_RobHayes"
    # longest chain first: the shorter one and its pendant then lie over it
    jewels = []
    for c, pd in sorted(hj.SET, reverse=True):
        jewels.append(hj.necklace(arm, mesh, hj.SRC / "chain.glb", hj.SRC / "pendant.glb", c, pd, f"Jewel_{c:g}in",
                                  under=jewels))
    jewels.append(hw.wear(arm, mesh))
    mic, grip = hm.hold(arm, mesh)  # his handheld mic, right hand; every clip keeps the hand closed on it
    jewels.append(mic)
    out.mkdir(parents=True, exist_ok=True)
    (out / "grip.json").write_text(json.dumps({"side": "r", "quats": grip}, indent=1) + "\n")
    # one skeletal mesh: body, M_Jewel_Chain, M_Jewel_Pendant and M_Watch slots
    bpy.ops.object.select_all(action="DESELECT")
    for o in (mesh, *jewels):
        o.select_set(True)
    bpy.context.view_layer.objects.active = mesh
    bpy.ops.object.join()
    print(f"rob: jaw {hf.add_jaw(arm, mesh)}")  # for lip sync (pipeline/show/lip_sync.py)
    sk = out / "SK_RobHayes_UE4.fbx"
    hp.export_person(arm, mesh, sk, embed=True)
    print(f"rob: {sk}")
    if not moves:
        return
    sys.path.insert(0, str(REPO / "pipeline/motion"))
    import retarget_rot as rr
    for name in MOVES:
        f = AZ_ANIMS / f"A_ArizonaRae_{name}.fbx"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = rr.load_rig(sk)
        clip = rr.retarget(rig, f, in_place=False)
        rr.write_fbx(rig, clip, out / "Anims" / f"A_RobHayes_{name}.fbx", name=f"A_RobHayes_{name}", grip=grip)
        print(f"rob: {name} {len(clip.quat)} frames")
    write_clips(out / "Anims", "RobHayes")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", type=Path, required=True)
    ap.add_argument("--no-moves", action="store_true")
    ap.add_argument("--out", type=Path, default=OUT, help="output folder (default the repo's RobHayes folder)")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(argv)
    prep_rob(a.prep, a.out, moves=not a.no_moves)


if __name__ == "__main__":
    main()
