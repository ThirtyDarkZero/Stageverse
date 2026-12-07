"""Crowd women on the dancers' own figures, in concert outfits (for bake_crowd.py).

Rob, 2026-12-06: every woman in the house has the body of our dancers and Arizona, keeps her own head, and is
dressed for a concert (fitted crop tops, corsets, bodysuits, minis, shorts, leather trousers, boots). So a crowd
woman is built from a dancer's rigged model (the figure files stay out of the repo, like the Mixamo moves):
  - the dancer's body, scaled to a real height, her own head and hair cut away at the neck;
  - a scanned crowd head set on the neck (bake_crowd.scanned_head), skin matched to it;
  - the outfit: the dancers wear skin-tight catsuits, so their surface is the body. Garments are cut into that
    surface along clean hem lines (the mesh is split along each hem first) and given their own material slot;
    whatever is not a garment is bare skin. Skirts and jackets are real shells standing off the body.
The crowd material is flat colour per slot role (unreal/Scripts/sv_crowd.py), so a slot name is all a garment needs:
  Body (skin), W_top, W_bottom, W_denim, W_outer, W_shoes.
The outfits are our own designs in a concert-crowd style; no store's products, prints or logos.
"""
from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector, kdtree

HEAD_Z = 1.53          # height of the head joint (base of the skull) in heels, metres
PRE = 16000            # vertices the dancer's body is thinned to before the outfit is cut in
ARM = ("upperarm", "lowerarm", "hand", "index_", "middle_", "pinky_", "ring_", "thumb_")
FOOT = ("foot", "ball")
SKIN = "Body"

# dancer figure files (in --figures): the two with their hair up, so nothing but the head is cut away
FIGURES = {"d1": "d1_rig.fbx", "d2": "d2_rig.fbx"}

# id -> (figure, head joint height, outfit). An outfit is a list of garments, later ones lie over earlier ones.
LOOKS = {
    "F01": ("d1", 1.53, [("tank", "W_top", "crop"), ("shorts", "W_denim"), ("boots", "W_shoes", 1.5)]),
    "F02": ("d2", 1.55, [("tube", "W_top", "crop"), ("skirt", "W_top", 0.36, 0.0), ("boots", "W_shoes", 1.12)]),
    "F03": ("d1", 1.51, [("vneck", "W_top", "waist", 1.9), ("pants", "W_bottom"), ("boots", "W_shoes", 1.82)]),
    "F04": ("d2", 1.53, [("tube", "W_top", "waist"), ("pants", "W_denim"), ("pumps", "W_shoes")]),
    "F05": ("d1", 1.55, [("pants", "W_top"), ("vneck", "W_top", "waist", 1.9), ("pumps", "W_shoes")]),
    "F06": ("d2", 1.51, [("tank", "W_top", "crop"), ("skirt", "W_bottom", 0.34, 0.02), ("jacket", "W_denim", "crop"),
                         ("boots", "W_shoes", 1.82)]),
    "F07": ("d1", 1.53, [("tube", "W_top", "crop"), ("skirt", "W_bottom", 0.36, 0.01), ("boots", "W_shoes", 0.9)]),
    "F08": ("d2", 1.55, [("crew", "W_top", "crop", 1.9), ("shorts", "W_bottom"), ("boots", "W_shoes", 1.12)]),
    "F09": ("d1", 1.51, [("tank", "W_top", "waist"), ("skirt", "W_top", 0.40, 0.0), ("pumps", "W_shoes")]),
    "F10": ("d2", 1.53, [("tank", "W_top", "crop"), ("pants", "W_bottom"), ("jacket", "W_outer", "crop"),
                         ("pumps", "W_shoes")]),
    "F11": ("d1", 1.55, [("tube", "W_top", "waist"), ("shorts", "W_denim"), ("jacket", "W_outer", "waist"),
                         ("boots", "W_shoes", 1.5)]),
    "F12": ("d2", 1.51, [("pants", "W_top"), ("tank", "W_top", "waist"), ("pumps", "W_shoes")]),
}


def _bone(arm, name):
    return arm.matrix_world @ arm.data.bones[name].head_local


def _mid(arm, name):
    return (_bone(arm, name + "_l") + _bone(arm, name + "_r")) / 2


