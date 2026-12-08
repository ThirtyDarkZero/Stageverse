"""The Obsidian V8 from the concept reveal sheet (Blender, bpy + numpy + scipy).

The body is a 3D model generated from the reveal sheet's own front, side and rear pictures (Obsidian_V8_reveal.glb,
kept in the project files, not in the repo): one closed, smooth mesh with its own texture layout and colours. It has
the sheet's surfaces, wheels, lamps and details, but not its proportions (its wheelbase comes out short and its
overhangs long). This makes the game asset from it:

  shape   Turned nose to +X and sized to the sheet's own numbers: 164 x 74 x 43 in, wheelbase 105 in. The length is
          re-proportioned smoothly (the wheels move apart, the nose and tail shorten) while each wheel and its arch
          keeps its shape, so the wheels stay round. Smooth shading normals that ignore the texture seams.
  finish  The generated colours say what each bit is (paint, tyre, bronze, red lamp, white lamp); the finish itself
          is ours: carbon-weave black under clear coat, rubber, bronze metal, lit lamps. Three textures in the
          model's own layout.
  badge   OBSIDIAN across the light bar and V8 on the tail plate, as real raised letters (the generated model has
          neither legibly), mapped to two small swatches in a free corner of the textures.
  export  FBX + json.

  cabin   (--cabin) The glass becomes its own see-through material slot, CarGlass, over the hand-modelled cabin of
          build_obsidian_cabin.py (slots V8_Interior, V8_Leather, V8_Screen, V8_Bronze) and a lining of the roof and
          pillars. Without it the glass stays painted black in the textures and nothing is inside.

Outputs unreal/SourceArt/Obsidian/ (the same names the capture build wrote): SM_Obsidian_V8.fbx (material slot
CarCapture, plus the cabin's with --cabin; metres, nose +X, Z up, origin on the ground under the middle of the car),
T_ObsV8_Base.png, T_ObsV8_MRC.png (metallic, roughness, clear coat), T_ObsV8_Glow.png, obsidian_v8_capture.json.

  /tmp/claude-0/bpyenv/bin/python3.11 -I pipeline/obsidian/build_obsidian_reveal.py --glb "<Obsidian_V8_reveal.glb>"
      [--work /tmp/obsidian_reveal] [--only shape,finish,export] [--cabin] [--out <dir>]
      [--preview out.png --shots front34,rear34,side,cabin,door]
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_obsidian_capture as cap  # noqa: E402
from build_obsidian_capture import L, W, H, WB, FO, RO, OUT, say, smoothstep, lin  # noqa: E402

STAGES = ("shape", "finish", "export")
ARCH = 0.40          # half length of the piece round each axle that keeps its shape (the wheel and its arch), m
EASE = 0.10          # over how far the stretch changes from one piece to the next, m


# ---------------- shape ----------------
def load(glb, work):
    """The generated model as arrays, and its textures. -> v (n,3), t (m,3), uv (m,3,2); base, mr saved as .npy"""
    import bpy  # type: ignore
    cache = work / "source.npz"
    if cache.exists():
        d = np.load(cache)
        return d["v"].astype(np.float64), d["t"], d["uv"]
    cap.reset()
    bpy.ops.import_scene.gltf(filepath=str(glb))
    ob = next(o for o in bpy.data.objects if o.type == "MESH")
    v, t, uv = cap.read_mesh(ob)
    M = np.array(ob.matrix_world)
    v = v.astype(np.float64) @ M[:3, :3].T + M[:3, 3]
    for img in bpy.data.images:
        a = (cap.read_image(img)[..., :3] * 255 + 0.5).astype(np.uint8)
        kind = "normal" if "normal" in img.name else "mr" if "rough" in img.name or "metal" in img.name else "base"
        np.save(work / f"source_{kind}.npy", a)
    np.savez(cache, v=v, t=t, uv=uv)
    say(f"generated model: {len(t):,} triangles, {len(v):,} vertices")
    return v, t, uv


def texel(img, uv):
    """An image's values at UV coordinates (nearest texel; row 0 of the image is the top)."""
    n = img.shape[0]
    return img[np.clip(((1 - uv[..., 1]) * n).astype(int), 0, n - 1), np.clip((uv[..., 0] * n).astype(int), 0, n - 1)]


def axle(p, x0):
    """A wheel's centre (x, z) and radius from its tyre points, starting from where it touches the ground."""
    c = np.array([x0, 0.32])
    R = 0.32
    for _ in range(12):
        r = np.hypot(p[:, 0] - c[0], p[:, 1] - c[1])
        q = p[np.abs(r - R) < 0.04]
        A = np.c_[2 * q[:, 0], 2 * q[:, 1], np.ones(len(q))]
        cx, cz, k = np.linalg.lstsq(A, (q ** 2).sum(1), rcond=None)[0]
        c, R = np.array([cx, cz]), math.sqrt(k + cx * cx + cz * cz)
    return float(c[0]), float(c[1]), float(R)


