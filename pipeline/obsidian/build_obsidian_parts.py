"""The Obsidian V8 in real parts (Blender, bpy + numpy): one mesh, one material slot per finish.

The body is a Hyper3D Rodin Gen-2.5 High model made from the design sheets' own views (kept in the project files,
not in the repo). It arrives as one closed surface with one baked texture. This turns it into a car that can be
painted and trimmed part by part, in Twinmotion or in the game:

  shape    Nose to +X, Z up, origin on the ground under the middle. Sized to the sheet: 164 x 74 x 43 in with a
           105 in wheelbase. The length is re-proportioned as build_obsidian_reveal.py does it (the wheels move
           apart while each wheel and its arch keeps its shape).
  parts    Every triangle goes to one finish, read from the generated colours and from where it sits on the car:
           Paint, Carbon (splitter, sills, diffuser, vents), Glass, LampWhite, LampRed, Badge, Bronze, and per
           wheel Tyre, Rim, Caliper. Speckle is cleaned by a vote among neighbouring triangles.
  export   FBX with those slots (V8_<finish>), box-projected UVs at 1 unit = 1 m so tiling materials (carbon
           weave, leather) keep one scale over the whole car, plus a json of sizes and each finish's share.

    bpyenv/bin/python -I pipeline/obsidian/build_obsidian_parts.py --glb <body.glb> --out <dir> [--debug <png>] [--review <png>]
        [--game unreal/SourceArt/Obsidian]
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_obsidian_capture import L, W, H, WB, say  # noqa: E402
from build_obsidian_reveal import axle, reproportion  # noqa: E402

FINISH = {   # name: (base colour, roughness, metallic, alpha) - the starting look; the real finish is chosen later
    "Paint": ((0.014, 0.014, 0.016), 0.42, 0.0, 1.0), "Carbon": ((0.008, 0.008, 0.009), 0.55, 0.0, 1.0),
    "Glass": ((0.01, 0.012, 0.015), 0.04, 0.0, 0.5), "LampWhite": ((0.95, 0.97, 1.0), 0.2, 0.0, 1.0),
    "LampRed": ((0.9, 0.03, 0.02), 0.2, 0.0, 1.0), "Badge": ((0.78, 0.56, 0.28), 0.25, 1.0, 1.0),
    "Bronze": ((0.62, 0.42, 0.2), 0.3, 1.0, 1.0), "Tyre": ((0.015, 0.015, 0.015), 0.85, 0.0, 1.0),
    "Rim": ((0.03, 0.03, 0.032), 0.3, 0.8, 1.0), "Caliper": ((0.75, 0.52, 0.12), 0.35, 0.6, 1.0),
    # the engine cover's glass stays dark (nothing is modelled under it); the cabin: jet black and saddle tan
    "GlassDark": ((0.01, 0.012, 0.015), 0.04, 0.0, 1.0), "Interior": ((0.012, 0.012, 0.013), 0.6, 0.0, 1.0),
    "Leather": ((0.42, 0.25, 0.13), 0.55, 0.0, 1.0), "Screen": ((0.02, 0.05, 0.09), 0.2, 0.0, 1.0),
}
ORDER = list(FINISH)
RIM_SHARE = 0.75          # rim radius over tyre radius (20 and 21 in rims in low-profile tyres)
CABIN_BACK_X = -0.40      # glass behind this is the engine cover's
BORDER_RINGS = 60         # how far the vote that smooths the borders between finishes reaches, in triangles
TYRE_W = (0.30, 0.37)     # tyre widths front, rear (275 and 345 section), with a little room, m


def read(glb):
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    ob = next(o for o in bpy.data.objects if o.type == "MESH")
    me = ob.data
    me.transform(ob.matrix_world)
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    t = np.empty(len(me.polygons) * 3, np.int32)
    me.polygons.foreach_get("vertices", t)
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers[0].data.foreach_get("uv", uv)
    img = next(i for i in bpy.data.images if "diffuse" in i.name)
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return v.reshape(-1, 3).astype(np.float64), t.reshape(-1, 3), uv.reshape(-1, 3, 2), px.reshape(h, w, 4)[..., :3]


def face_colour(uv, px):
    """Each triangle's generated colour: the middle of its three corners and centre."""
    h, w = px.shape[:2]
    pts = np.concatenate([uv, uv.mean(1, keepdims=True)], 1)
    c = px[np.clip((pts[..., 1] * h).astype(int), 0, h - 1), np.clip((pts[..., 0] * w).astype(int), 0, w - 1)]
    return np.median(c, 1)


