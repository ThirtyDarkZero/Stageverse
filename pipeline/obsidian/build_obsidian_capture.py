"""The Obsidian V8 Founder Edition from Rob's 3D capture of the blueprint (Blender, bpy + numpy + scipy).

The capture (obsidian v8 3d model.glb, kept in the project files, not in the repo) is the blueprint sheet turned into
3D: four separate cars, each grown from one view (side, front, rear, top), plus the loose body panels, in one mesh
whose vertices are split along every texture seam. This combines them into one car:

  body    The side-view car is the only one with the right overall shape, and its surfaces are clean. Its seams are
          welded, it is scaled to the blueprint's length, width and height and warped along its length so the
          wheelbase is the blueprint's 2,667 mm while the wheels stay round. Only its left half is kept (the side the
          capture actually saw); the other half is its mirror, so the car is symmetrical.
  low     That half is reduced to a game mesh with new texture coordinates. The capture's colours are carried over,
          and the front-view and rear-view cars are photographed straight on: they are squashed in length, but their
          faces are the blueprint's own (headlights, emblem, intakes; light bar, exhaust, diffuser).
  finish  The capture's colours are baked lighting on a grey car, so they are only used to find what each bit is:
          paint, glass, intake, tyre, rim, gold, lamp. The nose and tail take theirs from the front and rear cars.
          The finish itself is new: carbon black clear coat, black glass, matt intakes, rubber, satin rims,
          Obsidian gold, lit lamps. Written as three textures.
  export  Mirror, weld the centre line, FBX.

Outputs unreal/SourceArt/Obsidian/: SM_Obsidian_V8.fbx (one material slot, CarCapture; frame: metres, nose +X, Z up,
origin on the ground under the middle of the car), T_ObsV8_Base.png, T_ObsV8_MRC.png (metallic, roughness, clear
coat), T_ObsV8_Glow.png, obsidian_v8_capture.json.

  /tmp/claude-0/bpyenv/bin/python3.11 -I pipeline/obsidian/build_obsidian_capture.py --glb "<capture.glb>"
      [--work /tmp/obsidian_capture] [--tris 300000] [--only body,low,finish,export] [--preview out.png]

Each stage keeps its result in --work, so a later stage can be run again on its own (--only finish,export).
--only preview --preview out.png renders the exported car in a dark studio.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import blender_util as bu  # noqa: E402

OUT = REPO / "unreal/SourceArt/Obsidian"
L, W, H, WB = 4.166, 1.880, 1.092, 2.667
FO, RO = 0.800, 0.699            # overhangs: the blueprint drawing's own proportions at its stated length and wheelbase
MIRROR_REACH = 0.6               # how far the door mirrors stand out, against the capture's
TEX = 4096
STAGES = ("body", "low", "finish", "export")


def say(*a):
    print(*a, flush=True)


# ---------------- small tools ----------------
def smoothstep(a, b, x):
    t = np.clip((np.asarray(x, np.float64) - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def lin(c):
    c = np.asarray(c, np.float32)
    return np.where(c < 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(c):
    c = np.clip(np.asarray(c, np.float32), 0, 1)
    return np.where(c < 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def reset():
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mesh(name, v, t, uv, attr=None):
    """Mesh from vertices, triangles and per-corner UVs (+ an optional per-vertex colour attribute 'W')."""
    import bpy  # type: ignore
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", np.asarray(v, np.float32).ravel())
    me.loops.add(len(t) * 3)
    me.polygons.add(len(t))
    me.loops.foreach_set("vertex_index", np.asarray(t, np.int32).ravel())
    me.polygons.foreach_set("loop_start", np.arange(0, len(t) * 3, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(t), 3, np.int32))
    me.update()
    me.uv_layers.new(name="UVMap").data.foreach_set("uv", np.asarray(uv, np.float32).reshape(-1, 2).ravel())
    if attr is not None:
        a = me.color_attributes.new(name="W", type="FLOAT_COLOR", domain="POINT")
        a.data.foreach_set("color", np.c_[np.asarray(attr, np.float32), np.ones(len(v), np.float32)].ravel())
    me.polygons.foreach_set("use_smooth", np.ones(len(t), bool))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def emit_material(kind, image=None, lift=0.0):
    """A material that emits a quantity raw: position, normal, or a texture (+ lift on every channel)."""
    import bpy  # type: ignore
    mat = bpy.data.materials.new(f"emit_{kind}")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out, em = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeEmission")
    nt.links.new(em.outputs[0], out.inputs["Surface"])
    if kind in ("position", "normal"):
        g = nt.nodes.new("ShaderNodeNewGeometry")
        nt.links.new(g.outputs["Position" if kind == "position" else "True Normal"], em.inputs["Color"])
    else:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = image
        add = nt.nodes.new("ShaderNodeVectorMath")
        add.operation = "ADD"
        add.inputs[1].default_value = (lift, lift, lift)
        nt.links.new(t.outputs["Color"], add.inputs[0])
        nt.links.new(add.outputs[0], em.inputs["Color"])
    return mat


def read_image(img):
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    return px.reshape(h, w, 4)[::-1]          # row 0 = top


class View:
    """What a piece looks like straight on from the front (sign +1) or the back (-1): per pixel the depth (x) and
    the colour, on a regular grid over y (0 .. 1.15, the left half) and z (-0.05 .. 1.2), 2 mm a pixel."""
    RES = 0.002
    Y0, Y1, Z0, Z1 = -0.02, 1.16, -0.05, 1.20

    def __init__(self, ob, sign, albedo, work, tag):
        import bpy  # type: ignore
        sc = bpy.context.scene
        sc.render.engine = "CYCLES"
        sc.cycles.device = "CPU"
        sc.cycles.samples = 1
        sc.cycles.use_denoising = False
        sc.cycles.pixel_filter_type = "BOX"
        sc.render.film_transparent = True
        sc.view_settings.view_transform = "Standard"
        st = sc.render.image_settings
        st.file_format, st.color_depth, st.color_mode = "OPEN_EXR", "32", "RGBA"
        w_m, h_m = 2.6, 1.5
        sc.render.resolution_x, sc.render.resolution_y = int(w_m / 0.001), int(h_m / 0.001)
        sc.render.resolution_percentage = 100
        cam = bu.camera(f"cam_{tag}", (sign * 10.0, 0.0, 0.55), (0.0, 0.0, 0.55), 50)
        cam.data.type = "ORTHO"
        cam.data.ortho_scale = w_m
        cam.data.clip_start, cam.data.clip_end = 0.1, 40.0
        sc.camera = cam
        for o in bpy.data.objects:
            if o.type == "MESH":
                o.hide_render = o is not ob
        got = {}
        for kind in ("position", "albedo"):
            ob.data.materials.clear()
            ob.data.materials.append(emit_material(kind, albedo))
            sc.render.filepath = str(work / f"view_{tag}_{kind}.exr")
            bpy.ops.render.render(write_still=True)
            img = bpy.data.images.load(sc.render.filepath)
            img.colorspace_settings.name = "Non-Color"
            got[kind] = read_image(img).copy()
            bpy.data.images.remove(img)
        bpy.data.objects.remove(cam, do_unlink=True)
        pos, col = got["position"], got["albedo"]
        ok = pos[..., 3] > 0.999
        ys = np.arange(self.Y0, self.Y1, self.RES)
        zs = np.arange(self.Z1, self.Z0, -self.RES)          # row 0 = top
        # the render is a regular grid in y and z already: find its pixel <-> metre mapping from the positions
        rr, cc = np.nonzero(ok)
        ay, by = np.polyfit(cc, pos[rr, cc, 1], 1)
        az, bz = np.polyfit(rr, pos[rr, cc, 2], 1)
        ci = np.clip(np.round((ys - by) / ay).astype(int), 0, pos.shape[1] - 1)
        ri = np.clip(np.round((zs - bz) / az).astype(int), 0, pos.shape[0] - 1)
        self.ok = ok[np.ix_(ri, ci)]
        self.x = np.where(self.ok, pos[..., 0][np.ix_(ri, ci)], np.nan)
        self.rgb = col[..., :3][np.ix_(ri, ci)] * self.ok[..., None]
        self.sign = sign

    def index(self, y, z):
        c = np.clip(np.round((np.abs(y) - self.Y0) / self.RES).astype(int), 0, self.ok.shape[1] - 1)
        r = np.clip(np.round((self.Z1 - z) / self.RES).astype(int), 0, self.ok.shape[0] - 1)
        return r, c

    def blurred(self, sigma_m):
        from scipy import ndimage
        s = sigma_m / self.RES
        m = ndimage.gaussian_filter(self.ok.astype(np.float32), s)
        d = ndimage.gaussian_filter(np.where(self.ok, self.x, 0.0).astype(np.float32), s)
        return np.where(m > 0.05, d / np.maximum(m, 1e-6), np.nan), m


# ---------------- 1. the capture's pieces ----------------
def load_capture(glb, work):
    """-> {side, front, rear: (v, t, uv)} in the car frame at blueprint scale, and the albedo image path."""
    import bpy  # type: ignore
    cache = work / "pieces.npz"
    if cache.exists():
        d = np.load(cache)
        return {n: (d[f"{n}_v"], d[f"{n}_t"], d[f"{n}_uv"]) for n in ("side", "front", "rear")}, float(d["kx"])
    reset()
    bpy.ops.import_scene.gltf(filepath=str(glb))
    ob = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.vertices))
    me = ob.data
    n = len(me.vertices)
    v = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", v)
    w = (np.c_[v.reshape(-1, 3), np.ones(n)] @ np.array(ob.matrix_world).T)[:, :3]
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    tv = np.empty(nt * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tv)
    tl = np.empty(nt * 3, np.int32)
    me.loop_triangles.foreach_get("loops", tl)
    tv, tl = tv.reshape(-1, 3), tl.reshape(-1, 3)
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers[0].data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    for im in bpy.data.images:
        if im.size[0] and "basecolor" in im.name.lower():
            im.filepath_raw = str(work / "capture_albedo.png")
            im.file_format = "PNG"
            im.save()
    # the sheet stands in the XZ plane: top row = side view, front view, rear view; bottom row = top view, panels
    zs = np.sort(w[:, 2])
    gap = np.argmax(np.diff(zs[::200]))
    z_split = float(zs[::200][gap] + zs[::200][gap + 1]) / 2
    top = w[:, 2] > z_split
    xs = np.sort(w[top, 0])[::200]
    cuts = np.sort(np.argsort(np.diff(xs))[-2:])
    x1, x2 = [float(xs[c] + xs[c + 1]) / 2 for c in cuts]
    masks = {"side": top & (w[:, 0] < x1), "front": top & (w[:, 0] >= x1) & (w[:, 0] < x2), "rear": top & (w[:, 0] >= x2)}
    out = {}
    for name, m in masks.items():
        f = m[tv[:, 0]]
        t = tv[f]
        used = np.unique(t)
        re = np.full(n, -1, np.int64)
        re[used] = np.arange(len(used))
        p = w[used].astype(np.float64)
        c = (p.min(0) + p.max(0)) / 2
        p -= [c[0], c[1], p[:, 2].min()]
        # car frame: nose +x, left +y, up +z (the side view shows the car's left side, nose to the sheet's left)
        q = {"side": np.stack([-p[:, 0], -p[:, 1], p[:, 2]], 1), "front": np.stack([-p[:, 1], p[:, 0], p[:, 2]], 1),
             "rear": np.stack([p[:, 1], -p[:, 0], p[:, 2]], 1)}[name]
        low = q[:, 2] < 0.55 * q[:, 2].max()                     # below the mirrors: the body's own width
        q[:, 1] -= (np.percentile(q[low, 1], 0.05) + np.percentile(q[low, 1], 99.95)) / 2
        bw = 2 * np.percentile(np.abs(q[low, 1]), 99.9)
        ln, hh = q[:, 0].max() - q[:, 0].min(), q[:, 2].max()
        # side: its own length; front and rear are squashed in length, so their depth takes the width's scale
        q *= np.array([L / ln if name == "side" else W / bw, W / bw, H / hh])
        if name == "side":
            kx = (H / hh) / (L / ln)             # x must stretch by this at a wheel for the wheel to be round
        q[:, 0] -= (q[:, 0].max() + q[:, 0].min()) / 2 if name == "side" else (q[:, 0].max() if name == "front" else q[:, 0].min())
        out[name] = (q.astype(np.float32), re[t].astype(np.int32), uv[tl[f]].astype(np.float32))
        print(f"capture: {name} car {len(used):,} vertices, {len(t):,} triangles, raw L {ln:.3f} W {bw:.3f} H {hh:.3f}")
    np.savez(cache, kx=kx, **{f"{n}_{k}": a for n, (v_, t_, u_) in out.items() for k, a in (("v", v_), ("t", t_), ("uv", u_))})
    return out, float(kx)


# ---------------- body: the side-view car at blueprint size ----------------
def weld(v, t, uv):
    """The capture's vertices are split along every texture seam; put them back together."""
    key = np.round(np.asarray(v, np.float64) * 2e5).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    t2 = inv[t]
    ok = (t2[:, 0] != t2[:, 1]) & (t2[:, 1] != t2[:, 2]) & (t2[:, 0] != t2[:, 2])
    return v[first], t2[ok].astype(np.int32), uv[ok]