def reproportion(x, nose, tail, ax_f, ax_r, kw):
    """The new place along the car of every x: the wheels and arches keep their shape (scaled kw, as the height
    is), and what lies between and beyond them is stretched or shortened, easing from one to the next, so the
    wheelbase and both overhangs come out as the sheet's. -> new x, and the three stretch factors"""
    g = np.linspace(tail - 0.05, nose + 0.05, 6001)
    zone = lambda a, b: smoothstep(a - EASE / 2, a + EASE / 2, g) * (1 - smoothstep(b - EASE / 2, b + EASE / 2, g))  # noqa: E731
    wheels = zone(ax_r - ARCH, ax_r + ARCH) + zone(ax_f - ARCH, ax_f + ARCH)
    parts = [1 - smoothstep(ax_r - ARCH - EASE / 2, ax_r - ARCH + EASE / 2, g), zone(ax_r + ARCH, ax_f - ARCH),
             smoothstep(ax_f + ARCH - EASE / 2, ax_f + ARCH + EASE / 2, g)]
    integ = lambda f, a, b: np.trapz(np.where((g >= a) & (g <= b), f, 0.0), g)  # noqa: E731
    spans = [(tail, ax_r, RO), (ax_r, ax_f, WB), (ax_f, nose, FO)]
    A = np.array([[integ(p, a, b) for p in parts] for a, b, _ in spans])
    rhs = np.array([want - kw * integ(wheels, a, b) for a, b, want in spans])
    k = np.linalg.solve(A, rhs)
    rate = kw * wheels + sum(ki * p for ki, p in zip(k, parts))
    new = np.concatenate([[0.0], np.cumsum((rate[1:] + rate[:-1]) / 2 * np.diff(g))])
    mid = (np.interp(nose, g, new) + np.interp(tail, g, new)) / 2
    return np.interp(x, g, new) - mid, k


def smooth_normals(v, t):
    """One normal per vertex from the surface as a whole: vertices that share a place (the texture seams split
    them) share a normal, so no seam shows in the paint."""
    key = np.round(v / 2e-5).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    n = np.stack([np.bincount(inv[t].ravel(), np.repeat(fn[:, c], 3), inv.max() + 1) for c in range(3)], 1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return n[inv]


def stage_shape(glb, work, nose_axis):
    v, t, uv = load(glb, work)
    # nose to +X, Z up, the sheet's length
    ax, sign = "xyz".index(nose_axis[-1]), -1.0 if nose_axis.startswith("-") else 1.0
    other = 1 - ax
    v = np.c_[sign * v[:, ax], (-sign if ax == 1 else sign) * v[:, other], v[:, 2]]
    v[:, 0] -= (v[:, 0].max() + v[:, 0].min()) / 2
    v[:, 2] -= v[:, 2].min()
    v *= L / np.ptp(v[:, 0])
    low = v[:, 2] < 0.6                                   # below the door mirrors
    v[:, 1] -= (np.percentile(v[low, 1], 99.9) + np.percentile(v[low, 1], 0.1)) / 2
    before = {"size": np.ptp(v, 0).round(3).tolist()}
    # wheels: where the car touches the ground, then a circle through each tyre (the rough rubber of the texture)
    rough = texel(np.load(work / "source_mr.npy"), uv)[..., 1] / 255.0
    vr = np.bincount(t.ravel(), rough.ravel(), len(v)) / np.maximum(np.bincount(t.ravel(), minlength=len(v)), 1)
    ground = v[v[:, 2] < 0.012]
    wheels = {}
    for name, m in (("rear", ground[:, 0] < 0), ("front", ground[:, 0] > 0)):
        x0 = float(np.median(ground[m, 0]))
        fits = []
        for side in (1, -1):
            sel = (np.abs(v[:, 0] - x0) < 0.5) & (v[:, 1] * side > 0.6) & (vr > 0.45) & (v[:, 2] < 0.8)
            fits.append(axle(v[sel][:, [0, 2]], x0))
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
    meta = {"generated": before, "stretch": {"rear_overhang": round(float(k[0]), 3), "between_wheels": round(float(k[1]), 3),
                                             "front_overhang": round(float(k[2]), 3), "width": round(float(ky), 3),
                                             "height_and_wheels": round(float(kz), 3)},
            "rear_axle_x": float(axles[0]), "front_axle_x": float(axles[1]),
            "front_wheel_r": float(wheels["front"][2] * kz), "rear_wheel_r": float(wheels["rear"][2] * kz)}
    v, t, uv = left_half(v, t, uv)
    np.savez(work / "shape.npz", v=v, t=t, uv=uv)
    json.dump(meta, open(work / "shape.json", "w"), indent=1)
    say(f"shape: generated {before['size']} m, wheelbase {before['wheelbase']}, overhangs {before['front_overhang']} / "
        f"{before['rear_overhang']}, wheels {before['wheel_radius']}")
    say(f"shape: now {L:.3f} x {2 * v[v[:, 2] < 0.6 * kz, 1].max():.3f} x {v[:, 2].max():.3f} m, wheelbase "
        f"{axles[1] - axles[0]:.3f}; stretch {meta['stretch']}; left half kept: {len(t):,} triangles")


def left_half(v, t, uv):
    """The car's left half only (the side the sheet's side view shows; the generated right side differs a little:
    its mirror sits higher). The other half is its reflection, added at export."""
    import bpy  # type: ignore
    import bmesh  # type: ignore
    cap.reset()
    ob = cap.make_mesh("half", v, t, uv)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6, plane_co=(0, 0, 0),
                           plane_no=(0, -1, 0), clear_outer=True, clear_inner=False)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    for q in bm.verts:
        if q.co.y < 2e-5:
            q.co.y = 0.0
    bm.to_mesh(ob.data)
    bm.free()
    v2, t2, uv2 = cap.read_mesh(ob)
    return v2.astype(np.float64), t2, uv2


