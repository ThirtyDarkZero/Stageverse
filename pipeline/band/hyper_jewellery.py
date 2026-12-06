"""Rob's iced chains and pendants (Hyper3D Rodin Gen-2.5 High), hung on his rigged model in Blender.

Rob 2026-12-05: two TDZ Distribution pendants, 2.5 in and 3 in, on two iced chains, 20 in and 22 in.

    python pipeline/band/hyper_jewellery.py -- --prep <folder with pendant.glb and chain.glb>

--prep shrinks the raw downloads (500k triangles each) to unreal/SourceArt/Characters/RobHayes/Source/{pendant,chain}.glb.
necklace() then bends the chain (Rodin made it as a flat closed loop) round his neck: the clasp at the back, the back
and sides lying on the base of his neck, the front falling down his chest onto the jersey, as deep as its real
length allows; the pendant hangs from the lowest point with its face out. Both are one object, skinned to
spine_03 so they ride with his chest.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix, Vector  # type: ignore
from mathutils.bvhtree import BVHTree  # type: ignore

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "unreal/SourceArt/Characters/RobHayes/Source"
INCH = 0.0254
# Rob's set: (chain length, pendant height), inches; the shorter chain carries the smaller pendant
SET = ((20.0, 2.5), (22.0, 3.0))


def _import(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    ms = [o for o in new if o.type == "MESH"]
    for o in new:
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT")
    for m in ms:
        m.select_set(True)
    bpy.context.view_layer.objects.active = ms[0]
    if len(ms) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.parent = None
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return ob


def prep(raw: Path, out: Path = SRC, tris=(("pendant", 40000), ("chain", 60000))):
    out.mkdir(parents=True, exist_ok=True)
    for name, n in tris:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob = _import(raw / f"{name}.glb")
        n0 = len(ob.data.polygons)
        d = ob.modifiers.new("dec", "DECIMATE")
        d.ratio = min(1.0, n / n0)
        bpy.ops.object.modifier_apply(modifier=d.name)
        for img in bpy.data.images:
            if img.size[0] > 1024:
                img.scale(1024, 1024)
                img.pack()
        bpy.ops.export_scene.gltf(filepath=str(out / f"{name}.glb"), use_selection=True, export_format="GLB",
                                  export_image_format="JPEG", export_jpeg_quality=90)
        print(f"jewel: {name} {n0:,} -> {len(ob.data.polygons):,} triangles")


def metal(name="M_Jewel"):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.92, 0.92, 0.95, 1)
    b.inputs["Metallic"].default_value = 1.0
    b.inputs["Roughness"].default_value = 0.12
    return m


def _bezier(p0, p1, p2, n):
    t = np.linspace(0, 1, n)[:, None]
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * p1 + t ** 2 * p2


def _on_surface(bvh, pts, gap):
    """Lay each point on the body's front surface (plus gap), seen from in front."""
    out = pts.copy()
    for i, p in enumerate(pts):
        hit = bvh.ray_cast(Vector((p[0], p[1] - 0.5, p[2])), Vector((0, 1, 0)), 1.0)
        if hit[0] is not None:
            out[i, 1] = hit[0].y - gap  # lying on his chest, not floating in front of it
    return out