def open_edges(t):
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), 1)
    _, n = np.unique(e, axis=0, return_counts=True)
    return int((n == 1).sum())


def to_blueprint(v, t, uv, kx):
    """Side-view car -> blueprint length and wheelbase with round wheels (kx: the x stretch a wheel needs);
    the left half only. -> v, t, uv, meta"""
    v = v.astype(np.float64)
    axles = []
    for guess in (1.05, -1.49):                              # the contact patches give the axle positions
        m = (np.abs(v[:, 0] - guess) < 0.55) & (np.abs(v[:, 1]) > 0.62) & (v[:, 2] < 0.9)
        p = v[m]
        low = p[p[:, 2] < 0.02]
        axles.append((low[:, 0].min() + low[:, 0].max()) / 2)
    xf, xr = axles
    nose, tail = v[:, 0].max(), v[:, 0].min()
    g = np.linspace(tail, nose, 8000)

    def box(c):
        hw, e = 0.36 / kx + 0.06, 0.10
        return smoothstep(0, 1, (hw + e - np.abs(g - c)) / e)

    wf, wr = box(xf), box(xr)
    free = 1 - np.maximum(wf, wr)
    dx = g[1] - g[0]
    integ = lambda k: np.concatenate([[0], np.cumsum((k[1:] + k[:-1]) / 2 * dx)])  # noqa: E731
    Iw, Im, In, It = integ(kx * np.maximum(wf, wr)), integ(free * ((g < xf) & (g > xr))), integ(free * (g >= xf)), integ(free * (g <= xr))
    iF, iR = np.searchsorted(g, xf), np.searchsorted(g, xr)
    A = np.array([[Im[iF] - Im[iR], In[iF] - In[iR], It[iF] - It[iR]],
                  [Im[-1] - Im[iF], In[-1] - In[iF], It[-1] - It[iF]],
                  [Im[iR], In[iR], It[iR]]])
    b = np.array([WB - (Iw[iF] - Iw[iR]), FO - (Iw[-1] - Iw[iF]), RO - Iw[iR]])
    km, kn, kt = np.linalg.solve(A, b)
    X = Iw + km * Im + kn * In + kt * It
    X -= (X[0] + X[-1]) / 2
    v[:, 0] = np.interp(v[:, 0], g, X)
    fx, rx = float(np.interp(xf, g, X)), float(np.interp(xr, g, X))
    say(f"body: wheels kept round (x {kx:.3f}), cabin x {km:.3f}, nose x {kn:.3f}, tail x {kt:.3f}; "
        f"axles at {fx:+.3f} and {rx:+.3f}, wheelbase {fx - rx:.3f} m")
    keep = (v[t][:, :, 1] >= 0).any(1)                      # left half: straddlers are snapped to the centre plane
    t, uv = t[keep], uv[keep]
    used = np.unique(t)
    re = np.full(len(v), -1, np.int64)
    re[used] = np.arange(len(used))
    v, t = v[used], re[t]
    v[:, 1] = np.maximum(v[:, 1], 0.0)
    out = v[:, 1] > W / 2                                   # the mirrors: the capture sets them too far out
    v[out, 1] = W / 2 + (v[out, 1] - W / 2) * MIRROR_REACH
    return v, t.astype(np.int32), uv, {"front_axle_x": fx, "rear_axle_x": rx, "wheel_stretch": kx}