def load_figure(bc, path: Path, head_z: float):
    """The dancer's rig and body at real size, standing on z = 0, thinned to PRE vertices."""
    objs = bc.import_fbx(path)
    arm = bc.main_armature(objs)
    meshes = [o for o in objs if o.type == "MESH"]
    if arm is None or not meshes:
        raise RuntimeError(f"{path.name}: no rigged mesh")
    body = max(meshes, key=lambda o: len(o.data.vertices))
    bc.drop([o for o in objs if o is not arm and o is not body])
    bc.keep_world(arm, None)
    bc.keep_world(body, None)
    zmin = min((body.matrix_world @ v.co).z for v in body.data.vertices)
    s = head_z / (_bone(arm, "head").z - zmin)
    for o in (arm, body):
        o.matrix_world = (bpy_scale(s) @ bpy_shift(-zmin)) @ o.matrix_world
    bpy.context.view_layer.update()
    body.data.transform(body.matrix_world)
    body.matrix_world.identity()
    bc.bind(body, arm)
    body.data.materials.clear()
    bc.decimate(body, PRE)
    return arm, body


def bpy_scale(s):
    from mathutils import Matrix
    return Matrix.Scale(s, 4)


def bpy_shift(dz):
    from mathutils import Matrix
    return Matrix.Translation((0.0, 0.0, dz))