def shape(v, t, col, nose_axis):
    ax, sign = "xyz".index(nose_axis[-1]), -1.0 if nose_axis.startswith("-") else 1.0
    other = 1 - ax
    v = np.c_[sign * v[:, ax], (-sign if ax == 1 else sign) * v[:, other], v[:, 2]]
    v[:, 0] -= (v[:, 0].max() + v[:, 0].min()) / 2
    v[:, 2] -= v[:, 2].min()
    v *= L / np.ptp(v[:, 0])
    low = v[:, 2] < 0.55                                   # below the door mirrors
    v[:, 1] -= (np.percentile(v[low, 1], 99.9) + np.percentile(v[low, 1], 0.1)) / 2
    before = {"size": np.ptp(v, 0).round(3).tolist()}
    # wheels: the black, flat-sided ring of each tyre's outer wall, then a circle through the tread
    c = v[t].mean(1)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    lum = col @ [0.2126, 0.7152, 0.0722]
    wheels = {}
    for name, sx in (("front", 1), ("rear", -1)):
        fits = []
        for sy in (1, -1):
            wall = (np.sign(c[:, 0]) == sx) & (c[:, 1] * sy > 0.70) & (np.abs(n[:, 1]) > 0.85) & (lum < 0.05) & (c[:, 2] < 0.8)
            x0 = float(np.median(c[wall, 0]))
            tread = (np.abs(v[:, 0] - x0) < 0.5) & (v[:, 1] * sy > 0.62) & (v[:, 2] < 0.8)
            near = v[tread]
            r = np.hypot(near[:, 0] - x0, near[:, 2] - np.median(c[wall, 2]))
            fits.append(axle(near[r > 0.22][:, [0, 2]], x0))
        wheels[name] = np.mean(fits, 0)
    ax_r, ax_f = wheels["rear"][0], wheels["front"][0]
    before.update(wheelbase=round(float(ax_f - ax_r), 3), front_overhang=round(float(v[:, 0].max() - ax_f), 3),
                  rear_overhang=round(float(ax_r - v[:, 0].min()), 3),
                  wheel_radius=[round(float(wheels[k][2]), 3) for k in ("front", "rear")])
    kz = H / np.ptp(v[:, 2])
    ky = W / (np.percentile(v[low, 1], 99.9) - np.percentile(v[low, 1], 0.1))
    x_new, k = reproportion(v[:, 0], v[:, 0].max(), v[:, 0].min(), ax_f, ax_r, kz)
    axles = reproportion(np.array([ax_r, ax_f]), v[:, 0].max(), v[:, 0].min(), ax_f, ax_r, kz)[0]
    v = np.c_[x_new, v[:, 1] * ky, v[:, 2] * kz]
    meta = {"generated_m": before,
            "stretch": {"rear_overhang": round(float(k[0]), 3), "between_wheels": round(float(k[1]), 3),
                        "front_overhang": round(float(k[2]), 3), "width": round(float(ky), 3), "height_and_wheels": round(float(kz), 3)},
            "axles": {"front": [float(axles[1]), float(wheels["front"][1] * kz), float(wheels["front"][2] * kz)],
                      "rear": [float(axles[0]), float(wheels["rear"][1] * kz), float(wheels["rear"][2] * kz)]}}
    say(f"shape: generated {before['size']} m, wheelbase {before['wheelbase']}, overhangs {before['front_overhang']} / "
        f"{before['rear_overhang']}, wheels {before['wheel_radius']}")
    say(f"shape: now {np.ptp(v[:, 0]):.3f} x {np.ptp(v[v[:, 2] < 0.55 * kz, 1]):.3f} x {v[:, 2].max():.3f} m, wheelbase "
        f"{axles[1] - axles[0]:.3f}, wheels r {meta['axles']['front'][2]:.3f} / {meta['axles']['rear'][2]:.3f}; stretch {meta['stretch']}")
    return v, meta