def wheel_radius(v, cx):
    """Tyre radius at an axle: the circle through the bottom of the tread."""
    m = (v[:, 1] > 0.70) & (v[:, 1] < 0.88) & (v[:, 2] < 0.30) & (np.abs(v[:, 0] - cx) < 0.45)
    p = v[m]
    bins = np.arange(-0.30, 0.301, 0.01)
    xi = np.digitize(p[:, 0] - cx, bins)
    env = np.array([p[xi == i, 2].min() if (xi == i).any() else np.nan for i in range(1, len(bins))])
    xc = (bins[:-1] + bins[1:]) / 2
    ok = ~np.isnan(env) & (env < 0.2)
    radii = np.arange(0.28, 0.42, 0.002)
    err = [np.mean((env[ok] - (r - np.sqrt(np.maximum(r * r - xc[ok] ** 2, 0)))) ** 2) for r in radii]
    return float(radii[int(np.argmin(err))])


def settle_windscreen(v, t, rounds=160):
    """The windscreen is one smooth sheet of glass; the capture leaves ripples and false creases in it that a mirror
    finish shows up. Relax them (to about 4 cm across), holding the glass's edge where it is."""
    from scipy import sparse
    n = len(v)
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    nz = np.bincount(t.ravel(), np.repeat(fn[:, 2] / np.maximum(np.linalg.norm(fn, axis=1), 1e-12), 3), n)
    nz /= np.maximum(np.bincount(t.ravel(), minlength=n), 1)
    w = windscreen(v[:, 0] - 0.03, v[:, 1] + 0.03, np.where(v[:, 2] > 0.75, nz, 0.0)) \
        * smoothstep(0.0, 0.03, WS_SCUTTLE - 0.03 - v[:, 0])
    move = np.nonzero(w > 0)[0]
    if not len(move):
        return v
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e = np.unique(np.concatenate([e, e[:, ::-1]]), axis=0)
    e = e[w[e[:, 0]] > 0]
    centre = v[:, 1] < 1e-6
    A = sparse.csr_matrix((np.where(centre[e[:, 0]] & ~centre[e[:, 1]], 2.0, 1.0), (e[:, 0], e[:, 1])), shape=(n, n))
    A = sparse.diags(1.0 / np.maximum(np.asarray(A.sum(1)).ravel(), 1e-9)) @ A
    v = v.copy()
    before = v[move].copy()
    for _ in range(rounds):
        v[move] += (w[move, None] * 0.6) * ((A @ v)[move] - v[move])
        v[centre, 1] = 0.0
    say(f"body: windscreen relaxed, {len(move):,} vertices, moved up to {np.abs(v[move] - before).max() * 1000:.0f} mm")
    return v


