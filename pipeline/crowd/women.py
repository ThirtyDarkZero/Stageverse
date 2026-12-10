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
    reskin(arm, body)
    return arm, body


CORE = ("root", "ik_", "pelvis", "spine_", "thigh_", "calf_", "foot_", "ball_")


def _step(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def reskin(arm, body):
    """Give the hips, legs and trunk their own skin weights.

    The dancers' models come auto-rigged, and that rig hangs a fifth of the body (crotch, hips, the inside of the
    thighs, knees, waist, part of the bust) on its root and IK helper bones. Nothing moves those, so that skin stays
    where it stood while the dancer moves: hips drag, thighs smear, and in a big move the trunk tears. Here every
    vertex keeps what it has on the arms, shoulders, neck and head, and its share of everything else is dealt out
    again from where it sits: up the spine by height, to a thigh below the crease of the hip, past the knee to the
    calf, past the ankle to the foot."""
    me = body.data
    names = [g.name for g in body.vertex_groups]
    n = len(me.vertices)
    co = np.empty(n * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    nz = np.empty(n * 3)
    me.vertex_normals.foreach_get("vector", nz)
    nz = nz.reshape(-1, 3)[:, 2]
    core = [i for i, g in enumerate(names) if g.startswith(CORE)]
    share = np.zeros(n)
    for v in me.vertices:
        for g in v.groups:
            if g.group in core:
                share[v.index] += g.weight
    b = lambda name: np.array(_bone(arm, name)[:])   # noqa: E731
    P, S1, S2, S3 = b("pelvis"), b("spine_01"), b("spine_02"), b("spine_03")
    H = {s: b(f"thigh_{s}") for s in "lr"}
    K = {s: b(f"calf_{s}") for s in "lr"}
    A = {s: b(f"foot_{s}") for s in "lr"}
    B = {s: b(f"ball_{s}") for s in "lr"}
    cx, hz = (H["l"][0] + H["r"][0]) / 2, (H["l"][2] + H["r"][2]) / 2
    x, y, z = co[:, 0] - cx, co[:, 1], co[:, 2]
    ax = np.abs(x)
    trunk = share > 0.5
    # the crotch: the highest downward-facing skin on the centre line
    strip = trunk & (ax < 0.025) & (z > hz - 0.16) & (z < hz - 0.02) & (nz < -0.6)
    zc = float(z[strip].max()) if strip.any() else hz - 0.085
    band = trunk & (np.abs(z - hz) < 0.05)
    hw = float(ax[band].max()) if band.any() else 0.19
    # the crease of the hip: from the crotch up and out to the hip bone in front, nearly level under the seat behind
    back = _step((y - (P[1] - 0.03)) / 0.06)
    rise = (hz + 0.07 - zc) * (1.0 - back) + 0.05 * back
    line = zc + np.clip(ax / hw, 0.0, 1.0) * rise
    leg = _step((line + 0.04 - z) / 0.10)
    out = {}
    for s, sign in (("l", 1.0), ("r", -1.0)):
        mine = leg * ((x * sign * (1.0 if H["l"][0] > H["r"][0] else -1.0)) >= 0)
        d1, d2 = K[s] - H[s], A[s] - K[s]
        d1, d2 = d1 / np.linalg.norm(d1), d2 / np.linalg.norm(d2)
        kn = d1 + d2
        kn /= np.linalg.norm(kn)
        knee = _step(((co - K[s]) @ kn + 0.05) / 0.10)
        ankle = _step(((co - A[s]) @ d2 + 0.03) / 0.06)
        fw = B[s] - A[s]
        fw[2] = 0.0
        fw /= max(np.linalg.norm(fw), 1e-6)
        toe = _step(((co - B[s]) @ fw + 0.02) / 0.04)
        out[f"thigh_{s}"] = mine * (1 - knee)
        out[f"calf_{s}"] = mine * knee * (1 - ankle)
        out[f"foot_{s}"] = mine * knee * ankle * (1 - toe)
        out[f"ball_{s}"] = mine * knee * ankle * toe
    c1 = _step((z - (S1[2] - 0.04)) / 0.08)
    c2 = _step((z - (S2[2] - 0.04)) / 0.08)
    c3 = _step((z - (S3[2] - 0.04)) / 0.08)
    up = 1.0 - leg
    out["pelvis"] = up * (1 - c1)
    out["spine_01"] = up * c1 * (1 - c2)
    out["spine_02"] = up * c2 * (1 - c3)
    out["spine_03"] = up * c3
    every = list(range(n))
    for i in core:
        body.vertex_groups[i].remove(every)
    for name, w in out.items():
        w = w * share
        vg = body.vertex_groups.get(name) or body.vertex_groups.new(name=name)
        for i in np.nonzero(w > 1e-4)[0]:
            vg.add([int(i)], float(w[i]), "REPLACE")
    moved = _elbows(arm, body, co)
    print(f"  reskin: {int((share > 0.01).sum())} of {n} vertices re-weighted (crotch {zc:.2f}, hips {hw * 200:.0f} cm wide), "
          f"{moved} round the elbows")


def _elbows(arm, body, co):
    """The auto-rig hands the upper arm over to the forearm a hand's width above the elbow, so a bent arm folds
    there and pinches shut. Put the hand-over on the joint. Returns how many vertices changed."""
    me = body.data
    n = len(me.vertices)
    moved = 0
    for s in "lr":
        ups = [g for g in (f"upperarm_{s}", f"upperarm_twist_01_{s}") if body.vertex_groups.get(g)]
        los = [g for g in (f"lowerarm_{s}", f"lowerarm_twist_01_{s}") if body.vertex_groups.get(g)]
        if not ups or not los:
            continue
        at = {body.vertex_groups[g].index: k for k, g in enumerate(ups + los)}
        w = np.zeros((n, len(at)))
        for v in me.vertices:
            for g in v.groups:
                k = at.get(g.group)
                if k is not None:
                    w[v.index, k] = g.weight
        S, E, Wr = (np.array(_bone(arm, f"{b}_{s}")[:]) for b in ("upperarm", "lowerarm", "hand"))
        d1, d2 = E - S, Wr - E
        d1, d2 = d1 / np.linalg.norm(d1), d2 / np.linalg.norm(d2)
        mid = d1 + d2
        mid /= np.linalg.norm(mid)
        low = _step(((co - E) @ mid + 0.035) / 0.07)          # 0 above the elbow, 1 below it
        wu, wl = w[:, :len(ups)], w[:, len(ups):]
        tu, tl = wu.sum(1), wl.sum(1)
        tot = tu + tl
        on = (tot > 0.01) & ((co - S) @ d1 > 0.08)             # the arm proper, clear of the shoulder
        new = np.zeros_like(w)
        first = np.zeros(len(ups)); first[0] = 1.0
        new[:, :len(ups)] = np.where(tu[:, None] > 1e-4, wu / np.maximum(tu, 1e-9)[:, None], first) * (tot * (1 - low))[:, None]
        first = np.zeros(len(los)); first[0] = 1.0
        new[:, len(ups):] = np.where(tl[:, None] > 1e-4, wl / np.maximum(tl, 1e-9)[:, None], first) * (tot * low)[:, None]
        change = on & (np.abs(new - w).max(1) > 0.01)
        for k, g in enumerate(ups + los):
            vg = body.vertex_groups[g]
            for i in np.nonzero(change)[0]:
                if new[i, k] > 1e-4:
                    vg.add([int(i)], float(new[i, k]), "REPLACE")
                elif w[i, k] > 0:
                    vg.remove([int(i)])
        moved += int(change.sum())
    return moved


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


def cut_hems(fig: Figure, bm, dl, jacket=None):
    """jacket: the hem key of the outfit's jacket, if it has one (its hem and front edges are cut in too)."""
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
    if jacket:   # its hem, and the two edges of its open front (straight up to the bust, then opening to the collar)
        lo = fig.z[jacket] - JACKET_DROP
        _cut(bm, (0, 0, lo), (0, 0, 1), body)
        chest = lambda f: body(f) and f.calc_center_median().y < fig.pelvis.y + 0.02   # noqa: E731
        _cut(bm, (0, 0, fig.zb), (0, 0, 1), lambda f: chest(f) and abs(f.calc_center_median().x - fig.cx) < 0.12)
        for sg in (-1, 1):
            edge = (fig.cx + sg * JACKET_GAP, 0, fig.zb)
            _cut(bm, edge, (1, 0, 0), lambda f: chest(f) and lo - 0.02 < f.calc_center_median().z < fig.zb)
            _cut(bm, edge, Vector((sg, 0, -JACKET_OPEN)).normalized(),
                 lambda f: chest(f) and f.calc_center_median().z > fig.zb)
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
        return body & (z < Z["waist"]) & (z > fig.z_leg(SHORTS_HEM))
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
    edge = []  # the lip's own copy of the hem ring: a crisp hem, not one shaded round like a bubble skirt
    for v in rings[-1]:
        w = bm.verts.new(v.co)
        for g, x in v[dl].items():
            w[dl][g] = x
        edge.append(w)
    made = []
    uvl = bm.loops.layers.uv.verify()     # a real UV map (round the skirt, down it): Unreal warns on faces without one
    rows = rings + [lip]
    for r, (a, b) in enumerate(zip(rows, rows[1:])):
        if b is lip:
            a = edge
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


def _turn_under(bm, dl, faces, slot, drop):
    """Close a cloth layer's open edges: a strip from each boundary edge of `faces` back toward the skin, to
    drop(vertex). Returns how many faces it made."""
    uvl = bm.loops.layers.uv.verify()
    lips, tops, made = {}, {}, 0

    def twin(v, p):
        w = bm.verts.new(p)
        for g, x in v[dl].items():
            w[dl][g] = x
        return w
    for f in faces:
        for lp in f.loops:
            if not lp.edge.is_boundary:
                continue
            a, b = lp.vert, lp.link_loop_next.vert
            for v in (a, b):
                if v not in lips:
                    lips[v] = twin(v, drop(v))
                    tops[v] = twin(v, v.co)   # its own vertices: the hem is a crisp edge, not shaded round
            nf = bm.faces.new((tops[b], tops[a], lips[a], lips[b]))
            nf.material_index = slot
            nf.smooth = True
            ua, ub = lp[uvl].uv.copy(), lp.link_loop_next[uvl].uv.copy()
            for l2, uv in zip(nf.loops, (ub, ua, ua + Vector((0.0, -0.004)), ub + Vector((0.0, -0.004)))):
                l2[uvl].uv = uv
            made += 1
    return made


def add_jacket(fig: Figure, bm, dl, slot_index, lo_key):
    """A short open jacket: the upper body and sleeves again, standing proud of the top, open down the front, its
    edges turned under. Returns the body faces it hides (all but a band inside its edges), for the caller to drop:
    thinned for the crowd, an arm inside a sleeve would poke through it."""
    c, ax, z = fig.c, fig.ax, fig.c[:, 2]
    body = ~fig.on_arm
    lo = fig.z[lo_key] - JACKET_DROP
    gap = JACKET_GAP + JACKET_OPEN * np.clip(z - fig.zb, 0, 1)
    m = (body & (z > lo) & (z < fig.z["collar"]) & ~(fig.front & (ax < gap))) | (fig.on_arm & (fig.ta < 1.9))
    faces = [f for f, k in zip(fig.face_list, m) if k and f.is_valid]
    inside = set(faces)
    bm.normal_update()
    rim = {v for f in faces for e in f.edges if e.is_boundary or any(o not in inside for o in e.link_faces)
           for v in e.verts}
    band = rim | {e.other_vert(v) for v in rim for e in v.link_edges}
    ret = bmesh.ops.duplicate(bm, geom=faces)
    nf = [ret["face_map"][f] for f in faces]
    off = {}
    for v in {v for f in nf for v in f.verts}:
        off[v] = v.normal.copy()
        v.co += v.normal * JACKET_OFF
    for f in nf:
        f.material_index = slot_index
    _turn_under(bm, dl, nf, slot_index, lambda v: v.co - off[v] * (JACKET_OFF - 0.003))
    for v in band - rim:              # what stays under the jacket's edges drops away from it
        if all(f in inside for f in v.link_faces):
            v.co -= v.normal * TUCK
    return [f for f in faces if not any(v in band for v in f.verts)]


# How each garment sits: cloth thickness off the skin (m), and whether the cloth spans the body's hollows (between
# the breasts, under the bust, the small of the back, the crotch and seat) the way stretched fabric does, instead of
# following them like paint.
CLOTH = {"tube": (0.004, True), "tank": (0.004, True), "crew": (0.004, True), "vneck": (0.004, True),
         "shorts": (0.006, True), "pants": (0.005, True), "skirt": (0.002, False), "boots": (0.006, False),
         "pumps": (0.003, False)}
SPAN = 0.03           # the deepest hollow cloth bridges
JACKET_OFF = 0.014    # a jacket's standoff: clear of the top under it
TUCK = 0.012          # how far the skin drops away just inside a hem
SHORTS_HEM = 0.34     # where a pair of shorts ends, as a share of the thigh: a short leg, clear of the crotch
JACKET_DROP = 0.03    # a jacket ends this far below its hem key
JACKET_GAP = 0.035    # half the width of its open front below the bust
JACKET_OPEN = 0.30    # how fast the front opens above the bust (m of half width per m of height)


def tailor(fig: Figure, bm, dl, outfit, garment, shell):
    """Turn the garments from regions of the body's own surface into cloth lying on it.

    garment: {face: index into outfit} for every face a garment covers; shell: faces of skirts and jackets (left
    alone). Each run of garment faces in one material becomes a layer of its own: lifted off the skin by the
    fabric's thickness, pulled taut across the hollows it covers, hanging free at a cropped hem, at the leg of a
    pair of shorts and down a straight jean leg, and turned under at every edge. The skin carries on a finger's
    width under each hem, so nothing shows through where a hem stands off."""
    has_jacket = any(g[0] == "jacket" for g in outfit)
    jacket_lo = next((fig.z[g[2]] - JACKET_DROP for g in outfit if g[0] == "jacket"), None)
    bm.normal_update()
    todo = {f for f in garment if f.is_valid and f not in shell}
    pieces = []
    while todo:                                   # runs of faces joined edge to edge in one material
        first = todo.pop()
        run, grow = [first], [first]
        while grow:
            f = grow.pop()
            for e in f.edges:
                for o in e.link_faces:
                    if o in todo and o.material_index == first.material_index:
                        todo.discard(o)
                        run.append(o)
                        grow.append(o)
        pieces.append(run)
    arm_w = lambda v: sum(w for g, w in v[dl].items() if g in fig.arm_g)   # noqa: E731
    K, A = fig.K, fig.A
    made = 0
    for run in pieces:
        inside = set(run)
        slot = run[0].material_index
        edge_v = {v for f in run for e in f.edges if any(o not in inside for o in e.link_faces) or e.is_boundary
                  for v in e.verts}
        under = [f for f in run if any(v in edge_v for v in f.verts)]      # stays, as skin under the hem
        ret = bmesh.ops.duplicate(bm, geom=run)
        fmap = ret["face_map"]
        sewn = [fmap[f] for f in run]              # the cloth copy (the map also lists the faces it was made from)
        kinds = {}                                 # cloth vertex -> the garments it belongs to
        for f in run:
            g = outfit[garment[f]]
            for v in fmap[f].verts:
                kinds.setdefault(v, []).append(g)
        for f in under:
            f.material_index = 0
        for v in {v for f in under for v in f.verts} - edge_v:   # the skin dives away under the cloth: thinned
            v.co -= v.normal * TUCK                               # for the crowd, it must not poke back through
        deep = [f for f in run if f not in set(under)]
        if deep:
            bmesh.ops.delete(bm, geom=deep, context="FACES")
        cloth = list(kinds)
        at = {v: i for i, v in enumerate(cloth)}
        P0 = np.array([v.co[:] for v in cloth])
        N = np.array([v.normal[:] for v in cloth])
        pairs = np.array([(at[e.verts[0]], at[e.verts[1]]) for e in {e for v in cloth for e in v.link_edges}
                          if e.verts[0] in at and e.verts[1] in at], int).reshape(-1, 2)
        deg = np.zeros(len(cloth))
        np.add.at(deg, pairs[:, 0], 1)
        np.add.at(deg, pairs[:, 1], 1)
        thick = np.array([max(CLOTH[g[0]][0] for g in kinds[v]) for v in cloth])
        taut = np.array([all(CLOTH[g[0]][1] for g in kinds[v]) and arm_w(v) < 0.2 for v in cloth], float)
        span = np.full(len(cloth), SPAN)
        for i, v in enumerate(cloth):
            for g in kinds[v]:
                if g[0] in ("shorts", "pants") and P0[i, 2] < fig.zc + 0.01:
                    taut[i] = 0.0                  # each leg is its own tube: nothing spans from thigh to thigh
                if jacket_lo is not None and P0[i, 2] > jacket_lo - 0.02:
                    span[i] = max(0.0, JACKET_OFF - CLOTH[g[0]][0] - 0.004)   # stays inside the jacket over it
        lift = np.zeros(len(cloth))
        for _ in range(18):                        # only ever outward: cloth spans a hollow, it never sinks into one
            P = P0 + N * lift[:, None]
            acc = np.zeros_like(P)
            np.add.at(acc, pairs[:, 0], P[pairs[:, 1]])
            np.add.at(acc, pairs[:, 1], P[pairs[:, 0]])
            d = ((acc / np.maximum(deg, 1)[:, None] - P) * N).sum(1)
            lift = np.clip(lift + 0.6 * np.maximum(d, 0.0) * taut, 0.0, span)
        hang = np.zeros(len(cloth))
        for i, v in enumerate(cloth):
            z = P0[i, 2]
            for g in kinds[v]:
                if g[0] in ("tube", "tank", "crew", "vneck") and g[2] == "crop" and not has_jacket and taut[i]:
                    lo = fig.z["crop"]             # a cropped top hangs off the bust, clear of the ribs
                    hang[i] = max(hang[i], 0.010 * float(_step((fig.zb - 0.02 - z) / max(fig.zb - 0.02 - lo, 0.03))))
                elif g[0] == "shorts":             # the leg of a pair of shorts stands off the thigh
                    hang[i] = max(hang[i], 0.007 * float(_step((fig.z_leg(SHORTS_HEM) + 0.06 - z) / 0.06)))
                elif g[0] == "pants" and g[1] == "W_denim" and z < K.z:    # jeans fall straight from the knee
                    hang[i] = max(hang[i], 0.026 * min(1.0, (K.z - z) / max(K.z - A.z, 1e-6) / 0.9))
        total = lift + thick + hang
        for i, v in enumerate(cloth):              # a leg's cloth stays on its own side of the body's middle
            if any(g[0] in ("shorts", "pants") for g in kinds[v]) and P0[i, 2] < fig.zc + 0.02:
                sx = 1.0 if P0[i, 0] >= fig.cx else -1.0
                inward = -N[i, 0] * sx
                if inward > 0.05:
                    total[i] = min(total[i], max(0.0015, (abs(P0[i, 0] - fig.cx) - 0.003) / inward))
        for i, v in enumerate(cloth):
            v.co = Vector(P0[i] + N[i] * total[i])
        # every edge turned under, back to the skin
        made += _turn_under(bm, dl, sewn, slot, lambda v: Vector(P0[at[v]] - N[at[v]] * 0.0015))
    bm.normal_update()
    print(f"  tailored {len(pieces)} pieces of cloth, {made} hem faces turned under")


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
    cut_hems(fig, bm, dl, next((g[2] for g in outfit if g[0] == "jacket"), None))
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    fig.faces(bm, dl)
    slots = [SKIN]
    index = np.zeros(len(bm.faces), np.int32)
    which = np.full(len(bm.faces), -1, np.int32)
    for gi, g in enumerate(outfit):
        if g[1] not in slots:
            slots.append(g[1])
        m = garment_mask(fig, g)
        index[m] = slots.index(g[1])
        which[m] = gi
    garment = {}
    for f, k, gi in zip(bm.faces, index, which):
        f.material_index = int(k)
        f.smooth = True
        if gi >= 0:
            garment[f] = int(gi)
    before = set(bm.faces)
    hidden = []
    for g in outfit:   # shells, once the body under them is coloured
        if g[0] == "skirt":
            add_skirt(fig, bm, dl, slots.index(g[1]), g[2], g[3])
        elif g[0] == "jacket":
            hidden += add_jacket(fig, bm, dl, slots.index(g[1]), g[2])
    shell = set(bm.faces) - before
    if hidden:
        bmesh.ops.delete(bm, geom=hidden, context="FACES")
    tailor(fig, bm, dl, outfit, garment, shell)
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
