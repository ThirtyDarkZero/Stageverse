"""Put a GEM-X capture (npz from gemx_to_npz.py) on a UE4-mannequin rig (Arizona Rae or the dancers) and write the
Unreal animation FBX plus the npz cache that make_routines / preview_routine read.

    <blender python> pipeline/mocap/mocap_to_clip.py --npz motion.npz --rig SK_ArizonaRae_UE4.fbx \
        --out A_ArizonaRae_Telephone.fbx [--cache cache/A_ArizonaRae_Telephone.npz] [--keep-travel] [--src-fbx soma.fbx]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy  # type: ignore

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "motion"))
import retarget_rot as rr  # noqa: E402
import soma_source  # noqa: E402


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--npz", required=True, type=Path)
    ap.add_argument("--rig", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--cache", type=Path)
    ap.add_argument("--keep-travel", action="store_true")
    ap.add_argument("--trim", type=int, nargs=2, help="first and last frame to keep (1-based)")
    ap.add_argument("--grip", type=Path, help="grip.json from the avatar build (e.g. Rob's hand on his mic)")
    ap.add_argument("--loop", type=int, metavar="N", help="walk/run cycles: blend the last N frames into the first "
                    "pose so the clip loops without a pop")
    ap.add_argument("--planted", action="store_true", help="feet stay on the floor every frame (Rob's performances)")
    ap.add_argument("--src-fbx", type=Path, help="also write the raw SOMA skeleton animation (debugging)")
    a = ap.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = rr.load_rig(a.rig)
    src = soma_source.build(a.npz)
    if a.src_fbx:
        for o in bpy.context.view_layer.objects:
            o.select_set(o is src)
        bpy.ops.export_scene.fbx(filepath=str(a.src_fbx), use_selection=True, object_types={"ARMATURE"},
                                 add_leaf_bones=False, bake_anim=True)
    clip = rr.retarget(rig, src, a.trim, not a.keep_travel, planted=a.planted,
                       mic=(json.loads(a.grip.read_text()).get("side", "r") if a.grip and a.grip.exists() else None))
    if a.loop:
        import numpy as np
        q, n = clip.quat, min(a.loop, len(clip.quat) - 1)
        for k in range(n):  # frame F-n+k moves toward frame 0 (the last frame becomes the first pose)
            i = len(q) - n + k
            w = (k + 1) / n
            w = w * w * (3 - 2 * w)
            q0 = np.where((q[i] * q[0]).sum(-1, keepdims=True) < 0, -q[0], q[0])
            m = (1 - w) * q[i] + w * q0
            q[i] = m / np.linalg.norm(m, axis=-1, keepdims=True)
            clip.loc[i] = (1 - w) * clip.loc[i] + w * clip.loc[0]
    print(f"CLIP {a.npz.name}: {len(clip.quat)} frames at {clip.fps:.2f} fps, travel {clip.stride_m:.2f} m")
    if a.cache:
        a.cache.parent.mkdir(parents=True, exist_ok=True)
        rr.save_npz(clip, a.cache)
    if a.out:
        grip = None
        if a.grip and a.grip.exists():

            grip = {b: tuple(q) for b, q in json.loads(a.grip.read_text())["quats"].items()}
        rr.write_fbx(rig, clip, a.out, a.out.stem, grip=grip)
        print(f"FBX -> {a.out}")


if __name__ == "__main__":
    main()