def stage_body(pieces, kx, work):
    v, t, uv = pieces["side"]
    n0 = len(v)
    v, t, uv = weld(v, t, uv)
    say(f"body: seams welded, {n0:,} -> {len(v):,} vertices, {open_edges(t):,} open edges left")
    v, t, uv, meta = to_blueprint(v, t, uv, kx)
    v = settle_windscreen(v, t)
    meta["front_wheel_r"], meta["rear_wheel_r"] = wheel_radius(v, meta["front_axle_x"]), wheel_radius(v, meta["rear_axle_x"])
    say(f"body: left half {len(t):,} triangles; wheel radius front {meta['front_wheel_r']:.3f} m, rear {meta['rear_wheel_r']:.3f} m")
    np.savez(work / "body.npz", v=v.astype(np.float32), t=t, uv=uv)
    json.dump(meta, open(work / "body.json", "w"))


# ---------------- low: the game mesh, its texture layout, and what the capture shows on it ----------------
LIFT = 0.25


def bake(ob, kind, image=None, source=None, size=TEX):
    """Bake a raw quantity into ob's UV layout: its own position or normal, or (source given) the texture of
    another, finer mesh lying on it. -> size x size x 4 float, row 0 at the top; the last channel is 1 where
    something landed (the texture is lifted by LIFT while it is baked, so black still counts as found)."""
    import bpy  # type: ignore
    img = bpy.data.images.new(f"bake_{kind}", size, size, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    if source is None:
        mat = emit_material(kind, image)
    else:
        mat = bpy.data.materials.new("bake_target")
        mat.use_nodes = True
        source.data.materials.clear()
        source.data.materials.append(emit_material("texture", image, LIFT))
    tx = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tx.image = img
    mat.node_tree.nodes.active = tx
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 1
    for o in bpy.data.objects:
        o.hide_render = False
        o.select_set(o is ob or o is source)
    bpy.context.view_layer.objects.active = ob
    bk = sc.render.bake
    bk.margin = 0
    bk.use_clear = True
    bk.use_selected_to_active = source is not None
    bk.cage_extrusion = 0.006
    bk.max_ray_distance = 0.03
    bpy.ops.object.bake(type="EMIT")
    out = read_image(img).copy()
    bpy.data.images.remove(img)
    out[..., 3] = np.abs(out[..., :3]).sum(-1) > (1.5 * LIFT if source is not None else 0.0)
    if source is not None:
        out[..., :3] = np.maximum(out[..., :3] - LIFT, 0.0)
    return out


def padded_albedo(pieces, work):
    """The capture's colour texture with every island's rim replaced by the colour just inside it: the texture is a
    JPEG, and its islands have dark, smeared rims that would show as lines along every seam."""
    from PIL import Image
    from scipy import ndimage
    path = work / "capture_albedo_padded.png"
    if path.exists():
        return path
    alb = np.asarray(Image.open(work / "capture_albedo.png").convert("RGB"))
    cover = np.zeros(alb.shape[:2], bool)
    for name, (v, t, uv) in pieces.items():
        reset()
        cover |= bake(make_mesh(name, v, t, uv), "position", size=alb.shape[0])[..., 3] > 0.5
    core = ndimage.binary_erosion(cover, iterations=3)
    idx = ndimage.distance_transform_edt(~core, return_distances=False, return_indices=True)
    Image.fromarray(alb[idx[0], idx[1]]).save(path)
    say(f"capture colours: island rims cleaned ({cover.mean() * 100:.0f}% of the texture is used)")
    return path


def read_mesh(ob):
    me = ob.data
    v = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", v)
    me.calc_loop_triangles()
    n = len(me.loop_triangles)
    tv, tl = np.empty(n * 3, np.int32), np.empty(n * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tv)
    me.loop_triangles.foreach_get("loops", tl)
    uv = np.empty(len(me.loops) * 2, np.float32)
    me.uv_layers.active.data.foreach_get("uv", uv)
    return v.reshape(-1, 3), tv.reshape(-1, 3), uv.reshape(-1, 2)[tl.reshape(-1, 3)]


def stage_low(pieces, work, tris):
    import bpy  # type: ignore
    import bmesh  # type: ignore
    pad = padded_albedo(pieces, work)
    d = np.load(work / "body.npz")
    v, t, uv = d["v"], d["t"], d["uv"]
    reset()
    albedo = bpy.data.images.load(str(pad))
    hi = make_mesh("hi", v, t, uv)
    lo = make_mesh("lo", v, t, uv)
    bu.activate(lo)
    mod = lo.modifiers.new("dec", "DECIMATE")
    mod.ratio = min(1.0, (tris / 2) / len(t))
    mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bm = bmesh.new()
    bm.from_mesh(lo.data)
    for e in bm.edges:                                       # the cut down the middle stays on the centre plane
        if e.is_boundary:
            for q in e.verts:
                if q.co.y < 0.01:
                    q.co.y = 0.0
    bm.to_mesh(lo.data)
    bm.free()
    layers = lo.data.uv_layers
    while len(layers):
        layers.remove(layers[0])
    layers.new(name="UVMap")
    bu.activate(lo)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.0015, area_weight=0.0)
    bpy.ops.object.mode_set(mode="OBJECT")
    lv, lt, luv = read_mesh(lo)
    say(f"low: {len(lt):,} triangles for the half, new texture layout")
    np.savez(work / "low.npz", v=lv, t=lt, uv=luv)
    P = bake(lo, "position")
    N = bake(lo, "normal")
    A = bake(lo, "albedo", albedo, source=hi)
    valid = P[..., 3] > 0.5
    say(f"low: texture {valid.mean() * 100:.0f}% used, capture colours found for {(A[..., 3] > 0.5)[valid].mean() * 100:.1f}% of it")
    np.save(work / "atlas_pos.npy", P[..., :3].astype(np.float32))
    np.save(work / "atlas_nrm.npy", N[..., :3].astype(np.float16))
    np.save(work / "atlas_alb.npy", A.astype(np.float16))
    np.save(work / "atlas_valid.npy", valid)
    del P, N, A
    bpy.data.objects.remove(hi, do_unlink=True)
    views = {}
    for key, sign in (("front", 1), ("rear", -1)):           # the blueprint's own faces, and what the body shows there
        dv, dt, du = pieces[key]
        donor = make_mesh(key, dv, dt, du)
        vw = View(donor, sign, albedo, work, key)
        views[f"{key}_ok"], views[f"{key}_rgb"] = vw.ok, vw.rgb.astype(np.float16)
        bpy.data.objects.remove(donor, do_unlink=True)
        vb = View(lo, sign, albedo, work, f"body_{key}")
        views[f"{key}_body_x"] = vb.x.astype(np.float32)
    np.savez(work / "views.npz", **views)
    say("low: front and rear faces photographed")