def drape(arm, body, length, gap=0.006, n=240):
    """Closed path of the given length round his neck: (points (n, 3) evenly spaced, starting at the back centre and
    going round over his left shoulder first), and the lowest front point."""
    mw = arm.matrix_world
    neck = np.array(mw @ arm.data.bones["neck_01"].head_local)
    bvh = BVHTree.FromObject(body, bpy.context.evaluated_depsgraph_get())

    top = neck + [0, 0, 0.03]  # the ring round his neck just above the collar and trapezius

    def ring(t0, t1, n):
        """Points round the neck at z top, angle t (0 = his left, +x; 90 = the back, +y), each laid on the surface
        found by a ray from the neck's centre outwards."""
        out = []
        for t in np.radians(np.linspace(t0, t1, n)):
            d = Vector((math.cos(t), math.sin(t), 0.0))
            hit = bvh.ray_cast(Vector(top), d, 0.4)
            r = (hit[3] if hit[0] is not None else 0.08) + gap
            out.append(top + np.array(d) * r)
        return np.array(out)

    back_l, back_r = ring(90, -25, 30), ring(205, 90, 30)
    sl, sr = back_l[-1], back_r[0]

    def path(depth):
        bottom = np.array([top[0], top[1] - 0.15, top[2] - depth])
        b = _bezier(sl, np.array([sl[0] * 0.8, sl[1] - 0.06, sl[2] - depth * 0.6]), bottom, 60)
        c = _bezier(bottom, np.array([sr[0] * 0.8, sr[1] - 0.06, sr[2] - depth * 0.6]), sr, 60)
        front = np.concatenate([b[1:], c[1:-1]])
        front = _on_surface(bvh, front, gap)
        return np.concatenate([back_l, front, back_r[:-1]])

    def perim(p):
        return float(np.linalg.norm(np.diff(np.vstack([p, p[:1]]), axis=0), axis=1).sum())
    lo, hi = 0.0, 0.6
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if perim(path(mid)) < length else (lo, mid)
    p = path(lo)
    seg = np.linalg.norm(np.diff(np.vstack([p, p[:1]]), axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    u = np.linspace(0, s[-1], n, endpoint=False)
    closed = np.vstack([p, p[:1]])
    pts = np.stack([np.interp(u, s, closed[:, k]) for k in range(3)], 1)
    return pts, pts[np.argmin(pts[:, 2])], bvh


def bend_chain(chain, pts):
    """Wrap the flat loop (in its x-z plane, thickness along y) onto the closed path pts. The clasp (top of the loop,
    +z) goes to pts[0], the back of the neck."""
    me = chain.data
    co = np.array([v.co[:] for v in me.vertices])
    c = co.mean(0)
    co -= c
    rho = np.hypot(co[:, 0], co[:, 2])
    r0 = float(np.median(rho))
    L = float(np.linalg.norm(np.diff(np.vstack([pts, pts[:1]]), axis=0), axis=1).sum())
    k = L / (2 * math.pi * r0)  # model units -> metres
    theta = np.arctan2(co[:, 2], co[:, 0])
    u = ((math.pi / 2 - theta) / (2 * math.pi)) % 1.0  # 0 at the clasp, going round
    n = len(pts)
    f = u * n
    i0 = np.floor(f).astype(int) % n
    i1 = (i0 + 1) % n
    w = (f - np.floor(f))[:, None]
    P = pts[i0] * (1 - w) + pts[i1] * w
    T = pts[i1] - pts[i0]
    T /= np.linalg.norm(T, axis=1, keepdims=True)
    centre = pts.mean(0)
    out = P - centre  # in the loop's plane, away from its middle
    out -= T * (out * T).sum(1, keepdims=True)
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    nrm = np.cross(T, out)
    new = P + out * ((rho - r0) * k)[:, None] + nrm * (co[:, 1] * k)[:, None]
    me.vertices.foreach_set("co", new.ravel())
    me.update()
    return k


def hang_pendant(pend, at, height, bvh, gap=0.004):
    """Scale the pendant to its height, face out (-y), its top (the bail) at `at`, its back on his chest."""
    co = np.array([v.co[:] for v in pend.data.vertices])
    lo, hi = co.min(0), co.max(0)
    k = height / (hi[2] - lo[2])
    top = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2]])
    new = (co - top) * k + np.asarray(at) + [0, 0, 0.004]
    hit = bvh.ray_cast(Vector((at[0], at[1] - 0.5, at[2] - height / 2)), Vector((0, 1, 0)), 1.0)
    if hit[0] is not None:
        back = new[:, 1].max()
        new[:, 1] += (hit[0].y - gap) - back
    pend.data.vertices.foreach_set("co", new.ravel())
    pend.data.update()


def necklace(arm, body, chain_glb, pendant_glb, chain_in, pendant_in, name):
    """One chain and pendant on him (rest pose), joined, skinned to spine_03, material M_Jewel."""
    pts, bottom, bvh = drape(arm, body, chain_in * INCH)
    ch = _import(chain_glb)
    bend_chain(ch, pts)
    pe = _import(pendant_glb)
    hang_pendant(pe, bottom, pendant_in * INCH, bvh)
    bpy.ops.object.select_all(action="DESELECT")
    ch.select_set(True)
    pe.select_set(True)
    bpy.context.view_layer.objects.active = ch
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = name
    ob.data.materials.clear()
    ob.data.materials.append(metal())
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    vg = ob.vertex_groups.new(name="spine_03")
    vg.add(list(range(len(ob.data.vertices))), 1.0, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    print(f"jewel: {name} {chain_in:g} in chain, {pendant_in:g} in pendant, bottom at z {bottom[2]:.3f}")
    return ob


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", type=Path, required=True)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    prep(ap.parse_args(argv).prep)


if __name__ == "__main__":
    main()