def whole(v, t, uv):
    """Both halves: the left half and its reflection. -> v, t, uv, per-vertex normals"""
    n = len(v)
    v = np.concatenate([v, v * np.array([1.0, -1.0, 1.0])])
    t = np.concatenate([t, t[:, ::-1] + n])
    uv = np.concatenate([uv, uv[:, ::-1]])
    return v, t, uv, smooth_normals(v, t)


# ---------------- finish ----------------
#            base colour (linear)        metal rough coat
LOOKS = {"paint": ((0.010, 0.010, 0.011), 0.00, 0.34, 1.0),      # carbon black under clear coat
         "glass": ((0.003, 0.004, 0.005), 0.00, 0.03, 0.0),
         "rim": ((0.007, 0.007, 0.008), 0.00, 0.22, 1.0),        # gloss black wheels
         "matt": ((0.006, 0.006, 0.006), 0.00, 0.60, 0.0),       # arch liners, underbody
         "tyre": ((0.011, 0.011, 0.011), 0.00, 0.86, 0.0),
         "bronze": ((0.560, 0.330, 0.140), 1.00, 0.30, 0.5),     # pinstripes, calipers, wheel caps, the nose emblem
         "disc": ((0.060, 0.058, 0.055), 1.00, 0.38, 0.0),       # brake discs behind the spokes
         "red": ((0.200, 0.004, 0.003), 0.00, 0.10, 0.0),        # the tail light bar, the high brake light
         "white": ((0.750, 0.780, 0.820), 0.00, 0.10, 0.0),      # running lights
         "plate": ((0.012, 0.012, 0.013), 0.00, 0.42, 0.0)}      # the satin tail plate the V8 sits on
GLOWS = {"red": (1.0, 0.03, 0.01), "white": (0.85, 0.92, 1.0)}
ORDER = ("white", "red", "plate", "tyre", "disc", "bronze", "glass", "matt", "rim")   # which wins where two overlap
WEAVE_TOW = 0.006                # width of one carbon tow as drawn, m (wider than life, so it survives the texture)
WEAVE = (0.006, 0.012)           # the paint's base colour swings between these with the weave
RED_HUE = 0.12                   # green/red (linear) below this is a red lamp; warmer than that is bronze
PANEL_CREASE = 8.0               # degrees: a panel ends where the surface turns more sharply than this
PANEL_SEEDS = {"glass": [((0.45, 0.15, 2.0), (0, 0, -1)),        # windscreen: a point above it, looking down
                         ((0.0, 2.0, 0.86), (0, -1, 0))],        # side glass: a point beside it, looking in
               "plate": [((-3.0, 0.08, 0.437), (1, 0, 0))]}      # tail plate: a point behind it, looking forward
PANEL_MOST = {"glass": 0.8, "plate": 0.08}                       # m2 of the half car; more means the panel leaked
PLATE_BOX = (0.13, 0.385, 0.495)                                 # the generated plate lettering: |y| under, z from, to
LAMP_BOX = (1.40, 0.30, 0.40, 0.66)                              # running lights: x over, |y| over, z from, to
LAMP_LUM = 0.02                  # the generated lamp (lens and bright rim) is lighter than this (linear)
DRL = 0.016                      # height of the running-light blade along the lamp's lower edge, m
CALIPER = (0.30, 0.74, 30.0)     # a caliper: from and to this share of the wheel's radius, half this many degrees
BAR_GAP = 0.31                   # half width of the dimmed middle of the light bar, where OBSIDIAN sits, m
BAR_DIM = 0.10
SWATCH = 20                      # half size of a lettering swatch in the textures, px