class Figure:
    """Landmarks of a dancer's body (world metres; front is -Y) and what each face of it is."""

    def __init__(self, arm, body):
        self.arm, self.body = arm, body
        b = lambda n: _bone(arm, n)   # noqa: E731
        self.neck, self.head = b("neck_01"), b("head")
        self.S = {s: b(f"upperarm_{s}") for s in "lr"}
        self.E = {s: b(f"lowerarm_{s}") for s in "lr"}
        self.Wr = {s: b(f"hand_{s}") for s in "lr"}
        self.H, self.K, self.A = _mid(arm, "thigh"), _mid(arm, "calf"), _mid(arm, "foot")
        self.cx = self.H.x
        self.pelvis = b("pelvis")
        self.names = [g.name for g in body.vertex_groups]
        self.arm_g = {i: n[-1] for i, n in enumerate(self.names) if n.startswith(ARM) and n[-2:] in ("_l", "_r")}

    # -- measured once, on the thinned body --
    def measure(self, bm, dl):
        co = np.array([v.co[:] for v in bm.verts])
        wa = np.array([sum(w for g, w in v[dl].items() if g in self.arm_g) for v in bm.verts])
        body = wa < 0.3
        H, K = self.H, self.K
        # the crotch: the highest downward-facing skin on the centre line (thighs that touch hide it: then a
        # usual 8.5 cm under the hip joints)
        nz = np.array([v.normal.z for v in bm.verts])
        strip = (body & (np.abs(co[:, 0] - self.cx) < 0.025) & (co[:, 2] > H.z - 0.16) & (co[:, 2] < H.z - 0.02)
                 & (nz < -0.6))
        self.zc = float(co[strip, 2].max()) if strip.any() else H.z - 0.085

        def rows(z0, z1):
            out = []
            for z in np.arange(z0, z1, 0.01):
                m = body & (np.abs(co[:, 2] - z) < 0.01)
                if m.sum() >= 6:
                    out.append((z, co[m, 0].max() - co[m, 0].min(), co[m, 1].min(), co[m, 1].max()))
            return np.array(out)
        r = rows(H.z + 0.08, H.z + 0.25)
        self.zw = float(r[np.argmin(r[:, 1]), 0])
        top = min(self.S["l"].z, self.S["r"].z)
        r = rows(self.zw + 0.10, top - 0.03)
        self.zb = float(r[np.argmin(r[:, 2]), 0])
        self.zu = self.zb - 0.07
        r = rows(H.z - 0.06, self.zw - 0.05)
        self.zhip = float(r[np.argmax(r[:, 1]), 0])
        self.widths = {"waist": float(rows(self.zw - 0.005, self.zw + 0.006)[0, 1]), "hips": float(r[:, 1].max())}
        # hems
        self.z = {"tube": self.zb + 0.065, "crop": self.zu - 0.025, "waist": self.zw + 0.01, "low": self.zw - 0.09,
                  "collar": self.neck.z + 0.012, "shoe": self.A.z - 0.02}

    def z_leg(self, t):
        """Height of a point t of the way down the leg: 0 hip joint, 1 knee, 2 ankle."""
        H, K, A = self.H, self.K, self.A
        return H.z - t * (H.z - K.z) if t <= 1 else K.z - (t - 1) * (K.z - A.z)

    def arm_t(self, p, side):
        """How far along the arm a point is: 0 shoulder joint, 1 elbow, 2 wrist."""
        S, E, Wr = self.S[side], self.E[side], self.Wr[side]
        d1, d2 = E - S, Wr - E
        t1 = (p - S).dot(d1) / d1.length_squared
        if t1 < 1.0:
            return t1
        return 1.0 + max(0.0, (p - E).dot(d2) / d2.length_squared)

    def armpit(self, side):
        """The plane that parts arm from chest: hinged at the armpit, halfway between the arm and the side of the
        body. Returns (point, normal towards the arm)."""
        S, E = self.S[side], self.E[side]
        d = Vector((E.x - S.x, 0.0, E.z - S.z)).normalized()
        sx = 1.0 if d.x >= 0 else -1.0
        perp = Vector((-sx * abs(d.z), 0.0, -abs(d.x)))          # across the arm, down and in
        b = (d + Vector((0.0, 0.0, -1.0))).normalized()
        return S + perp * 0.05, Vector((sx * -b.z, 0.0, abs(b.x)))

    def arm_dist(self, p):
        """Distance from the nearer upper arm's axis."""
        best = 1e9
        for side in "lr":
            S, E = self.S[side], self.E[side]
            d = E - S
            t = max(0.0, min(1.0, (p - S).dot(d) / d.length_squared))
            best = min(best, (p - (S + d * t)).length)
        return best

    def faces(self, bm, dl):
        """Per face: centre, arm weight, arm parameter, front or back."""
        n = len(bm.faces)
        c = np.zeros((n, 3))
        wa = np.zeros(n)
        ta = np.zeros(n)
        for i, f in enumerate(bm.faces):
            p = f.calc_center_median()
            c[i] = p[:]
            w = {"l": 0.0, "r": 0.0}
            for v in f.verts:
                for g, x in v[dl].items():
                    s = self.arm_g.get(g)
                    if s:
                        w[s] += x
            side = "l" if w["l"] >= w["r"] else "r"
            wa[i] = w[side] / len(f.verts)
            ta[i] = self.arm_t(p, side)
        self.c, self.wa, self.ta = c, wa, ta
        self.face_list = list(bm.faces)
        # the arm proper: past the shoulder joint and outside the armpit plane (the side of the chest carries arm
        # weight too)
        nrm = np.array([f.normal[:] for f in bm.faces])
        out = np.zeros(n, bool)
        for side in "lr":
            ap, no = self.armpit(side)
            d = (c - np.array(ap[:])) @ np.array(no[:])
            # well outside the plane, or just outside it and facing back at the body (the inside of the arm; the
            # side of the bust also bulges past the plane, but faces out)
            out |= ((d > 0.035) | ((d > -0.01) & (nrm @ np.array(no[:]) < -0.2))) & ((c[:, 0] > self.cx) == (side == "l"))
        self.on_arm = (wa > 0.3) & (ta > 0.05) & (out | (ta > 1.0))
        self.ax = np.abs(c[:, 0] - self.cx)
        t = np.clip((c[:, 2] - self.pelvis.z) / max(self.neck.z - self.pelvis.z, 1e-6), 0, 1)
        self.front = c[:, 1] < self.pelvis.y + (self.neck.y - self.pelvis.y) * t
        return n


# ---------------- cutting hems into the body ----------------
def _cut(bm, co, no, pick):
    """Split the faces pick(face) is true for along a plane, so a hem is a clean line."""
    faces = [f for f in bm.faces if pick(f)]
    geom = set(faces)
    for f in faces:
        geom.update(f.edges)
        geom.update(f.verts)
    if geom:
        bmesh.ops.bisect_plane(bm, geom=list(geom), dist=1e-5, plane_co=co, plane_no=no, clear_inner=False, clear_outer=False)