def neighbours(v, t):
    """For each triangle, the triangles across its three edges (-1 where there is none), seams welded by position."""
    key = np.round(v / 2e-5).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    w = inv.ravel()[t]
    e = np.sort(np.stack([w[:, [0, 1]], w[:, [1, 2]], w[:, [2, 0]]], 1).reshape(-1, 2), 1)
    code = e[:, 0].astype(np.int64) * (int(w.max()) + 1) + e[:, 1]
    order = np.argsort(code, kind="stable")
    sc = code[order]
    same = sc[1:] == sc[:-1]
    nb = np.full(len(code), -1, np.int64)
    a, b = order[:-1][same], order[1:][same]
    nb[a], nb[b] = b // 3, a // 3
    return nb.reshape(-1, 3)


def parts(v, t, col, meta):
    """-> the finish index of every triangle."""
    c = v[t].mean(1)
    n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    lum = col @ [0.2126, 0.7152, 0.0722]
    r_, g_, b_ = col[:, 0], col[:, 1], col[:, 2]
    red = (r_ > 0.30) & (r_ > 2.2 * g_)
    warm = (r_ > 0.32) & (g_ > 0.18) & (b_ < 0.6 * g_) & ~red
    white = (lum > 0.55) & ((col.max(1) - col.min(1)) < 0.2)
    black = lum < 0.045
    f = np.full(len(t), ORDER.index("Paint"))
    hw = np.percentile(np.abs(v[v[:, 2] < 0.55, 1]), 99.9)
    # the glass house: the generated glass is a dark grey, a shade above the black of the vents and aero, so it is
    # found by where it is: above the belt line, between the screen base and the rear bulkhead, inside the mirrors
    house = (lum < 0.09) & (c[:, 2] > 0.66) & (c[:, 0] > -0.80) & (c[:, 0] < 1.20) & (np.abs(c[:, 1]) < hw - 0.02)
    f[black] = ORDER.index("Carbon")
    f[house] = ORDER.index("Glass")
    f[red] = ORDER.index("LampRed")
    f[white & (c[:, 0] > 0.9)] = ORDER.index("LampWhite")
    f[white & (c[:, 0] <= 0.9)] = ORDER.index("Badge")
    f[warm] = ORDER.index("Bronze")
    inwheel = np.zeros(len(t), bool)
    for k, name in enumerate(("front", "rear")):
        ax_, cz, R = meta["axles"][name]
        rr = np.hypot(c[:, 0] - ax_, c[:, 2] - cz)
        for sy in (1, -1):
            m = (rr < R * 1.03) & (c[:, 1] * sy > hw - TYRE_W[k] - 0.04) & (c[:, 1] * sy < hw + 0.06)
            inwheel |= m
            f[m & (rr >= R * RIM_SHARE) & (lum < 0.07)] = ORDER.index("Tyre")     # the arch lip above it stays paint
            f[m & (rr < R * RIM_SHARE)] = ORDER.index("Rim")
            f[m & (rr < R * RIM_SHARE) & warm] = ORDER.index("Caliper")
            f[m & (rr < R * 0.16) & warm] = ORDER.index("Bronze")
    # tidy: a triangle takes the finish most of its neighbours have (twice), lamps and badges left as found
    nb = neighbours(v, t)
    keep = np.isin(f, [ORDER.index(x) for x in ("LampRed", "LampWhite", "Badge", "Bronze", "Caliper")])
    for _ in range(3):
        fn = np.where(nb >= 0, f[np.maximum(nb, 0)], -1)
        agree = (fn[:, 0] == fn[:, 1]) | (fn[:, 0] == fn[:, 2])
        maj = np.where(agree, fn[:, 0], np.where(fn[:, 1] == fn[:, 2], fn[:, 1], -2))
        change = (maj >= 0) & (maj != f) & ~keep & ~np.isin(maj, [ORDER.index(x) for x in ("LampRed", "LampWhite", "Badge", "Bronze", "Caliper")])
        f = np.where(change, maj, f)
    # shut lines and creases were generated dark, which reads as ragged threads of trim along every panel gap:
    # trim and glass keep only the patches at least a few triangles wide; the threads go back to paint
    for name, rounds in (("Carbon", 3), ("Glass", 3)):
        k = ORDER.index(name)
        m = (f == k) & ~inwheel
        core = m.copy()
        for _ in range(rounds):
            core &= np.where(nb >= 0, core[np.maximum(nb, 0)], True).all(1)
        for _ in range(rounds + 1):
            core |= np.where(nb >= 0, core[np.maximum(nb, 0)], False).any(1) & m
        f[m & ~core] = ORDER.index("Paint")
    # clean borders: each of the three big finishes is spread over a few rings of neighbours and every body triangle
    # takes the strongest, so paint, trim and glass meet along a smooth line, not a saw edge
    from scipy import sparse
    n = len(t)
    rows = np.repeat(np.arange(n), 3)
    ok = nb.ravel() >= 0
    adj = sparse.coo_matrix((np.ones(ok.sum()), (rows[ok], nb.ravel()[ok])), (n, n)).tocsr()
    avg = sparse.diags(1.0 / np.maximum(adj.sum(1).A1, 1)) @ adj
    big = [ORDER.index(x) for x in ("Paint", "Carbon", "Glass")]
    body = np.isin(f, big) & ~inwheel
    score = np.stack([(f == k).astype(np.float64) for k in big], 1)
    for _ in range(BORDER_RINGS):
        score = 0.5 * score + 0.5 * (avg @ score)
    f[body] = np.array(big)[np.argmax(score[body], 1)]
    f[(f == ORDER.index("Glass")) & (c[:, 0] < CABIN_BACK_X)] = ORDER.index("GlassDark")
    return f, inwheel