def weave(P, N):
    """2x2 twill carbon, laid on by position: each face of the car takes the two axes it faces least. -> 0..1"""
    ax = np.argmax(np.abs(N), -1)
    a = np.where(ax == 0, P[..., 1], P[..., 0])
    b = np.where(ax == 2, P[..., 1], P[..., 2])
    u, w = (a + b) / (math.sqrt(2) * WEAVE_TOW), (a - b) / (math.sqrt(2) * WEAVE_TOW)      # the weave runs at 45 degrees
    i, j = np.floor(u).astype(np.int64), np.floor(w).astype(np.int64)
    over = ((i + j) % 4) < 2                                   # which tow is on top here
    f = np.where(over, u - np.floor(u), w - np.floor(w))      # across the top tow
    crown = np.sin(np.pi * f) ** 0.5                           # a tow is round: bright along its middle
    return np.where(over, 0.55 + 0.45 * crown, 0.45 * crown)


def panels(v, t):
    """Whole panels of the generated surface, each grown from a point on it up to the creases round it: the glass
    and the tail plate are the same black as the paint in the generated colours, but they are separate panels.
    -> {name: per-triangle mask}"""
    from mathutils import Vector  # type: ignore
    from mathutils.bvhtree import BVHTree  # type: ignore
    from scipy.sparse import coo_matrix, csgraph
    _, inv = np.unique(np.round(v / 2e-5).astype(np.int64), axis=0, return_inverse=True)
    tw = inv.ravel()[t]
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    area = np.linalg.norm(fn, axis=1) / 2
    fn /= np.maximum(2 * area[:, None], 1e-15)
    e = np.sort(np.concatenate([tw[:, [0, 1]], tw[:, [1, 2]], tw[:, [2, 0]]]), 1)
    f = np.tile(np.arange(len(t)), 3)
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, f = e[order], f[order]
    same = (e[1:] == e[:-1]).all(1)
    a, b = f[:-1][same], f[1:][same]
    flat = (fn[a] * fn[b]).sum(1) > math.cos(math.radians(PANEL_CREASE))
    _, lab = csgraph.connected_components(coo_matrix((np.ones(flat.sum(), np.int8), (a[flat], b[flat])),
                                                     shape=(len(t), len(t))), directed=False)
    bvh = BVHTree.FromPolygons(v.tolist(), t.tolist(), all_triangles=True)
    out = {}
    for name, seeds in PANEL_SEEDS.items():
        m = np.zeros(len(t), bool)
        for o, d in seeds:
            hit = bvh.ray_cast(Vector(o), Vector(d), 6.0)
            if hit[2] is None:
                say(f"finish: no surface found for the {name} at {o}")
                continue
            piece = lab == lab[hit[2]]
            if area[piece].sum() > PANEL_MOST[name]:
                say(f"finish: the {name} panel at {o} runs on into the body ({area[piece].sum():.2f} m2); left as paint")
                continue
            m |= piece
        out[name] = m
        say(f"finish: {name} panels {2 * area[m].sum():.2f} m2")
    return out


def panel_masks(v, t, uv, faces, pos):
    """Per-triangle masks as textures: each chosen triangle is lifted far above the car and the positions baked
    again; where the baked height differs from the car's own, the texel belongs to it."""
    out = {}
    for name, m in faces.items():
        cap.reset()
        lifted = v[t].reshape(-1, 3).copy()
        lifted[np.repeat(m, 3), 2] += 50.0
        ob = cap.make_mesh(name, lifted, np.arange(len(t) * 3).reshape(-1, 3), uv)
        out[name] = cap.bake(ob, "position", size=pos.shape[0])[..., 2] - pos[..., 2] > 25.0
    return out