def cut_hems(fig: Figure, bm, dl):
    def arm_w(f, side=None):
        w = 0.0
        for v in f.verts:
            for g, x in v[dl].items():
                s = fig.arm_g.get(g)
                if s and (side is None or s == side):
                    w += x
        return w / len(f.verts)
    body = lambda f: arm_w(f) < 0.6   # noqa: E731
    zs = [fig.z[k] for k in ("tube", "crop", "waist", "low", "collar", "shoe")]
    zs += [fig.z_leg(t) for t in (0.16, 0.34, 0.36, 0.40, 0.9, 1.12, 1.5, 1.82, 1.9)]
    for z in zs:
        _cut(bm, (0, 0, z), (0, 0, 1), body)
    # straps and necklines: only above the underbust
    upper = lambda f: body(f) and f.calc_center_median().z > fig.zu   # noqa: E731
    for dx in (0.07, 0.125):
        for sg in (-1, 1):
            _cut(bm, (fig.cx + sg * dx, 0, 0), (1, 0, 0), upper)
    for sg in (-1, 1):   # the V of a V neck: z = zv + m * |x|
        _cut(bm, (fig.cx, 0, fig.zb - 0.02), Vector((-sg * V_SLOPE, 0, 1)).normalized(),
             lambda f: upper(f) and f.calc_center_median().y < fig.pelvis.y)
    for side in "lr":
        S, E, Wr = fig.S[side], fig.E[side], fig.Wr[side]
        ap, no = fig.armpit(side)
        _cut(bm, ap, no, lambda f: 0.1 < arm_w(f, side) < 0.9 and f.calc_center_median().z < S.z)
        for t in (0.05, 1.0, 1.9):
            p = S + (E - S) * t if t <= 1 else E + (Wr - E) * (t - 1)
            _cut(bm, p, ((E - S) if t <= 1 else (Wr - E)).normalized(), lambda f: arm_w(f, side) > 0.15)


V_SLOPE = 2.4


# ---------------- garments ----------------
def garment_mask(fig: Figure, g):
    """Faces of the body one garment covers."""
    kind = g[0]
    c, ax, z = fig.c, fig.ax, fig.c[:, 2]
    body = ~fig.on_arm
    Z = fig.z
    if kind in ("tube", "tank", "crew", "vneck"):
        lo = Z[g[2]]
        m = body & (z > lo) & (z < Z["tube"])
        if kind == "tank":      # square neck, straps over the shoulders
            m |= body & (z >= Z["tube"]) & (ax > 0.07) & (ax < 0.125) & (z < Z["collar"] + 0.05)
        if kind in ("crew", "vneck"):
            m = body & (z > lo) & (z < Z["collar"])
            m |= fig.on_arm & (fig.ta < g[3])
        if kind == "vneck":
            m &= ~(fig.front & (z > fig.zb - 0.02 + V_SLOPE * ax))
        return m
    if kind == "shorts":
        return body & (z < Z["waist"]) & (z > fig.z_leg(0.16))
    if kind == "pants":
        return body & (z < Z["waist"]) & (z > fig.z_leg(1.9))
    if kind == "skirt":      # the body under the skirt (the shell is added after)
        return body & (z < Z["waist"]) & (z > fig.z_leg(g[2]) + 0.02)
    if kind == "boots":
        return body & (z < fig.z_leg(g[2]))
    if kind == "pumps":
        return body & (z < Z["shoe"])
    if kind == "jacket":
        return np.zeros(len(z), bool)
    raise ValueError(kind)


def _hull(pts):
    """Convex hull of 2D points (monotone chain), counter-clockwise."""
    pts = sorted(set(map(tuple, np.round(pts, 5))))
    if len(pts) < 3:
        return pts

    def half(seq):
        h = []
        for p in seq:
            while len(h) >= 2 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0:
                h.pop()
            h.append(p)
        return h[:-1]
    return half(pts) + half(pts[::-1])


def _radius(hull, cen, ang):
    """Distance from cen to the hull's edge in direction ang."""
    d = (math.cos(ang), math.sin(ang))
    best = 0.0
    for a, b in zip(hull, hull[1:] + hull[:1]):
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = d[0] * ey - d[1] * ex
        if abs(den) < 1e-12:
            continue
        t = ((a[0] - cen[0]) * ey - (a[1] - cen[1]) * ex) / den
        u = ((a[0] - cen[0]) * d[1] - (a[1] - cen[1]) * d[0]) / den
        if t > 0 and -1e-6 <= u <= 1 + 1e-6:
            best = max(best, t)
    return best