def weld(v, t):
    """-> for each vertex its welded point, and the welded points' neighbour-average matrix (rows sum to 1)."""
    from scipy import sparse
    key = np.round(v / 2e-5).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    n = int(inv.max()) + 1
    w = inv[t]
    a = np.concatenate([w[:, [0, 1]], w[:, [1, 2]], w[:, [2, 0]]])
    adj = sparse.coo_matrix((np.ones(len(a) * 2), (np.r_[a[:, 0], a[:, 1]], np.r_[a[:, 1], a[:, 0]])), (n, n)).tocsr()
    adj.data[:] = 1.0
    return inv, sparse.diags(1.0 / np.maximum(adj.sum(1).A1, 1)) @ adj


def fair(v, t, rounds=8):
    """Take the generated surface's fine ripple out (it shows as ragged glints under a gloss clear coat) without
    shrinking the car: Taubin smoothing, a step in and a slightly larger step back out, on the welded surface."""
    inv, avg = weld(v, t)
    n = int(inv.max()) + 1
    p = np.stack([np.bincount(inv, v[:, k], n) for k in range(3)], 1) / np.bincount(inv, minlength=n)[:, None]
    for _ in range(rounds):
        p += 0.5 * (avg @ p - p)
        p += -0.53 * (avg @ p - p)
    return p[inv]


def straighten(v, t, f, rounds=14):
    """The line where two finishes meet follows triangle edges, so it runs as a saw edge. Each point on such a line
    is drawn towards the middle of its two neighbours along the line, which pulls the teeth flat while the points
    stay on the (locally smooth) surface."""
    inv, _ = weld(v, t)
    n = int(inv.max()) + 1
    p = np.stack([np.bincount(inv, v[:, k], n) for k in range(3)], 1) / np.bincount(inv, minlength=n)[:, None]
    w = inv[t]
    e = np.concatenate([w[:, [0, 1]], w[:, [1, 2]], w[:, [2, 0]]])
    lab = np.tile(f, 3)
    key = np.sort(e, 1)
    code = key[:, 0].astype(np.int64) * n + key[:, 1]
    order = np.argsort(code, kind="stable")
    sc, sl = code[order], lab[order]
    pair = (sc[1:] == sc[:-1]) & (sl[1:] != sl[:-1])             # an edge with a different finish on each side
    be = key[order[:-1][pair]]
    deg = np.bincount(be.ravel(), minlength=n)
    for _ in range(rounds):
        acc = np.zeros_like(p)
        np.add.at(acc, be[:, 0], p[be[:, 1]])
        np.add.at(acc, be[:, 1], p[be[:, 0]])
        on = deg == 2                                            # plain runs only; corners where three finishes meet stay
        p[on] = 0.5 * p[on] + 0.25 * acc[on]
    return p[inv]