# ---------------- finish: what each bit of the surface is, and its new look ----------------
#            base colour (linear)        metal rough coat
LOOKS = {"paint": ((0.010, 0.010, 0.012), 0.00, 0.30, 1.0),      # carbon black under clear coat
         "glass": ((0.003, 0.004, 0.005), 0.00, 0.03, 0.0),
         "matt": ((0.006, 0.006, 0.006), 0.00, 0.60, 0.0),       # intakes, grilles, arch liners, underbody
         "tyre": ((0.011, 0.011, 0.011), 0.00, 0.86, 0.0),
         "rim": ((0.120, 0.112, 0.104), 1.00, 0.34, 0.0),        # satin gunmetal
         "gold": ((0.780, 0.560, 0.280), 1.00, 0.26, 0.6),       # Obsidian gold: calipers, emblems
         "amber": ((0.500, 0.140, 0.010), 0.00, 0.10, 0.0),      # side markers
         "red": ((0.250, 0.006, 0.004), 0.00, 0.08, 0.0),        # tail lamp lens
         "white": ((0.750, 0.780, 0.820), 0.00, 0.08, 0.0)}      # running-light strips
COAT_ROUGHNESS = 0.05            # the clear coat: a touch off a perfect mirror, which shows every ripple of a captured surface
GLOWS = {"amber": (1.0, 0.35, 0.02), "red": (1.0, 0.03, 0.01), "white": (0.85, 0.92, 1.0)}
GLOW_LEVEL = {"amber": 0.25, "red": 1.0, "white": 1.0}
ORDER = ("white", "red", "amber", "gold", "glass", "tyre", "rim", "matt")    # which wins where two overlap; the rest is paint

WS_HEAD = (0.30, 0.51)           # windscreen: the roof's front edge (x), and the half width of the glass there
WS_BASE = (0.80, 0.78)           # where the A-pillar meets the scuttle
WS_SCUTTLE = 0.97                # x of the glass's lower edge on the centre line
SIDE_GLASS_LUM = 0.030           # the side glass is darker than this (linear) in the capture
MATT_LUM = (0.003, 0.006)        # black holes in the capture: darker than this
HEAD_Y, HEAD_Z = (0.62, 0.92), (0.42, 0.70)    # where the headlight sits in the front view
FACE_REACH = (0.45, 0.80)        # how far back from the nose or tail the front and rear views are used, m


def windscreen(x, y, nz):
    """The capture paints the windscreen like the bodywork, so it is found by where it is: between the roof's
    front edge and the scuttle, inside the A-pillars. -> 0..1"""
    e = 0.012
    pillar = WS_HEAD[1] + (x - WS_HEAD[0]) / (WS_BASE[0] - WS_HEAD[0]) * (WS_BASE[1] - WS_HEAD[1])
    scuttle = WS_SCUTTLE - (WS_SCUTTLE - WS_BASE[0]) * np.clip(y / WS_BASE[1], 0, 1.3) ** 2
    k = smoothstep(0, e, x - WS_HEAD[0]) * smoothstep(0, e, scuttle - x) * smoothstep(0, e, pillar - y)
    return k * (nz > 0.2)


def tones(a):
    """-> luminance, saturation, orange/gold mask, red mask of linear colours"""
    lum = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    mx, mn = a.max(-1), a.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-4)
    red = (a[..., 0] > 3.0 * np.maximum(a[..., 1], a[..., 2])) & (mx > 0.06)
    orange = (a[..., 0] > a[..., 1] * 1.5) & (a[..., 1] > a[..., 2] * 1.3) & (sat > 0.5) & (mx > 0.05) & ~red
    return lum, sat, orange, red


def tidy(mask, close=3, smallest=300):
    """A lamp or emblem outline as drawn, without the specks and gaps the capture leaves in it."""
    from scipy import ndimage
    m = ndimage.binary_closing(mask, iterations=close)
    lab, n = ndimage.label(m)
    if n:
        size = ndimage.sum(m, lab, np.arange(1, n + 1))
        m = np.isin(lab, 1 + np.nonzero(size >= smallest)[0])
    return m


