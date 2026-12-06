"""Rob's iced chains and pendants (Hyper3D Rodin Gen-2.5 High), hung on his rigged model in Blender.

Rob 2026-12-05: two TDZ Distribution pendants, 2.5 in and 3 in, on two iced chains, 20 in and 22 in.

    python pipeline/band/hyper_jewellery.py -- --prep <folder with pendant.glb and chain.glb>

--prep shrinks the raw downloads (500k triangles each) to unreal/SourceArt/Characters/RobHayes/Source/{pendant,chain}.glb.
necklace() hangs the chain on him by simulation (drape) and bends Rodin's flat closed loop onto that path: the clasp
at the back, resting on his trapezius, the front falling down his chest onto the jersey as its real length and the
pendant's weight take it; the pendant hangs from a bail at the lowest point with its face out, leaning with his chest. Both are one object, skinned to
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
# Rob's set: (chain length, pendant height), inches; the shorter chain carries the smaller pendant.
# Rob 2026-12-06: "let them hang a little lower to the chest, extend the links" (was 20 in and 22 in), then from his
# reference photo: both lie together in a soft U across the upper chest, the pendants overlapping, not a deep V.
SET = ((22.0, 2.5), (26.0, 3.0))
STONE = 0.0025  # pave stone size, metres: one sparkle facet per stone
CHAIN_W = 0.018  # iced infinity/cross chain width across the crosses, metres (the infinity links are ~12 mm)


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


def prep(raw: Path, out: Path = SRC, tris=(("pendant", 90000), ("chain", 70000)), tex=2048):
    out.mkdir(parents=True, exist_ok=True)
    for name, n in tris:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob = _import(raw / f"{name}.glb")
        n0 = len(ob.data.polygons)
        d = ob.modifiers.new("dec", "DECIMATE")
        d.ratio = min(1.0, n / n0)
        bpy.ops.object.modifier_apply(modifier=d.name)
        for img in bpy.data.images:
            if img.size[0] > tex:
                img.scale(tex, tex)
                img.pack()
        bpy.ops.export_scene.gltf(filepath=str(out / f"{name}.glb"), use_selection=True, export_format="GLB",
                                  export_image_format="AUTO")
        print(f"jewel: {name} {n0:,} -> {len(ob.data.polygons):,} triangles")


def metal(ob, kind):
    """M_Jewel_<Kind>: Rodin's own colour and normal maps (the pave stones, settings and engraving) on polished white
    metal. Made once per kind and shared, so both chains carry one set of textures into the FBX."""
    name = f"M_Jewel_{kind}"
    m = bpy.data.materials.get(name)
    src = ob.active_material
    if m is None:
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Metallic"].default_value = 1.0
        b.inputs["Roughness"].default_value = 0.08
        imgs = {n.image.name: n.image for n in src.node_tree.nodes if n.type == "TEX_IMAGE" and n.image} if src else {}
        col = next((i for k, i in imgs.items() if "diffuse" in k), None)
        nrm = next((i for k, i in imgs.items() if "normal" in k), None)
        if col is not None:
            col.name = f"T_Jewel_{kind}"
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = col
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        else:
            b.inputs["Base Color"].default_value = (0.92, 0.92, 0.95, 1)
        if nrm is not None:
            nrm.name = f"T_Jewel_{kind}_N"
            nrm.colorspace_settings.name = "Non-Color"
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = nrm
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nt.links.new(t.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    ob.data.materials.clear()
    ob.data.materials.append(m)
    return m


def facet_uvs(ob, stone=STONE):
    """Second UV set, UVFacets: the first UVs scaled so one unit is one pave stone. Unreal's M_SV_Accessory (and the
    preview) give every cell of it its own tilted facet, so each stone catches the light on its own, like real ice."""
    me = ob.data
    uv = me.uv_layers[0]
    co = np.array([v.co[:] for v in me.vertices])
    w = u = 0.0
    for p in me.polygons:
        li = list(p.loop_indices)
        for a, b in zip(li, li[1:] + li[:1]):
            va, vb = me.loops[a].vertex_index, me.loops[b].vertex_index
            w += float(np.linalg.norm(co[va] - co[vb]))
            u += float(np.linalg.norm(np.subtract(uv.data[a].uv, uv.data[b].uv)))
    k = (w / max(u, 1e-9)) / stone  # stones per UV unit
    f = me.uv_layers.new(name="UVFacets")
    src = np.empty(len(me.loops) * 2, np.float32)
    uv.data.foreach_get("uv", src)
    f.data.foreach_set("uv", src * k)
    me.uv_layers.active_index = 0
    return k


def ice(mat, uv="UVFacets", tilt=0.3):
    """Blender stand-in for M_SV_Accessory: pave diamonds rather than chrome. A mirror metal goes black on a dark stage;
    real stones stay white because they scatter light back out of the facets. So: Rodin's white colour (brightened),
    part metal (the settings), diamond IOR 2.42, glossy, and a small random tilt per stone (UVFacets cell) so each
    one flashes on its own as he moves."""
    nt = mat.node_tree
    b = nt.nodes.get("Principled BSDF")
    if b is None:
        return
    b.inputs["Metallic"].default_value = 0.6
    b.inputs["Roughness"].default_value = 0.05
    if "IOR" in b.inputs:
        b.inputs["IOR"].default_value = 2.42
    for k in ("Specular IOR Level", "Specular"):
        if k in b.inputs:
            b.inputs[k].default_value = 1.0
            break
    col = b.inputs["Base Color"].links[0].from_socket if b.inputs["Base Color"].links else None
    if col is not None:
        br = nt.nodes.new("ShaderNodeBrightContrast")
        br.inputs["Bright"].default_value = 0.08
        br.inputs["Contrast"].default_value = 0.1
        nt.links.new(col, br.inputs["Color"])
        nt.links.new(br.outputs["Color"], b.inputs["Base Color"])
    tc = nt.nodes.new("ShaderNodeUVMap")
    tc.uv_map = uv
    vo = nt.nodes.new("ShaderNodeTexVoronoi")
    vo.inputs["Scale"].default_value = 1.0
    nt.links.new(tc.outputs["UV"], vo.inputs["Vector"])
    # random cell colour -> tangent-space normal (0.5 +- tilt/2, 0.5 +- tilt/2, 1)
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(vo.outputs["Color"], sep.inputs["Color"])
    comb = nt.nodes.new("ShaderNodeCombineColor")
    for i, ch in enumerate(("Red", "Green")):
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.5 - tilt / 2, 0.5 + tilt / 2
        nt.links.new(sep.outputs[ch], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], comb.inputs[ch])
    comb.inputs["Blue"].default_value = 1.0
    fn = nt.nodes.new("ShaderNodeNormalMap")
    fn.uv_map = uv
    nt.links.new(comb.outputs["Color"], fn.inputs["Color"])
    old = b.inputs["Normal"].links[0].from_socket if b.inputs["Normal"].links else None
    if old is not None:  # Rodin's normal (stone shapes) plus the facet tilt
        add = nt.nodes.new("ShaderNodeVectorMath")
        add.operation = "ADD"
        nt.links.new(old, add.inputs[0])
        nt.links.new(fn.outputs["Normal"], add.inputs[1])
        nz = nt.nodes.new("ShaderNodeVectorMath")
        nz.operation = "NORMALIZE"
        nt.links.new(add.outputs["Vector"], nz.inputs[0])
        nt.links.new(nz.outputs["Vector"], b.inputs["Normal"])
    else:
        nt.links.new(fn.outputs["Normal"], b.inputs["Normal"])


def _bvh(objs):
    """One BVH over several objects (world space, modifiers applied)."""
    dg = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for o in objs:
        e = o.evaluated_get(dg)
        me = e.to_mesh()
        off = len(verts)
        verts += [tuple(e.matrix_world @ v.co) for v in me.vertices]
        polys += [tuple(off + i for i in p.vertices) for p in me.polygons]
        e.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys)


def drape(arm, body, length, gap=0.005, n=240, pendant_g=25.0, chain_g=220.0, steps=1200, fric=0.5, under=()):
    """Hang a closed chain of the given length on him by simulation: a loop of beads (fixed spacing) dropped round
    the base of his neck, pulled down by gravity and by the pendant's weight at the front, pushed out of his body
    (jersey) and damped by friction where it touches. It comes to rest the way a real heavy chain does: on the
    trapezius at the back and sides, falling down his chest at the front.
    Returns (points (n, 3) evenly spaced, starting at the back centre and going round over his left shoulder first,
    the lowest front point, the BVH of his body)."""
    mw = arm.matrix_world
    neck = np.array(mw @ arm.data.bones["neck_01"].head_local)
    bvh = _bvh([body, *under])  # his body, and any chain already on him
    N = 160
    seg = length / N
    # start: the back half lying round the base of his neck (where the clasp sits), the rest of the length out in
    # front as a flat ellipse; gravity and the pendant then take the front down his chest
    c0 = neck + [0, 0.0, 0.01]

    def surf(t):
        d = Vector((math.cos(t), math.sin(t), 0.0))
        h = bvh.ray_cast(Vector(c0), d, 0.4)
        return (h[3] if h[0] is not None else 0.07) + gap

    tb = np.radians(np.linspace(0, 180, 61))
    back = np.array([c0 + np.array([math.cos(t), math.sin(t), 0]) * surf(t) for t in tb])
    ax, bx = surf(0.0), surf(math.pi)

    def curve(ry):
        tf = np.radians(np.linspace(180, 360, 61))[1:-1]
        cx = (ax - bx) / 2
        front = np.stack([c0[0] + cx + np.cos(tf) * (ax + bx) / 2, c0[1] + np.sin(tf) * ry,
                          np.full(len(tf), c0[2])], 1)
        return np.vstack([back, front])

    def perim(p):
        return float(np.linalg.norm(np.diff(np.vstack([p, p[:1]]), axis=0), axis=1).sum())
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if perim(curve(mid)) < length else (lo, mid)
    p = curve(lo)
    # bead 0 at the back centre (angle 90), then over his left shoulder (+x) first: walk the curve backwards
    i90 = 30
    p = np.roll(p[::-1], -(len(p) - 1 - i90), 0)
    closed = np.vstack([p, p[:1]])
    sl = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    u = np.linspace(0, sl[-1], N, endpoint=False)
    x = np.stack([np.interp(u, sl, closed[:, k]) for k in range(3)], 1)
    for i in range(N):  # anything that starts inside him goes out to his surface
        hit = bvh.find_nearest(Vector(x[i]))
        if hit[0] is not None and Vector(x[i] - np.array(hit[0])).dot(hit[1]) < gap:
            x[i] = np.array(hit[0] + hit[1] * gap)
    m = np.ones(N)
    front = N // 2
    # the pendant hangs off the front bead; its weight is spread over the beads either side (the bail slides a little),
    # so the chain lies in a soft U on his chest rather than a sharp V
    for j, f in ((-2, 0.15), (-1, 0.2), (0, 0.3), (1, 0.2), (2, 0.15)):
        m[(front + j) % N] += f * pendant_g / (chain_g / N)
    w = 1.0 / m
    prev = x.copy()
    dt, g = 1 / 240, np.array([0, 0, -9.81])
    for _ in range(steps):
        v = (x - prev) * 0.985
        prev = x.copy()
        x = x + v + g * dt * dt
        for _ in range(12):  # bead spacing
            d = np.roll(x, -1, 0) - x
            L = np.linalg.norm(d, axis=1, keepdims=True)
            corr = d * (1 - seg / np.maximum(L, 1e-9))
            wi, wj = w[:, None], np.roll(w, -1)[:, None]
            x = x + corr * (wi / (wi + wj))
            x = x - np.roll(corr * (wj / (wi + wj)), 1, 0)
        # he is near enough symmetric: keep the chain so (bead i mirrors bead N - i across his centre line)
        mir = x[(-np.arange(N)) % N].copy()
        mir[:, 0] = 2 * neck[0] - mir[:, 0]
        x = (x + mir) / 2
        for i in range(N):  # his body: push out, and friction where touching
            hit = bvh.find_nearest(Vector(x[i]), 0.05)
            if hit[0] is None:
                continue
            pn, nn = np.array(hit[0]), np.array(hit[1])
            dd = float((x[i] - pn) @ nn)
            if dd < gap:
                x[i] = x[i] + nn * (gap - dd)
                vt = x[i] - prev[i]
                vt -= nn * (vt @ nn)
                # behind his neck the chain grips the collar and skin (clasp end); in front it slides
                prev[i] = x[i] - vt * (0.0 if x[i, 1] > neck[1] else fric)
    bottom = x[front]
    closed = np.vstack([x, x[:1]])
    sl = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(closed, axis=0), axis=1))])
    u = np.linspace(0, sl[-1], n, endpoint=False)
    pts = np.stack([np.interp(u, sl, closed[:, k]) for k in range(3)], 1)
    return pts, bottom, bvh


def bend_chain(chain, pts, width=CHAIN_W):
    """Wrap the flat loop (in its x-z plane, thickness along y) onto the closed path pts. The clasp (top of the loop,
    +z) goes to pts[0], the back of the neck. The links keep the real chain's width (and thickness in proportion)
    whatever the length; along the chain they stretch to fill it, so a longer chain has longer links."""
    me = chain.data
    co = np.array([v.co[:] for v in me.vertices])
    c = co.mean(0)
    co -= c
    rho = np.hypot(co[:, 0], co[:, 2])
    r0 = float(np.median(rho))
    L = float(np.linalg.norm(np.diff(np.vstack([pts, pts[:1]]), axis=0), axis=1).sum())
    k = L / (2 * math.pi * r0)  # model units -> metres, along the chain
    lo, hi = np.percentile(rho, [2, 98])
    kc = width / (hi - lo)  # across the links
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
    new = P + out * ((rho - r0) * kc)[:, None] + nrm * (co[:, 1] * kc)[:, None]
    vol0 = _volume(me)
    me.vertices.foreach_set("co", new.ravel())
    me.update()
    if np.sign(_volume(me)) != np.sign(vol0):  # the wrap mirrored it: keep the faces pointing out
        me.flip_normals()
        me.update()
        print("jewel: chain faces flipped back outwards")
    return k


def _volume(me):
    co = np.array([v.co[:] for v in me.vertices])
    vol = 0.0
    for p in me.polygons:
        v = p.vertices
        for i in range(1, len(v) - 1):
            vol += float(np.dot(co[v[0]], np.cross(co[v[i]], co[v[i + 1]])))
    return vol / 6


def hang_pendant(pend, at, height, bvh, gap=0.004):
    """Scale the pendant to its height, face out (-y), hanging from a bail at `at`, leaning back onto his chest at the
    slope of the chest under it. Returns the bail ring."""
    co = np.array([v.co[:] for v in pend.data.vertices])
    lo, hi = co.min(0), co.max(0)
    k = height / (hi[2] - lo[2])
    bail = _bail(height)
    R, r = bail["R"], bail["r"]
    # hang from the top of the medallion on its centre line (the arrow tips stick up higher at the sides)
    cx = (lo[0] + hi[0]) / 2
    mid = co[np.abs(co[:, 0] - cx) < 0.08 * (hi[0] - lo[0])]
    top = np.array([cx, (lo[1] + hi[1]) / 2, mid[:, 2].max()])
    hang = np.asarray(at) - [0, 0, R * 1.6 + r * 0.5]  # the bail's bottom
    new = (co - top) * k
    # lean with the chest: tilt about x so the pendant's back follows the surface under it
    hit = bvh.ray_cast(Vector((at[0], at[1] - 0.5, at[2] - height / 2)), Vector((0, 1, 0)), 1.0)
    if hit[0] is not None:
        nrm = hit[1]
        a = math.atan2(nrm.z, -nrm.y)  # > 0 when his chest faces up and out
        rot = np.array(Matrix.Rotation(a, 3, "X"))
        new = new @ rot.T
    new += hang
    if hit[0] is not None:
        back = new[:, 1].max()
        new[:, 1] += (hit[0].y - gap) - back
    pend.data.vertices.foreach_set("co", new.ravel())
    pend.data.update()
    # the bail: a ring round the chain at `at`, its plane square to the chain (the chain runs along x there)
    ring = _torus(R, r)
    ring.location = Vector(np.asarray(at) - [0, 0, R * 0.6])
    return ring


def _bail(height):
    """Bail ring size for a pendant of this height: about a sixth of it, as on hip-hop pieces."""
    R = max(0.0035, height * 0.05)
    return {"R": R, "r": R * 0.32}


def _torus(R, r, n=32, m=12):
    """Iced ring with its axis along x; UVs (0..1 round each way) and UVFacets (one unit per stone)."""
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, n, endpoint=False), np.linspace(0, 2 * np.pi, m, endpoint=False))
    u, v = u.ravel(), v.ravel()
    x = r * np.sin(v)
    y = (R + r * np.cos(v)) * np.cos(u)
    z = (R + r * np.cos(v)) * np.sin(u)
    verts = np.stack([x, y, z], 1)
    faces = []
    for j in range(m):
        for i in range(n):
            a, b = j * n + i, j * n + (i + 1) % n
            c, d = ((j + 1) % m) * n + (i + 1) % n, ((j + 1) % m) * n + i
            faces.append((a, b, c, d))
    me = bpy.data.meshes.new("bail")
    me.from_pydata(verts.tolist(), [], faces)
    uvl = me.uv_layers.new(name="UVMap")
    fl = me.uv_layers.new(name="UVFacets")
    for p in me.polygons:
        for li, vi in zip(p.loop_indices, p.vertices):
            uu, vv = (vi % n) / n, (vi // n) / m
            uvl.data[li].uv = (uu, vv)
            fl.data[li].uv = (uu * 2 * np.pi * R / STONE, vv * 2 * np.pi * r / STONE)
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new("bail", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def necklace(arm, body, chain_glb, pendant_glb, chain_in, pendant_in, name, under=()):
    """One chain and pendant on him (rest pose), joined, skinned to spine_03; materials M_Jewel_Chain and
    M_Jewel_Pendant (Rodin's textures), plus UVFacets for the stone sparkle."""
    pts, bottom, bvh = drape(arm, body, chain_in * INCH, under=under)
    ch = _import(chain_glb)
    bend_chain(ch, pts)
    pe = _import(pendant_glb)
    ring = hang_pendant(pe, bottom, pendant_in * INCH, bvh)
    uvname = body.data.uv_layers[0].name if body.data.uv_layers else "UVMap"
    for ob, kind in ((ch, "Chain"), (pe, "Pendant")):
        ob.data.uv_layers[0].name = uvname
        facet_uvs(ob)
        metal(ob, kind)
    # the bail takes the chain's pave: its colour UVs all sit on the chain's texel nearest the hang point
    cco = np.array([v.co[:] for v in ch.data.vertices])
    vi = int(np.argmin(np.linalg.norm(cco - bottom, axis=1)))
    li = next(l.index for l in ch.data.loops if l.vertex_index == vi)
    uv0 = tuple(ch.data.uv_layers[0].data[li].uv)
    ring.data.uv_layers[0].name = uvname
    for d in ring.data.uv_layers[0].data:
        d.uv = uv0
    ring.data.materials.append(bpy.data.materials["M_Jewel_Chain"])
    bpy.ops.object.select_all(action="DESELECT")
    for o in (ch, pe, ring):
        o.select_set(True)
    bpy.context.view_layer.objects.active = ch
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.name = name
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
