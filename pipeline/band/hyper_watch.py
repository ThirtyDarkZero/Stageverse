"""Rob's watch (Hyper3D Rodin Gen-2.5 Max from the product photos), worn on his left wrist.

Rob 2026-12-06: "add this watch to my wrist ultra realistic brand name included": Richard Mille RM011 Felipe Massa
"Black Knight": black carbon TPT tonneau case, red flange and rubber strap. The brand is part of the dial texture, as
he asked; that is a third-party mark, so check it before any public video.

    python pipeline/band/hyper_watch.py -- --prep <folder with watch.glb>

--prep shrinks the raw download (500k triangles, 6K colour) to unreal/SourceArt/Characters/RobHayes/Source/watch.glb.
wear() sizes it to the real case (49.9 mm from 12 to 6), threads his left forearm through the strap, dial on the back
of the wrist, just above the wrist bone, and skins it to lowerarm_l (with a little of hand_l).
Model axes (Rodin's output): dial towards -y, 12 o'clock +z, the strap loop round the x axis.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix, Vector  # type: ignore
from mathutils.bvhtree import BVHTree  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hyper_jewellery as hj  # noqa: E402

SRC = hj.SRC
CASE_MM = 49.9  # RM011 case, 12 to 6


def prep(raw: Path, out: Path = SRC, tris=60000, tex=4096):
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = hj._import(raw / "watch.glb")
    n0 = len(ob.data.polygons)
    d = ob.modifiers.new("dec", "DECIMATE")
    d.ratio = min(1.0, tris / n0)
    bpy.ops.object.modifier_apply(modifier=d.name)
    for img in bpy.data.images:
        lim = tex if "diffuse" in img.name else 2048
        if img.size[0] > lim:
            img.scale(lim, lim)
            img.pack()
    bpy.ops.export_scene.gltf(filepath=str(out / "watch.glb"), use_selection=True, export_format="GLB",
                              export_image_format="AUTO")
    print(f"watch: {n0:,} -> {len(ob.data.polygons):,} triangles")


def _hole(co):
    """Centre (y, z) of the strap loop's opening, seen along x: the point of the mid slice farthest from any of it."""
    s = co[np.abs(co[:, 0] - np.median(co[:, 0])) < 0.15 * np.ptp(co[:, 0])][:, 1:]
    lo, hi = s.min(0), s.max(0)
    best, bc = -1.0, None
    for y in np.linspace(lo[0], hi[0], 60):
        for z in np.linspace(lo[1], hi[1], 60):
            d = np.min(np.hypot(s[:, 0] - y, s[:, 1] - z))
            if d > best:
                best, bc = d, np.array([y, z])
    return bc, best