def stage_finish(work):
    from scipy import ndimage
    d = np.load(work / "shape.npz")
    v, t, uv = d["v"].astype(np.float64), d["t"], d["uv"]
    meta = json.load(open(work / "shape.json"))
    base = np.load(work / "source_base.npy")
    size = base.shape[0]
    if (work / "atlas.npz").exists():
        at = np.load(work / "atlas.npz")
        pos, nrm, panel = at["pos"], at["nrm"], {q[6:]: at[q] for q in at.files if q.startswith("panel_")}
    else:
        cap.reset()
        ob = cap.make_mesh("half", v, t, uv)
        pos = cap.bake(ob, "position", size=size)
        nrm = cap.bake(ob, "normal", size=size)
        panel = panel_masks(v, t, uv, panels(v, t), pos)
        np.savez(work / "atlas.npz", pos=pos, nrm=nrm, **{f"panel_{q}": m for q, m in panel.items()})
    valid = pos[..., 3] > 0.5
    idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    P, N = pos[..., :3][idx[0], idx[1]], nrm[..., :3][idx[0], idx[1]]
    x, y, z = P[..., 0], P[..., 1], P[..., 2]
    nx, ny, nz = N[..., 0], N[..., 1], N[..., 2]
    a = lin(base.astype(np.float32) / 255.0)
    mr = np.load(work / "source_mr.npy").astype(np.float32) / 255.0
    rough_src, metal_src = mr[..., 1], mr[..., 2]
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mx, mn = a.max(-1), a.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    warm = (sat > 0.5) & (mx > 0.05) & (a[..., 0] > 1.5 * a[..., 1])
    red = warm & (a[..., 1] < RED_HUE * a[..., 0]) & ((x < -L / 2 + 0.6) | ((np.abs(y) < 0.2) & (z > 0.85)))
    soft = lambda m, s=0.8: np.clip(ndimage.gaussian_filter(m.astype(np.float32), s), 0, 1)  # noqa: E731
    k = {}
    k["red"] = soft(red)
    k["bronze"] = soft(warm & ~red)
    lamp = (x > LAMP_BOX[0]) & (y > LAMP_BOX[1]) & (z > LAMP_BOX[2]) & (z < LAMP_BOX[3])
    # the lamp: a dark lens with the running light as a blade along its lower edge (the sheet's signature)
    lens = lamp & (ndimage.gaussian_filter(lum, 1.5) > LAMP_LUM) & valid
    col = np.clip(((y[lens] - LAMP_BOX[1]) / 0.004).astype(int), 0, 255)
    low = np.full(256, np.inf)
    np.minimum.at(low, col, z[lens])
    low = ndimage.minimum_filter1d(np.where(np.isfinite(low), low, 9.0), 5)
    blade = np.zeros(lum.shape, bool)
    blade[lens] = z[lens] < low[col] + DRL
    k["white"] = soft(blade)
    # the tail plate: its panel, and whatever the generated model wrote on it
    k["plate"] = soft(panel["plate"] | ((nx < -0.5) & (y < PLATE_BOX[0]) & (z > PLATE_BOX[1]) & (z < PLATE_BOX[2])
                                        & (x < -L / 2 + 0.25)))
    k["glass"] = soft((panel["glass"] & (x > -0.6)) | lens, 1.2)
    # wheels by where they are: tyre outside the rim's edge, gloss black inside it; the arch round them is matt
    wheel = np.zeros(lum.shape, np.float32)
    tyre = np.zeros(lum.shape, np.float32)
    liner = np.zeros(lum.shape, bool)
    disc = np.zeros(lum.shape, bool)
    # the generated colours show bronze all round behind the spokes; a caliper is one piece of that, on the side of
    # the wheel nearer the middle of the car (as on the sheet), and the rest is the brake disc
    for cx, R, side in ((meta["front_axle_x"], meta["front_wheel_r"], -1), (meta["rear_axle_x"], meta["rear_wheel_r"], 1)):
        rr = np.hypot(x - cx, z - R)
        inside = (rr < R + 0.012) & (y > 0.58)
        wheel = np.maximum(wheel, inside)
        tyre = np.maximum(tyre, inside * np.maximum(smoothstep(0.765 * R, 0.785 * R, rr), rough_src > 0.40))
        toward = ((cx - x) * nx + (R - z) * nz) / np.maximum(rr, 1e-3)
        liner |= (rr >= R + 0.012) & (rr < R + 0.14) & (y > 0.50) & (toward > 0.5)
        ang = np.degrees(np.arctan2(z - R, (x - cx) * side))
        disc |= inside & (rr > CALIPER[0] * R) & (rr < CALIPER[1] * R) & (np.abs(ang) > CALIPER[2]) & warm
    k["disc"] = soft(disc)
    k["tyre"] = tyre
    k["rim"] = wheel * (1 - tyre)
    k["matt"] = np.maximum(liner, (nz < -0.6) & (z < 0.25) & (wheel < 0.5)).astype(np.float32)
    left = np.ones(lum.shape, np.float32)
    for name in ORDER:
        k[name] = np.clip(k[name], 0, 1) * left
        left = left - k[name]
    # what is left: paint where the generated colour is black, otherwise the generated colour as it is (lamp
    # housings and lenses)
    k["paint"] = np.where(x < -L / 2 + 0.3, left * (1 - smoothstep(0.02, 0.05, lum)), left)
    keep = left - k["paint"]
    wv = weave(P, N)
    out_base = keep[..., None] * a
    out_mrc = keep[..., None] * np.stack([metal_src, np.clip(rough_src, 0.08, 1.0), np.zeros_like(lum)], -1)
    glow = np.zeros(lum.shape + (3,), np.float32)
    share = {"as generated": round(float((keep * valid).sum() / valid.sum()), 4)}
    bar = (nx < -0.3) & (z > 0.55) & (x < -L / 2 + 0.6)
    for name, (colour, me, ro, co) in LOOKS.items():
        c = np.array(colour, np.float32)
        if name == "paint":
            c = (WEAVE[0] + (WEAVE[1] - WEAVE[0]) * wv)[..., None] * (c / c.max())
        elif name == "bronze":     # the generated bronze keeps its own light and dark, in our colour
            c = c * np.clip(lum / 0.12, 0.35, 1.3)[..., None]
        out_base += k[name][..., None] * c
        out_mrc += k[name][..., None] * np.array((me, ro, co), np.float32)
        if name in GLOWS:
            level = 1.0
            if name == "red":      # the middle of the bar is dimmed: OBSIDIAN stands there, lit
                level = np.where(bar & (np.abs(y) < BAR_GAP), BAR_DIM, 1.0)[..., None]
            glow += k[name][..., None] * np.array(GLOWS[name], np.float32) * level
        share[name] = round(float((k[name] * valid).sum() / valid.sum()), 4)
    # two swatches for the raised letters, in the emptiest corner of the layout
    far = ndimage.distance_transform_edt(~ndimage.binary_dilation(valid, iterations=4))
    swatches = {}
    for name, colour, mrc, lit in (("letters_lit", (0.80, 0.82, 0.85), (0.0, 0.25, 0.0), (0.9, 0.95, 1.0)),
                                   ("letters_white", (0.80, 0.81, 0.83), (0.0, 0.30, 0.6), (0, 0, 0))):
        r, c = np.unravel_index(np.argmax(far), far.shape)
        if far[r, c] < SWATCH + 4:
            raise SystemExit("no free corner in the texture layout for the lettering swatches")
        box = (slice(r - SWATCH, r + SWATCH), slice(c - SWATCH, c + SWATCH))
        out_base[box], out_mrc[box], glow[box], valid[box] = colour, mrc, lit, True
        far[max(r - 4 * SWATCH, 0):r + 4 * SWATCH, max(c - 4 * SWATCH, 0):c + 4 * SWATCH] = 0
        swatches[name] = [float((c + 0.5) / size), float(1 - (r + 0.5) / size)]
    # fill the gaps between the UV islands so mip-mapping never pulls in black or another island
    idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    out_base, out_mrc, glow = (q[idx[0], idx[1]] for q in (out_base, out_mrc, glow))
    OUT.mkdir(parents=True, exist_ok=True)
    cap.save_png(OUT / "T_ObsV8_Base.png", out_base, True)
    cap.save_png(OUT / "T_ObsV8_MRC.png", out_mrc, False)
    cap.save_png(OUT / "T_ObsV8_Glow.png", glow, True)
    # where the light bar and the tail plate are, for the letters
    lit = (k["red"] > 0.5) & bar
    pl = k["plate"] > 0.5
    marks = {"bar_z": float(np.median(z[lit])), "bar_z_range": [float(q) for q in np.percentile(z[lit & (np.abs(y) < BAR_GAP)], [2, 98])],
             "bar_half_width": float(np.percentile(np.abs(y[lit]), 99)),
             "plate_z": [float(q) for q in np.percentile(z[pl], [1, 99])], "plate_half_width": float(np.percentile(y[pl], 99))}
    json.dump({"share": share, "swatches": swatches, "marks": marks}, open(work / "finish.json", "w"), indent=1)
    key = {"paint": (0.25, 0.25, 0.3), "glass": (0.1, 0.5, 1.0), "rim": (0.6, 0.6, 0.6), "matt": (0.02, 0.02, 0.02),
           "tyre": (0.3, 0.15, 0.05), "bronze": (1.0, 0.75, 0.1), "red": (1.0, 0.0, 0.0), "white": (0.6, 1.0, 0.6),
           "plate": (0.0, 0.8, 0.8), "disc": (0.5, 0.3, 0.6)}
    chart = sum(k[n][..., None] * np.array(c, np.float32) for n, c in key.items()) + keep[..., None] * np.array((1.0, 0.0, 1.0))
    cap.save_png(work / "classes.png", chart[idx[0], idx[1]], False)          # a check picture: which finish went where
    say("finish: " + ", ".join(f"{n} {s_ * 100:.1f}%" for n, s_ in share.items()))
    say(f"finish: light bar at z {marks['bar_z']:.3f}, reaching {marks['bar_half_width']:.2f} m each side; tail plate z "
        f"{marks['plate_z'][0]:.3f}-{marks['plate_z'][1]:.3f}, half width {marks['plate_half_width']:.3f}")


