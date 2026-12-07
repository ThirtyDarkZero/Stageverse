"""SM_SFX_Confetti.fbx: 600 paper squares (4 cm) for one confetti blaster; the material throws them (sv_sfx.py).

    <blender python> pipeline/show/sfx_meshes.py [--pieces 600]

Every square sits at the origin; UV0 is its corner (0..1), UV1 two random numbers (direction, spread), UV2 a third
(rise and spin) and its colour pick. The material reads those to fly each square on its own path, so one draw call
carries the whole burst.
"""
from __future__ import annotations

import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Production/SFX/SM_SFX_Confetti.fbx"


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    n = int(argv[argv.index("--pieces") + 1]) if "--pieces" in argv else 600
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rng = np.random.default_rng(85)
    s = 0.02  # half size, metres (a 4 cm square)
    verts, faces = [], []
    for i in range(n):
        k = 4 * i
        verts += [(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)]
        faces.append((k, k + 1, k + 2, k + 3))
    me = bpy.data.meshes.new("SM_SFX_Confetti")
    me.from_pydata(verts, [], faces)
    uv0 = me.uv_layers.new(name="UVMap")
    uv1 = me.uv_layers.new(name="Random")
    uv2 = me.uv_layers.new(name="Random2")
    r = rng.random((n, 3))
    corner = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for p in me.polygons:
        for j, li in enumerate(p.loop_indices):
            uv0.data[li].uv = corner[j]
            uv1.data[li].uv = (r[p.index, 0], r[p.index, 1])
            uv2.data[li].uv = (r[p.index, 2], 0.0)
    ob = bpy.data.objects.new("SM_SFX_Confetti", me)
    bpy.context.scene.collection.objects.link(ob)
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    OUT.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(OUT), use_selection=True, apply_scale_options="FBX_SCALE_ALL",
                             mesh_smooth_type="FACE", add_leaf_bones=False)
    print(f"{n} confetti squares -> {OUT}")


if __name__ == "__main__":
    main()