def material(ob):
    """M_Watch: Rodin's colour and normal maps; carbon and rubber are not metal."""
    m = bpy.data.materials.get("M_Watch") or bpy.data.materials.new("M_Watch")
    src = ob.active_material
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Metallic"].default_value = 0.0
    b.inputs["Roughness"].default_value = 0.35
    imgs = {n.image.name: n.image for n in src.node_tree.nodes if n.type == "TEX_IMAGE" and n.image} if src else {}
    for k, im in imgs.items():
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = im
        if "diffuse" in k:
            im.name = "T_Watch"
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        elif "normal" in k:
            im.name = "T_Watch_N"
            im.colorspace_settings.name = "Non-Color"
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(t.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    ob.data.materials.clear()
    ob.data.materials.append(m)
    return m


def wear(arm, body, glb: Path = SRC / "watch.glb", side="l", up_arm=0.03, name="Watch"):
    ob = hj._import(glb)
    me = ob.data
    co = np.array([v.co[:] for v in me.vertices])
    # real size from the case: the front-most slab (dial side, -y) is the case, its z extent is 12 to 6
    ymin, ymax = co[:, 1].min(), co[:, 1].max()
    case = co[co[:, 1] < ymin + 0.12 * (ymax - ymin)]
    k = CASE_MM / 1000 / np.ptp(case[:, 2])
    hole, rad = _hole(co)
    centre = np.array([np.median(co[:, 0]), hole[0], hole[1]])
    co = (co - centre) * k  # metres, wrist axis through the origin along x
    # his forearm: axis elbow -> wrist, the back of the wrist (dorsal) from the thumb's side
    mw = arm.matrix_world
    elbow = np.array(mw @ arm.data.bones[f"lowerarm_{side}"].head_local)
    wrist = np.array(mw @ arm.data.bones[f"hand_{side}"].head_local)
    thumb = np.array(mw @ arm.data.bones[f"thumb_01_{side}"].head_local)
    a = wrist - elbow
    a /= np.linalg.norm(a)
    t = thumb - wrist
    t -= a * (t @ a)
    t /= np.linalg.norm(t)
    dorsal = -np.cross(a, t) if side == "l" else np.cross(a, t)
    at = wrist - a * up_arm
    # model axes -> his arm: x along the forearm, -y (dial) to the back of the wrist, z completes it
    Zw = np.cross(a, -dorsal)
    # fit the strap snug to his wrist, angle by angle round the forearm: each part of the strap keeps its own thickness
    # but its inside face sits 1.5 mm off his skin; the case stays rigid and real-size, its back resting on the wrist
    bvh = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())
    nb = 48
    phis = (np.arange(nb) + 0.5) / nb * 2 * math.pi - math.pi

    def skin(phi):
        d = math.cos(phi) * -dorsal + math.sin(phi) * Zw
        h = bvh.ray_cast(Vector(at), Vector(d), 0.12)  # from inside his forearm out to the skin
        return h[3] if h[0] is not None else None
    rs = np.array([skin(p) or np.nan for p in phis])
    rs = np.where(np.isnan(rs), np.nanmedian(rs), rs)
    phi = np.arctan2(co[:, 2], co[:, 1])
    r = np.hypot(co[:, 1], co[:, 2])
    bins = np.clip(((phi + math.pi) / (2 * math.pi) * nb).astype(int), 0, nb - 1)
    r_in = np.array([np.percentile(r[bins == i], 3) if np.any(bins == i) else np.nan for i in range(nb)])
    r_in = np.where(np.isnan(r_in), np.nanmedian(r_in), r_in)
    dphi = np.abs((phi - math.pi + math.pi) % (2 * math.pi) - math.pi)  # angle from the dial side (-y)
    ws = np.clip((dphi - 0.85) / 0.35, 0.0, 1.0)  # 0 = case (rigid), 1 = strap (fitted)
    fit_r = rs[bins] + 0.0015 + (r - r_in[bins])
    fitted = co.copy()
    fitted[:, 1] = np.cos(phi) * fit_r
    fitted[:, 2] = np.sin(phi) * fit_r
    case_back = r_in[int((math.pi + math.pi) / (2 * math.pi) * nb) % nb]  # at phi = pi (the -y side)
    dorsal_skin = skin(math.pi)
    shift = ((dorsal_skin or case_back) + 0.0015) - case_back
    moved = co.copy()
    moved[:, 1] -= shift  # out along -y, the back of the wrist
    co = moved * (1 - ws[:, None]) + fitted * ws[:, None]
    print(f"watch: wrist {np.min(rs) * 1000:.0f}-{np.max(rs) * 1000:.0f} mm from its axis, strap fitted all round")
    X = a
    Ym = -dorsal
    Z = Zw
    R = np.stack([X, Ym, Z], 1)
    world = co @ R.T + at
    me.vertices.foreach_set("co", world.ravel())
    me.update()
    material(ob)
    ob.name = name
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    for bone, wgt in ((f"lowerarm_{side}", 0.8), (f"hand_{side}", 0.2)):
        ob.vertex_groups.new(name=bone).add(list(range(len(me.vertices))), wgt, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    print(f"watch: on {side} wrist, case {CASE_MM} mm, scale {k:.4f} m per model unit")
    return ob


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", type=Path, required=True)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    prep(ap.parse_args(argv).prep)


if __name__ == "__main__":
    main()