# ---------------- badge + export ----------------
LETTERING = {"OBSIDIAN": dict(height=0.030, pitch=0.070, swatch="letters_lit", on="bar"),
             "V8": dict(height=0.060, pitch=0.066, swatch="letters_white", on="plate")}
LETTER_DEPTH = 0.0025


def glyph(ch):
    """One letter of Blender's built-in face as a solid: vertices (x right, y up from the baseline, z 0..1 through
    its depth, in font units) and triangles."""
    import bpy  # type: ignore
    cu = bpy.data.curves.new("glyph", "FONT")
    cu.body, cu.extrude, cu.size = ch, 0.5, 1.0
    ob = bpy.data.objects.new("glyph", cu)
    bpy.context.scene.collection.objects.link(ob)
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    me.calc_loop_triangles()
    v = np.array([list(q.co) for q in me.vertices], np.float64)
    t = np.array([list(q.vertices) for q in me.loop_triangles], np.int64)
    bpy.data.objects.remove(ob, do_unlink=True)
    v[:, 2] += 0.5
    return v, t


def lettering(v, t, marks, swatches):
    """OBSIDIAN across the dimmed middle of the light bar and V8 on the tail plate, as raised letters standing on
    the surface (each letter set down where a line from behind the car meets it, turned to face along the surface
    there). -> vertices, triangles, per-corner UVs, normals; every triangle with its own three vertices."""
    from mathutils import Vector  # type: ignore
    from mathutils.bvhtree import BVHTree  # type: ignore
    bvh = BVHTree.FromPolygons(v.tolist(), t.tolist(), all_triangles=True)
    cap_h = np.ptp(glyph("H")[0][:, 1])
    V, UV, NR = [], [], []
    for text, spec in LETTERING.items():
        zc = marks["bar_z"] if spec["on"] == "bar" else sum(marks["plate_z"]) / 2
        k = spec["height"] / cap_h
        for i, ch in enumerate(text):
            yc = -(i - (len(text) - 1) / 2) * spec["pitch"]            # read from behind: left to right is +Y to -Y
            hits = [bvh.ray_cast(Vector((-L, yc + dy, zc + dz)), Vector((1, 0, 0)), 3.0)
                    for dy in (-0.012, 0.0, 0.012) for dz in (-0.008, 0.0, 0.008)]
            hits = [h for h in hits if h[0] is not None]
            if not hits:
                say(f"badge: no surface behind '{ch}' of {text}")
                continue
            p = np.array(bvh.ray_cast(Vector((-L, yc, zc)), Vector((1, 0, 0)), 3.0)[0] or hits[0][0])
            zt = np.mean([np.array(h[1]) for h in hits], 0)
            zt /= np.linalg.norm(zt)
            xt = np.cross((0, 0, 1.0), zt)
            xt /= np.linalg.norm(xt)
            yt = np.cross(zt, xt)
            g, gt = glyph(ch)
            g[:, 0] -= (g[:, 0].max() + g[:, 0].min()) / 2
            g[:, 1] -= cap_h / 2
            w = p + (g[:, [0]] * k) * xt + (g[:, [1]] * k) * yt + (g[:, [2]] * (LETTER_DEPTH + 0.001) - 0.001) * zt
            tri = w[gt]
            fn = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
            V.append(tri.reshape(-1, 3))
            NR.append(np.repeat(fn, 3, 0))
            UV.append(np.tile(np.array(swatches[spec["swatch"]]), (len(gt), 3, 1)))
    V = np.concatenate(V)
    return V, np.arange(len(V)).reshape(-1, 3), np.concatenate(UV), np.concatenate(NR)