def add_skirt(fig: Figure, bm, dl, slot_index, hem_t, flare, seg=28):
    """A skirt hanging from the waist to hem_t down the thigh: rings around both legs, standing 8 mm off the body."""
    co = np.array([v.co[:] for v in bm.verts])
    wa = np.array([sum(w for g, w in v[dl].items() if g in fig.arm_g) for v in bm.verts])
    idx = np.nonzero(wa < 0.3)[0]
    kd = kdtree.KDTree(len(idx))
    for k, i in enumerate(idx):
        kd.insert(Vector(co[i]), k)
    kd.balance()
    verts = list(bm.verts)
    top, hem = fig.z["waist"], fig.z_leg(hem_t)
    n = max(3, int(round((top - hem) / 0.03)))
    rings = []
    for k in range(n + 1):
        z = top + (hem - top) * k / n
        m = (wa < 0.3) & (np.abs(co[:, 2] - z) < 0.02)
        hull = _hull(co[m][:, :2])
        cen = np.mean(np.array(hull), 0)
        t = k / n
        off = 0.003 + 0.007 * min(1.0, t * 3) + flare * t
        ring = []
        for j in range(seg):
            a = 2 * math.pi * j / seg
            r = _radius(hull, cen, a) + off
            p = Vector((cen[0] + r * math.cos(a), cen[1] + r * math.sin(a), z))
            v = bm.verts.new(p)
            src = verts[idx[kd.find(p)[1]]]
            for g, w in src[dl].items():
                v[dl][g] = w
            ring.append(v)
        rings.append(ring)
    lip = []   # the hem turned under, so the far side of the skirt is not seen through from in front
    for v in rings[-1]:
        c = Vector((fig.cx, fig.pelvis.y, v.co.z))
        p = v.co + (c - v.co).normalized() * 0.012 + Vector((0, 0, 0.05))
        w = bm.verts.new(p)
        for g, x in v[dl].items():
            w[dl][g] = x
        lip.append(w)
    made = []
    uvl = bm.loops.layers.uv.verify()     # a real UV map (round the skirt, down it): Unreal warns on faces without one
    rows = rings + [lip]
    for r, (a, b) in enumerate(zip(rows, rows[1:])):
        for j in range(seg):
            f = bm.faces.new((a[j], a[(j + 1) % seg], b[(j + 1) % seg], b[j]))
            f.material_index = slot_index
            f.smooth = True
            for lp, (u, w) in zip(f.loops, ((j, r), (j + 1, r), (j + 1, r + 1), (j, r + 1))):
                lp[uvl].uv = (u / seg, 1.0 - w / len(rows))
            made.append(f)
    bm.normal_update()
    # outward: the first quad's normal must point away from the body's axis
    p = made[0].calc_center_median()
    if made[0].normal.dot(p - Vector((fig.cx, fig.pelvis.y, p.z))) < 0:
        bmesh.ops.reverse_faces(bm, faces=made)


def add_jacket(fig: Figure, bm, dl, slot_index, lo_key):
    """A short open jacket: the upper body and sleeves again, 11 mm proud, open down the front."""
    c, ax, z = fig.c, fig.ax, fig.c[:, 2]
    body = ~fig.on_arm
    lo = fig.z[lo_key] - 0.03
    gap = 0.035 + 0.30 * np.clip(z - fig.zb, 0, 1)
    m = (body & (z > lo) & (z < fig.z["collar"]) & ~(fig.front & (ax < gap))) | (fig.on_arm & (fig.ta < 1.9))
    faces = [f for f, k in zip(fig.face_list, m) if k and f.is_valid]
    bm.normal_update()
    geom = bmesh.ops.duplicate(bm, geom=faces)["geom"]
    nv = [e for e in geom if isinstance(e, bmesh.types.BMVert)]
    nf = [e for e in geom if isinstance(e, bmesh.types.BMFace)]
    for v in nv:
        v.co += v.normal * 0.011
    for f in nf:
        f.material_index = slot_index