def face_marks(key, ok, rgb):
    """What the front-view or rear-view car shows on its face, on that view's own grid (y across, z up).
    -> {finish: mask}, and where the face's own middle is (its emblem), m"""
    lum, sat, orange, red = tones(rgb.astype(np.float32))
    ys = View.Y0 + np.arange(ok.shape[1]) * View.RES
    zs = View.Z1 - np.arange(ok.shape[0]) * View.RES
    Y, Z = np.meshgrid(ys, zs)
    emblem = tidy(orange & ok & (Y < 0.22) & (Z > 0.42) & (Z < 0.80), 2, 60)
    centre = float(Y[emblem].mean()) if emblem.sum() > 60 else 0.0
    marks = {"gold": emblem}
    if key == "front":
        lamp = (Y > HEAD_Y[0]) & (Y < HEAD_Y[1]) & (Z > HEAD_Z[0]) & (Z < HEAD_Z[1]) & ok
        marks["white"] = tidy(lamp & (lum > 0.30) & (sat < 0.3), 2, 200)
    else:
        marks["red"] = tidy(red & ok & (Z > 0.55) & (rgb[..., 0] > 0.18), 4, 1500)
    return marks, centre


def stage_finish(work):
    from scipy import ndimage
    P = np.load(work / "atlas_pos.npy")
    N = np.load(work / "atlas_nrm.npy").astype(np.float32)
    A = np.load(work / "atlas_alb.npy").astype(np.float32)
    valid = np.load(work / "atlas_valid.npy")
    meta = json.load(open(work / "body.json"))
    V = np.load(work / "views.npz")
    x, y, z = P[..., 0], P[..., 1], P[..., 2]
    nx, ny, nz = N[..., 0], N[..., 1], N[..., 2]
    have = (A[..., 3] > 0.5) & valid
    idx = ndimage.distance_transform_edt(~have, return_distances=False, return_indices=True)
    a = A[..., :3][idx[0], idx[1]]
    del A
    lum, sat, orange, red = tones(a)
    soft = lambda m, s=0.8: np.clip(ndimage.gaussian_filter(m.astype(np.float32), s), 0, 1)  # noqa: E731
    k = {}
    # wheels: by where they are
    wheel = np.zeros(lum.shape, np.float32)
    tyre = np.zeros(lum.shape, np.float32)
    liner = np.zeros(lum.shape, bool)
    for cx, R in ((meta["front_axle_x"], meta["front_wheel_r"]), (meta["rear_axle_x"], meta["rear_wheel_r"])):
        rr = np.hypot(x - cx, z - R)
        inside = (rr < R + 0.012) & (y > 0.49) & valid
        wheel = np.maximum(wheel, inside)
        tyre = np.maximum(tyre, inside * smoothstep(0.745 * R, 0.765 * R, rr))
        toward = ((cx - x) * nx + (R - z) * nz) / np.maximum(rr, 1e-3)
        liner |= (rr < R + 0.16) & (z < 2 * R + 0.16) & (y < 0.49) & (y > 0.22) & ((toward > 0.4) | (ny > 0.7)) & valid
    body = valid & (wheel < 0.5)
    k["tyre"] = tyre
    k["gold"] = soft(orange & (wheel > 0.5)) * (1 - tyre)
    k["rim"] = wheel * (1 - tyre)
    # glass
    lum_s = ndimage.gaussian_filter(lum, 1.5)
    side_zone = (z > 0.84) & (x > -0.45) & (x < 0.64) & (ny > 0.3) & (y > 0.45) & body
    side = ndimage.binary_closing(side_zone & (lum_s < SIDE_GLASS_LUM), iterations=20) & side_zone
    side = ndimage.binary_opening(ndimage.binary_fill_holes(side), iterations=6)
    k["glass"] = np.maximum(soft(side, 1.2), windscreen(x, y, nz) * body)
    # lamps the capture shows on the body itself
    k["amber"] = soft(orange & body & (lum > 0.08) & (z > 0.3))
    k["red"] = soft(red & body & (x < -L / 2 + 0.9))
    k["white"] = np.zeros(lum.shape, np.float32)
    # the blueprint's own faces: lamps and emblems from the front-view and rear-view cars, laid on straight
    nose, tail = float(x[valid].max()), float(x[valid].min())
    row = np.clip(np.round((View.Z1 - z) / View.RES).astype(int), 0, V["front_ok"].shape[0] - 1)
    col = lambda yy: np.clip(np.round((yy - View.Y0) / View.RES).astype(int), 0, V["front_ok"].shape[1] - 1)  # noqa: E731
    for key, sign, end in (("front", 1, nose), ("rear", -1, tail)):
        marks, centre = face_marks(key, V[f"{key}_ok"], V[f"{key}_rgb"])
        seen = np.nan_to_num(np.abs(x - V[f"{key}_body_x"][row, col(y)]), nan=1.0) < 0.02     # what you see straight on
        w = seen * smoothstep(0.25, 0.50, nx * sign) * (1 - smoothstep(FACE_REACH[0], FACE_REACH[1], (end - x) * sign))
        there = col(centre + y * (W / 2 - centre) / (W / 2))       # the face's own middle goes on the car's
        for name, mask in marks.items():
            k[name] = np.maximum(k[name], soft(mask[row, there] & (w > 0.5) & body))
        say(f"finish: {key} view gives " + ", ".join(f"{n} ({int(m.sum()):,} px)" for n, m in marks.items())
            + f"; its middle sits {centre * 1000:.0f} mm off centre")
    # matt black: what the capture shows as black holes, the arch liners, the underside
    dark = (1 - smoothstep(MATT_LUM[0], MATT_LUM[1], lum_s)) * body
    under = ((nz < -0.6) & (z < 0.30) & body).astype(np.float32)
    k["matt"] = np.clip(np.maximum(np.maximum(dark, under), liner), 0, 1)
    left = valid.astype(np.float32)
    for name in ORDER:
        k[name] = np.clip(k[name], 0, 1) * left
        left = left - k[name]
    k["paint"] = left
    base = np.zeros(lum.shape + (3,), np.float32)
    mrc = np.zeros(lum.shape + (3,), np.float32)
    glow = np.zeros(lum.shape + (3,), np.float32)
    share = {}
    for name, (colour, me, ro, co) in LOOKS.items():
        base += k[name][..., None] * np.array(colour, np.float32)
        mrc += k[name][..., None] * np.array((me, ro, co), np.float32)
        if name in GLOWS:
            glow += k[name][..., None] * np.array(GLOWS[name], np.float32) * GLOW_LEVEL[name]
        share[name] = round(float(k[name].sum() / valid.sum()), 4)
    # fill the gaps between the UV islands so mip-mapping never pulls in black or another island
    idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    base, mrc, glow = (q[idx[0], idx[1]] for q in (base, mrc, glow))
    OUT.mkdir(parents=True, exist_ok=True)
    save_png(OUT / "T_ObsV8_Base.png", base, True)
    save_png(OUT / "T_ObsV8_MRC.png", mrc, False)
    save_png(OUT / "T_ObsV8_Glow.png", glow, True)
    json.dump(share, open(work / "finish.json", "w"))
    key = {"paint": (0.25, 0.25, 0.3), "glass": (0.1, 0.5, 1.0), "matt": (0.02, 0.02, 0.02), "tyre": (0.3, 0.15, 0.05),
           "rim": (0.6, 0.6, 0.6), "gold": (1.0, 0.75, 0.1), "amber": (1.0, 0.4, 0.0), "red": (1.0, 0.0, 0.0), "white": (0.6, 1.0, 0.6)}
    chart = sum(k[n][..., None] * np.array(c, np.float32) for n, c in key.items())
    save_png(work / "classes.png", chart[idx[0], idx[1]], False)          # a check picture: which finish went where
    say("finish: " + ", ".join(f"{n} {s * 100:.1f}%" for n, s in share.items()))