CABIN_SLOTS = {"Interior": "V8_Interior", "Leather": "V8_Leather", "Screen": "V8_Screen", "Bronze": "V8_Bronze"}


def box_uv(v, t):
    """Per-corner UVs for flat-coloured parts, 1 unit = 1 m: each triangle takes the two axes it faces least."""
    p = v[t]
    ax = np.argmax(np.abs(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])), 1)
    keep = np.array([[1, 2], [0, 2], [0, 1]])[ax]
    return np.take_along_axis(p, keep[:, None, :].repeat(3, 1), 2)


def vertex_normals(v, t):
    """Each vertex's normal from the triangles round it, the larger counting for more (so the flat of a rounded box
    stays flat)."""
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, t[:, k], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-15)


def cabin_parts(v, t, glass):
    """The cabin for this body (build_obsidian_cabin.py, REVEAL_BODY): the hand-modelled tub, seats, dash and wheel,
    and a lining of the roof and pillars. glass: the body's glass triangles, which become see-through.
    -> vertices, triangles, per-corner UVs, normals, each triangle's material slot name"""
    import build_obsidian_cabin as CB
    parts = [(*CB.liner(v, t, ~glass, CB.REVEAL_BODY), "Interior")] + CB.pieces(CB.REVEAL_BODY, body=(v, t))
    for i, finish, share, far, at in CB.pokes(parts[1:], v, t):
        say(f"cabin: piece {i} ({finish}) comes through the body by {far * 1000:.0f} mm at {at}")
    V, T, UV, NR, S, base = [], [], [], [], [], 0
    for pv, pt, finish in parts:
        pv, pt = np.asarray(pv, np.float64), np.asarray(pt, np.int64)
        area = np.linalg.norm(np.cross(pv[pt[:, 1]] - pv[pt[:, 0]], pv[pt[:, 2]] - pv[pt[:, 0]]), axis=1)
        pt = pt[area > 1e-9]                 # a sliver has no tangent, and Unreal's importer stops to warn about each
        V.append(pv)
        T.append(pt + base)
        UV.append(box_uv(pv, pt))
        NR.append(vertex_normals(pv, pt))
        S += [CABIN_SLOTS[finish]] * len(pt)
        base += len(pv)
    say(f"cabin: {sum(len(q) for q in T):,} triangles in {len(parts)} pieces ({len(T[0]):,} of them the lining)")
    return np.concatenate(V), np.concatenate(T), np.concatenate(UV), np.concatenate(NR), np.array(S)