def dress(bc, fig: Figure, body, outfit):
    """Cut the outfit into the body. Returns the slot names in use."""
    bm = bmesh.new()
    bm.from_mesh(body.data)
    dl = bm.verts.layers.deform.verify()
    # her own head and hair come off under the jaw (the crowd head is cut along the same plane, 1.2 cm lower), and
    # so does everything round the neck from just under the chin up: her chin, jaw and hair
    pts = [v.co for v in bm.verts]
    fig.chin = bc.chin_tip(pts, fig.cx, fig.neck)
    co, no = bc.jaw_plane(fig.chin)
    wide = []
    for z in np.arange(fig.neck.z, fig.neck.z + 0.06, 0.006):
        xs = [p.x for p in pts if abs(p.z - z) < 0.005 and abs(p.x - fig.cx) < 0.15]
        if len(xs) > 8:
            wide.append(max(xs) - min(xs))
    rad = min(wide) / 2 + 0.008
    cen = fig.neck.xy
    bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces), dist=1e-5,
                           plane_co=co + Vector((0, 0, 0.012)), plane_no=no, clear_inner=False, clear_outer=True)
    # (the shoulders rise behind the neck to chin height: those stay, and the plane takes the back of her head)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z > fig.chin.z - 0.017 and (v.co.xy - cen).length > rad
                               and v.co.y < cen.y + 0.02], context="VERTS")
    print(f"  chin {fig.chin.z:.2f} (neck base {fig.neck.z:.2f}, head joint {fig.head.z:.2f}), neck radius {rad * 100:.1f} cm")
    # the dancers' catsuits leave seams, zips and necklines in the surface: smooth them out of the skin
    soft = [v for v in bm.verts if v.co.z > fig.A.z + 0.03 and sum(w for g, w in v[dl].items() if fig.names[g].startswith(
        ("hand", "index_", "middle_", "pinky_", "ring_", "thumb_"))) < 0.3]
    for _ in range(5):
        bmesh.ops.smooth_vert(bm, verts=soft, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    fig.measure(bm, dl)
    cut_hems(fig, bm, dl)
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    fig.faces(bm, dl)
    slots = [SKIN]
    index = np.zeros(len(bm.faces), np.int32)
    for g in outfit:
        if g[1] not in slots:
            slots.append(g[1])
        index[garment_mask(fig, g)] = slots.index(g[1])
    for f, k in zip(bm.faces, index):
        f.material_index = int(k)
        f.smooth = True
    for g in outfit:   # shells, once the body under them is coloured
        if g[0] == "skirt":
            add_skirt(fig, bm, dl, slots.index(g[1]), g[2], g[3])
        elif g[0] == "jacket":
            add_jacket(fig, bm, dl, slots.index(g[1]), g[2])
    # part the garments from the skin along their hems: thinning the mesh for the crowd keeps open edges where
    # they are, so the hems stay clean lines instead of fraying into the skin
    bmesh.ops.split_edges(bm, edges=[e for e in bm.edges if len({f.material_index for f in e.link_faces}) > 1])
    bm.normal_update()
    body.data.materials.clear()      # before the faces are written: clearing resets every face to slot 0
    for s in slots:
        body.data.materials.append(bpy.data.materials.get(s) or bpy.data.materials.new(s))
    bm.to_mesh(body.data)
    bm.free()
    for p in body.data.polygons:
        p.use_smooth = True
    return slots


def build(bc, vid, figures: Path, head: Path | None):
    """One crowd woman: (armature, mesh), ready for bake_crowd.bake."""
    name, head_z, outfit = LOOKS[vid]
    bc.reset()
    arm, body = load_figure(bc, figures / FIGURES[name], head_z)
    fig = Figure(arm, body)
    slots = dress(bc, fig, body, outfit)
    print(f"  {vid} on {name}: bust line {fig.zb:.2f}, waist {fig.zw:.2f} ({fig.widths['waist'] * 100:.0f} cm wide), "
          f"hips {fig.zhip:.2f} ({fig.widths['hips'] * 100:.0f} cm wide), crotch {fig.zc:.2f}, slots {slots}")
    meshes = [body]
    skin = None
    if head:
        hm = bc.scanned_head(head, arm, chin=fig.chin)
        skin = list(hm["skin_rgb"])
        meshes.append(hm)
    ob = bc.join(meshes, arm)
    ob.name = f"SM_Crowd_{vid}"
    if skin:
        ob["skin_rgb"] = skin
        ob["skin_exact"] = True     # read off the face in the light, not off a shadowed neck: used as it is
    return arm, ob