def save_png(path, arr, srgb_out):
    from PIL import Image
    a = srgb(arr) if srgb_out else np.clip(arr, 0, 1)
    Image.fromarray((a * 255 + 0.5).astype(np.uint8)).save(path, optimize=True)


# ---------------- export: the whole car ----------------
def shading_normals(v, t, rounds=12, crease=0.90):
    """Vertex normals averaged with their neighbours' where the surface is smooth and left alone across creases:
    a mirror finish shows every ripple of a captured surface, and this calms them without moving anything."""
    from scipy import sparse
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    n = np.stack([np.bincount(t.ravel(), np.repeat(fn[:, c], 3), len(v)) for c in range(3)], 1)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e = np.unique(np.concatenate([e, e[:, ::-1]]), axis=0)
    for _ in range(rounds):
        like = np.clip(((n[e[:, 0]] * n[e[:, 1]]).sum(1) - crease) / (1 - crease), 0, 1)
        n = n + sparse.csr_matrix((like, (e[:, 0], e[:, 1])), shape=(len(v), len(v))) @ n
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return n


def stage_export(work):
    """Mirror the half, weld the centre line and ease the fold the mirror leaves there. -> FBX + json"""
    import bpy  # type: ignore
    import bmesh  # type: ignore
    d = np.load(work / "low.npz")
    v, t, uv = d["v"].astype(np.float64), d["t"], d["uv"]
    meta = json.load(open(work / "body.json"))
    share = json.load(open(work / "finish.json")) if (work / "finish.json").exists() else {}
    reset()
    n = len(v)
    ob = make_mesh("SM_Obsidian_V8", np.concatenate([v, v * np.array([1, -1, 1])]), np.concatenate([t, t[:, ::-1] + n]),
                   np.concatenate([uv, uv[:, ::-1]]))
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=[q for q in bm.verts if abs(q.co.y) < 1e-5], dist=2e-4)
    bmesh.ops.delete(bm, geom=[q for q in bm.verts if not q.link_faces], context="VERTS")
    band = [q for q in bm.verts if abs(q.co.y) < 0.025]
    for _ in range(4):
        bmesh.ops.smooth_vert(bm, verts=band, factor=0.5, use_axis_x=True, use_axis_y=False, use_axis_z=True)
    bm.to_mesh(ob.data)
    bm.free()
    co = np.empty(len(ob.data.vertices) * 3, np.float32)
    ob.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    co[:, 2] -= co[:, 2].min()
    ob.data.vertices.foreach_set("co", co.ravel())
    ob.data.update()
    ob.data.polygons.foreach_set("use_smooth", np.ones(len(ob.data.polygons), bool))
    tv = np.empty(len(ob.data.polygons) * 3, np.int32)
    ob.data.polygons.foreach_get("vertices", tv)
    ob.data.normals_split_custom_set_from_vertices(shading_normals(co.astype(np.float64), tv.reshape(-1, 3)).tolist())
    ob.data.materials.clear()
    ob.data.materials.append(bpy.data.materials.new("CarCapture"))
    size = co.max(0) - co.min(0)
    body_w = 2 * np.percentile(np.abs(co[co[:, 2] < 0.6, 1]), 99.9)
    OUT.mkdir(parents=True, exist_ok=True)
    bu.export(ob, OUT / "SM_Obsidian_V8.fbx")
    info = {"source": "Rob's 3D capture of the blueprint: side-view car for the body, front and rear cars for the faces; "
                      "finishes rebuilt",
            "size_m": [round(float(s), 3) for s in size], "body_width_m": round(float(body_w), 3),
            "wheelbase_m": round(meta["front_axle_x"] - meta["rear_axle_x"], 3), "triangles": bu.tris(ob),
            "front_overhang_m": round(float(co[:, 0].max()) - meta["front_axle_x"], 3),
            "rear_overhang_m": round(meta["rear_axle_x"] - float(co[:, 0].min()), 3),
            "wheel_radius_m": [round(meta["front_wheel_r"], 3), round(meta["rear_wheel_r"], 3)],
            "textures": ["T_ObsV8_Base.png", "T_ObsV8_MRC.png", "T_ObsV8_Glow.png"], "finish_share": share}
    json.dump(info, open(OUT / "obsidian_v8_capture.json", "w"), indent=1)
    say(f"SM_Obsidian_V8: {bu.tris(ob):,} triangles, {size[0]:.3f} x {size[1]:.3f} (body {body_w:.3f}) x {size[2]:.3f} m, "
        f"wheelbase {info['wheelbase_m']:.3f} m")