def smooth_normals(v, t, rounds=3):
    inv, avg = weld(v, t)
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    n = np.stack([np.bincount(inv[t].ravel(), np.repeat(fn[:, k], 3), inv.max() + 1) for k in range(3)], 1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    for _ in range(rounds):                      # a wider average, so panel reflections run clean
        n = n + avg @ n
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return n[inv]


def to_object(name, v, t, f, flat_colour=None):
    import bpy  # type: ignore
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.astype(np.float32).ravel())
    me.loops.add(len(t) * 3)
    me.loops.foreach_set("vertex_index", t.astype(np.int32).ravel())
    me.polygons.add(len(t))
    me.polygons.foreach_set("loop_start", (np.arange(len(t)) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(t), 3, np.int32))
    me.polygons.foreach_set("use_smooth", np.ones(len(t), bool))
    used = sorted(set(f.tolist()))
    remap = np.zeros(len(ORDER), np.int32)
    for i, k in enumerate(used):
        remap[k] = i
        nm = f"V8_{ORDER[k]}"
        m = bpy.data.materials.get(nm) or bpy.data.materials.new(nm)
        m.use_nodes = True
        bs = m.node_tree.nodes["Principled BSDF"]
        colr, rough, metal, alpha = FINISH[ORDER[k]]
        if flat_colour:
            colr = flat_colour[ORDER[k]]
            bs.inputs["Emission Color"].default_value = (*colr, 1.0)
            bs.inputs["Emission Strength"].default_value = 1.0
            colr = (0, 0, 0)
        bs.inputs["Base Color"].default_value = (*colr, 1.0)
        bs.inputs["Roughness"].default_value = rough
        bs.inputs["Metallic"].default_value = metal
        bs.inputs["Alpha"].default_value = 1.0 if flat_colour else alpha
        m.diffuse_color = (*colr, alpha)
        me.materials.append(m)
    me.polygons.foreach_set("material_index", remap[f])
    me.update(calc_edges=True)
    me.validate()
    nrm = smooth_normals(v, t)
    me.normals_split_custom_set_from_vertices(nrm.astype(np.float32).tolist())
    # box UVs, 1 unit = 1 m
    co = v[t.ravel()]
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    ax = np.repeat(np.argmax(np.abs(fn), 1), 3)
    u = np.where(ax == 0, co[:, 1], co[:, 0])
    w = np.where(ax == 2, co[:, 1], co[:, 2])
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.c_[u, w].astype(np.float32).ravel())
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


DEBUG = {"Paint": (0.5, 0.5, 0.55), "Carbon": (0.1, 0.1, 0.1), "Glass": (0.1, 0.5, 0.9), "LampWhite": (1, 1, 1), "LampRed": (1, 0, 0),
         "Badge": (0.9, 0.2, 0.9), "Bronze": (1.0, 0.6, 0.1), "Tyre": (0.0, 0.35, 0.0), "Rim": (0.3, 0.8, 0.3), "Caliper": (1, 1, 0)}