def stage_export(work, cabin=False):
    import bpy  # type: ignore
    d = np.load(work / "shape.npz")
    meta = json.load(open(work / "shape.json"))
    fin = json.load(open(work / "finish.json"))
    v, t, uv, n = whole(d["v"].astype(np.float64), d["t"], d["uv"])
    cap.reset()
    slot = np.full(len(t), "CarCapture", dtype="U16")
    inside = None
    if cabin:       # the glass becomes its own see-through slot (whole() lays the right half after the left)
        glass = np.tile(panels(d["v"].astype(np.float64), d["t"])["glass"], 2)
        slot[glass] = "CarGlass"
        inside = cabin_parts(v, t, glass)
    lv, lt, luv, ln = lettering(v, t, fin["marks"], fin["swatches"])
    say(f"badge: OBSIDIAN and V8, {len(lt):,} triangles")
    t = np.concatenate([t, lt + len(v)])
    v, uv, n = np.concatenate([v, lv]), np.concatenate([uv, luv]), np.concatenate([n, ln])
    slot = np.concatenate([slot, np.full(len(lt), "CarCapture", dtype="U16")])
    if inside is not None:
        cv, ct, cuv, cn, cs = inside
        t = np.concatenate([t, ct + len(v)])
        v, uv, n, slot = np.concatenate([v, cv]), np.concatenate([uv, cuv]), np.concatenate([n, cn]), np.concatenate([slot, cs])
    ob = cap.make_mesh("SM_Obsidian_V8", v, t, uv)
    ob.data.normals_split_custom_set_from_vertices(n.tolist())
    names = ["CarCapture"] + sorted(set(slot.tolist()) - {"CarCapture"})
    for name in names:
        ob.data.materials.append(bpy.data.materials.new(name))
    ob.data.polygons.foreach_set("material_index", np.array([names.index(q) for q in slot.tolist()], np.int32))
    OUT.mkdir(parents=True, exist_ok=True)
    cap.bu.export(ob, OUT / "SM_Obsidian_V8.fbx")
    size = np.ptp(v, 0)
    body_w = 2 * float(v[v[:, 2] < 0.6, 1].max())
    info = {"source": "3D model generated from the concept reveal sheet's front, side and rear pictures; sized to the "
                      "sheet's numbers; finishes rebuilt; raised OBSIDIAN and V8 lettering added"
                      + ("; see-through glass over a hand-modelled cabin" if cabin else ""),
            "size_m": [round(float(q), 3) for q in size], "body_width_m": round(body_w, 3),
            "wheelbase_m": round(meta["front_axle_x"] - meta["rear_axle_x"], 3), "triangles": cap.bu.tris(ob),
            "front_overhang_m": round(float(v[:, 0].max()) - meta["front_axle_x"], 3),
            "rear_overhang_m": round(meta["rear_axle_x"] - float(v[:, 0].min()), 3),
            "wheel_radius_m": [round(meta["front_wheel_r"], 3), round(meta["rear_wheel_r"], 3)],
            "reproportioned": meta["stretch"], "generated_m": meta["generated"],
            "textures": ["T_ObsV8_Base.png", "T_ObsV8_MRC.png", "T_ObsV8_Glow.png"], "finish_share": fin["share"],
            "material_slots": {q: int((slot == q).sum()) for q in names}}
    json.dump(info, open(OUT / "obsidian_v8_capture.json", "w"), indent=1)
    say(f"SM_Obsidian_V8: {info['triangles']:,} triangles, {size[0]:.3f} x {size[1]:.3f} (body {body_w:.3f}) x "
        f"{size[2]:.3f} m, wheelbase {info['wheelbase_m']:.3f} m; slots {', '.join(names)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="", help="the generated model; not needed once --work holds its pieces")
    ap.add_argument("--work", default="/tmp/obsidian_reveal")
    ap.add_argument("--nose", default="-y", help="which way the generated model's nose points")
    ap.add_argument("--only", default=",".join(STAGES), help="stages to run: " + ", ".join(STAGES) + ", preview")
    ap.add_argument("--preview", default="", help="with --only preview: where to write the renders")
    ap.add_argument("--shots", default="front34,rear34,side")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--clay", action="store_true", help="preview the shape alone, in plain grey")
    ap.add_argument("--cabin", action="store_true", help="export: see-through glass over the hand-modelled cabin "
                                                         "(build_obsidian_cabin.py); the car then has six material slots")
    ap.add_argument("--out", default="", help="write the game files here instead of unreal/SourceArt/Obsidian (a trial)")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    if a.out:
        global OUT
        OUT = cap.OUT = Path(a.out)
    only = a.only.split(",")
    if "shape" in only:
        stage_shape(a.glb, work, a.nose)
    if "finish" in only:
        stage_finish(work)
    if "export" in only:
        stage_export(work, a.cabin)
    if "preview" in only:
        cap.preview(a.preview or str(work / "preview.png"), a.shots.split(","), a.samples, a.clay)


if __name__ == "__main__":
    main()