# ---------------- preview ----------------
SHOTS = {"front34": ((4.6, -3.6, 1.25), (0.1, 0, 0.5), 45), "rear34": ((-4.6, 3.6, 1.35), (-0.1, 0, 0.5), 45),
         "side": ((0.0, 7.5, 0.75), (0, 0, 0.52), 50), "front": ((7.0, 0.0, 0.75), (0, 0, 0.52), 60),
         "rear": ((-7.0, 0.0, 0.8), (0, 0, 0.52), 60), "high": ((3.2, 2.6, 3.4), (0, 0, 0.4), 40),
         "cabin": ((2.5, -2.3, 1.75), (0.25, 0, 0.62), 60), "door": ((0.45, -2.6, 1.15), (0.2, 0, 0.66), 50)}
# the car with a cabin: what its other material slots wear in the preview (as unreal/Scripts/build_obsidian.py dresses them)
PREVIEW_LOOKS = {"CarGlass": dict(color=(0.01, 0.012, 0.015), rough=0.03, alpha=0.6),
                 "V8_Interior": dict(color=(0.012, 0.012, 0.013), rough=0.6),
                 "V8_Leather": dict(color=(0.42, 0.25, 0.13), rough=0.55),
                 "V8_Bronze": dict(color=(0.50, 0.36, 0.22), rough=0.35, metal=1.0),
                 "V8_Screen": dict(color=(0.01, 0.01, 0.012), rough=0.2, emit=2.0, emit_color=(0.25, 0.55, 1.0))}


def preview(path, shots, samples=64, clay=False):
    """The exported car in a dark studio, with the three textures wired the way the Unreal material uses them."""
    import bpy  # type: ignore
    reset()
    bpy.ops.import_scene.fbx(filepath=str(OUT / "SM_Obsidian_V8.fbx"))
    ob = next(o for o in bpy.data.objects if o.type == "MESH")
    mat = bpy.data.materials.new("PreviewCarCapture")
    mat.use_nodes = True
    skins = [i for i, m in enumerate(ob.data.materials) if m and m.name.startswith("CarCapture")]
    if len(ob.data.materials) > 1 and skins:        # the car with a cabin: the body's slot wears the textures,
        for i in skins:                             # the glass and the cabin their own finishes (PREVIEW_LOOKS)
            ob.data.materials[i] = mat
    else:
        ob.data.materials.clear()
        ob.data.materials.append(mat)
    nt = mat.node_tree
    b = nt.nodes["Principled BSDF"]
    if clay:
        b.inputs["Base Color"].default_value = (0.35, 0.35, 0.36, 1)
        b.inputs["Roughness"].default_value = 0.35
    else:
        tb, tm, tg = (nt.nodes.new("ShaderNodeTexImage") for _ in range(3))
        tb.image = bpy.data.images.load(str(OUT / "T_ObsV8_Base.png"))
        tm.image = bpy.data.images.load(str(OUT / "T_ObsV8_MRC.png"))
        tm.image.colorspace_settings.name = "Non-Color"
        tg.image = bpy.data.images.load(str(OUT / "T_ObsV8_Glow.png"))
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(tb.outputs["Color"], b.inputs["Base Color"])
        nt.links.new(sep.outputs["Red"], b.inputs["Metallic"])
        nt.links.new(sep.outputs["Green"], b.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], b.inputs["Coat Weight"])
        b.inputs["Coat Roughness"].default_value = COAT_ROUGHNESS
        nt.links.new(tg.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 6.0
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    bpy.context.active_object.data.materials.append(bpy.data.materials.new("Floor"))
    bu.look(dict(PREVIEW_LOOKS, Floor=dict(color=(0.02, 0.02, 0.02), rough=0.32)))
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode = "PNG", "RGB"
    sc.view_settings.view_transform = "AgX"
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.004, 0.004, 0.005, 1)
    # a showroom rig: one long soft box overhead, strip lights down both sides, warm kickers low at the ends
    top = bu.light("AREA", "top", (0, 0, 3.6), 520, size=7.0, color=(1.0, 0.97, 0.92))
    top.data.shape, top.data.size_y = "RECTANGLE", 1.4
    for i, (yy, rot, col) in enumerate(((4.2, -78, (1.0, 0.86, 0.66)), (-4.2, 78, (0.80, 0.90, 1.0)))):
        li = bu.light("AREA", f"strip{i}", (0, yy, 1.5), 300, size=7.0, rot=(math.radians(rot), 0, 0), color=col)
        li.data.shape, li.data.size_y = "RECTANGLE", 0.6
    bu.light("AREA", "kick_f", (6.0, 0.0, 0.9), 90, size=3.0, rot=(0, math.radians(84), 0), color=(1.0, 0.8, 0.55))
    bu.light("AREA", "kick_r", (-6.0, 0.0, 0.9), 90, size=3.0, rot=(0, math.radians(-84), 0), color=(1.0, 0.8, 0.55))
    done = []
    for name in shots:
        eye, tgt, lens = SHOTS[name]
        sc.camera = bu.camera(f"c_{name}", eye, tgt, lens)
        sc.render.filepath = str(path).replace(".png", f"_{name}.png")
        bpy.ops.render.render(write_still=True)
        done.append(sc.render.filepath)
    say("PREVIEW " + " ".join(done))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="", help="the capture; not needed once --work holds its pieces")
    ap.add_argument("--work", default="/tmp/obsidian_capture")
    ap.add_argument("--tris", type=int, default=300000)
    ap.add_argument("--only", default=",".join(STAGES), help="stages to run: " + ", ".join(STAGES) + ", preview")
    ap.add_argument("--preview", default="", help="with --only preview: where to write the renders")
    ap.add_argument("--shots", default="front34,rear34,side")
    ap.add_argument("--samples", type=int, default=64)
    ap.add_argument("--clay", action="store_true", help="preview the shape alone, in plain grey")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    only = a.only.split(",")
    if "body" in only or "low" in only:
        pieces, kx = load_capture(a.glb, work)
    if "body" in only:
        stage_body(pieces, kx, work)
    if "low" in only:
        stage_low(pieces, work, a.tris)
    if "finish" in only:
        stage_finish(work)
    if "export" in only:
        stage_export(work)
    if "preview" in only:
        preview(a.preview or str(work / "preview.png"), a.shots.split(","), a.samples, a.clay)


if __name__ == "__main__":
    main()