def debug_views(out):
    """Flat views of which finish every triangle got."""
    import bpy  # type: ignore
    from mathutils import Vector  # type: ignore
    scn = bpy.context.scene
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.2, 0.0, 0.2, 1)
    scn.world = w
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    scn.camera = cam
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 4.4
    scn.render.engine = "CYCLES"
    scn.cycles.samples = 4
    scn.view_settings.view_transform = "Standard"
    scn.render.resolution_x, scn.render.resolution_y = 1400, 640
    names = []
    for n, d in {"side": (0, -1, 0), "top": (0, 0, 1), "front": (1, 0, 0), "rear": (-1, 0, 0), "q": (0.6, -0.7, 0.4)}.items():
        cam.location = Vector((0, 0, 0.55)) + Vector(d).normalized() * 8
        cam.rotation_euler = (-Vector(d)).to_track_quat("-Z", "X" if n == "top" else "Z").to_euler()
        scn.render.filepath = f"{out[:-4]}_{n}.png"
        bpy.ops.render.render(write_still=True)
        names.append(scn.render.filepath)
    from PIL import Image
    sheet = Image.new("RGB", (2800, 1920))
    for i, nm in enumerate(names):
        sheet.paste(Image.open(nm), ((i % 2) * 1400, (i // 2) * 640))
    sheet.resize((1400, 960)).save(out)


def lighter(v, t, f, triangles):
    """The same car at a game's weight: Blender's collapse decimation, which keeps the finish borders."""
    import bpy  # type: ignore
    ob = to_object("V8_tmp", v, t, f)
    used = np.array(sorted(set(f.tolist())))
    mod = ob.modifiers.new("d", "DECIMATE")
    mod.ratio = triangles / len(t)
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    t2 = np.empty(n * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", t2)
    mi = np.empty(n, np.int32)
    me.loop_triangles.foreach_get("material_index", mi)
    v2 = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v2)
    v2, t2 = v2.reshape(-1, 3).astype(np.float64), t2.reshape(-1, 3)
    area = np.linalg.norm(np.cross(v2[t2[:, 1]] - v2[t2[:, 0]], v2[t2[:, 2]] - v2[t2[:, 0]]), axis=1)
    ok = area > 1e-9                                 # slivers have no tangent, and Unreal's importer stops to warn about each
    bpy.data.objects.remove(ob)
    return v2, t2[ok], used[mi[ok]]


def export(ob, path, game=False):
    """game: the axes every other mesh of the game is exported with (blender_util.export), so Unreal stands the car
    the same way as the one it replaces."""
    import bpy  # type: ignore
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    axes = {"axis_forward": "-Y", "axis_up": "Z"} if game else {}
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, mesh_smooth_type="OFF",
                             add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False, object_types={"MESH"}, **axes)


def review(out, shots=("front", "rear", "side"), percent=100):
    """Studio pictures of the car in its real finishes: gloss floor, long soft boxes overhead, as at a reveal."""
    import bpy  # type: ignore
    from mathutils import Vector  # type: ignore
    scn = bpy.context.scene
    for nm, (colr, rough, metal, _) in FINISH.items():
        m = bpy.data.materials.get(f"V8_{nm}")
        if not m:
            continue
        bs = m.node_tree.nodes["Principled BSDF"]
        if nm == "Screen":
            bs.inputs["Emission Color"].default_value = (0.25, 0.55, 1.0, 1.0)
            bs.inputs["Emission Strength"].default_value = 1.5
        if nm in ("Glass", "GlassDark"):
            bs.inputs["Coat Weight"].default_value = 1.0
            bs.inputs["Coat Roughness"].default_value = 0.04
        if nm == "Paint":           # satin exposed-carbon black: a soft sheen, which a generated surface carries far
            bs.inputs["Coat Weight"].default_value = 0.35          # better than a mirror coat does
            bs.inputs["Coat Roughness"].default_value = 0.3
        if nm in ("LampWhite", "LampRed"):
            bs.inputs["Emission Color"].default_value = (*colr, 1.0)
            bs.inputs["Emission Strength"].default_value = 6.0
    w = bpy.data.worlds.new("studio")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.004, 0.004, 0.005, 1)
    scn.world = w
    bpy.ops.mesh.primitive_plane_add(size=60)
    floor = bpy.context.object
    fm = bpy.data.materials.new("floor")
    fm.use_nodes = True
    fb = fm.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.012, 0.012, 0.013, 1)
    fb.inputs["Roughness"].default_value = 0.16
    floor.data.materials.append(fm)

    def box(loc, size, power, rot=(0, 0, 0), colour=(1, 1, 1)):
        d = bpy.data.lights.new("box", "AREA")
        d.shape, d.size, d.size_y, d.energy, d.color = "RECTANGLE", size[0], size[1], power, colour
        o = bpy.data.objects.new("box", d)
        o.location, o.rotation_euler = loc, rot
        scn.collection.objects.link(o)
    box((0, 0, 3.2), (7.0, 1.1), 420)                                   # the long box over the roof line
    box((0, -3.6, 2.2), (6.5, 0.6), 260, (math.radians(62), 0, 0))      # side strips that draw the shoulder line
    box((0, 3.6, 2.2), (6.5, 0.6), 260, (math.radians(-62), 0, 0))
    box((4.6, 0, 1.6), (0.5, 3.0), 120, (0, math.radians(72), 0), (1.0, 0.86, 0.62))     # warm gold from the nose
    box((-4.6, 0, 1.6), (0.5, 3.0), 120, (0, math.radians(-72), 0), (1.0, 0.86, 0.62))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    scn.camera = cam
    cam.data.lens = 70
    scn.render.engine = "CYCLES"
    scn.cycles.samples = 96
    scn.cycles.use_denoising = True
    scn.view_settings.view_transform = "AgX"
    scn.view_settings.look = "AgX - Medium High Contrast"
    scn.render.resolution_x, scn.render.resolution_y, scn.render.resolution_percentage = 1920, 1080, percent
    where = {"front": (6.2, -4.6, 1.25), "rear": (-6.0, -4.9, 1.5), "side": (0.0, -8.6, 0.9), "top": (0.6, -0.01, 10.5),
             "cabin": (1.9, -2.6, 1.75), "door": (0.45, -2.4, 1.05)}
    files = []
    for nm in shots:
        cam.location = where[nm]
        cam.rotation_euler = (Vector((0, 0, 0.5)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scn.render.filepath = f"{out[:-4]}_{nm}.png"
        bpy.ops.render.render(write_still=True)
        files.append(scn.render.filepath)
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--nose", default="-y")
    ap.add_argument("--debug")
    ap.add_argument("--review", help="png: studio pictures in the real finishes (name_front.png, _rear, _side)")
    ap.add_argument("--game", help="folder for the showroom copy: SM_Obsidian_V8.fbx + obsidian_v8_parts.json")
    ap.add_argument("--game-triangles", type=int, default=220000)
    ap.add_argument("--fair", type=int, default=8, help="rounds of surface fairing; more is smoother and softer")
    ap.add_argument("--no-cabin", action="store_true", help="body only, glass left see-through over nothing")
    ap.add_argument("--shots", default="front,rear,side")
    ap.add_argument("--percent", type=int, default=100)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    import bpy  # type: ignore
    v, t, uv, px = read(a.glb)
    col = face_colour(uv, px)
    v, meta = shape(v, t, col, a.nose)
    f, _ = parts(v, t, col, meta)
    v = fair(v, t, a.fair)
    v = straighten(v, t, f)
    if not a.no_cabin:                 # the hand-modelled cabin and the lining of the roof and pillars
        import build_obsidian_cabin as CB
        opaque = np.isin(f, [ORDER.index("Paint"), ORDER.index("Carbon")])
        extra = [(*CB.liner(v, t, opaque), "Interior")] + CB.pieces()
        vs, ts, fs, n = [v], [t], [f], len(v)
        for pv, pt, name in extra:
            vs.append(pv)
            ts.append(pt + n)
            fs.append(np.full(len(pt), ORDER.index(name)))
            n += len(pv)
        v, t, f = np.concatenate(vs), np.concatenate(ts).astype(np.int32), np.concatenate(fs)
        say(f"cabin: {sum(len(x[1]) for x in extra):,} triangles in {len(extra)} pieces")
    area = np.linalg.norm(np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]), axis=1) / 2
    meta["finish_share"] = {ORDER[k]: round(float(area[f == k].sum() / area.sum()), 4) for k in range(len(ORDER))}
    say("parts:", meta["finish_share"])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.debug:
        to_object("V8_debug", v, t, f, DEBUG)
        debug_views(a.debug)
        return
    ob = to_object("Obsidian_V8", v, t, f)
    export(ob, out / "Obsidian_V8.fbx")
    meta.update(size_m=[round(float(x), 3) for x in np.ptp(v, 0)], triangles=int(len(t)), finishes=[f"V8_{ORDER[k]}" for k in sorted(set(f.tolist()))])
    say(f"export: {out / 'Obsidian_V8.fbx'} ({(out / 'Obsidian_V8.fbx').stat().st_size / 1e6:.0f} MB), {len(t):,} triangles")
    if a.game:          # the showroom's car: same slots, a game's triangle count
        gd = Path(a.game)
        gd.mkdir(parents=True, exist_ok=True)
        gv, gt, gf = lighter(v, t, f, a.game_triangles)
        g = to_object("SM_Obsidian_V8", gv, gt, gf)
        export(g, gd / "SM_Obsidian_V8.fbx", game=True)
        bpy.data.objects.remove(g)
        meta["game"] = {"file": "SM_Obsidian_V8.fbx", "triangles": int(len(gt))}
        (gd / "obsidian_v8_parts.json").write_text(json.dumps(meta, indent=1) + "\n")
        say(f"game: {gd / 'SM_Obsidian_V8.fbx'} ({(gd / 'SM_Obsidian_V8.fbx').stat().st_size / 1e6:.0f} MB), {len(gt):,} triangles")
    (out / "Obsidian_V8.json").write_text(json.dumps(meta, indent=1) + "\n")
    if a.review:
        say("review:", review(a.review, a.shots.split(","), a.percent))


if __name__ == "__main__":
    main()
