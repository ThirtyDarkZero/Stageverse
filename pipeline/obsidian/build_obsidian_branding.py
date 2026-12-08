"""Obsidian naming-sponsor branding for the whole stadium (Blender, bpy): the way a real naming-rights sponsor shows.

  - Ribbon boards: a 0.9 m LED band on the fascia under the front row of every upper tier (200, 300, 400, upper,
    wherever the front row looks over a drop), all the way round; the content scrolls (Unreal panner).
  - The centre board: an LED ring hung under the big oval board, both faces lit.
  - The roof: OBSIDIAN STADIUM across the glass roof, lit, readable from the sky and glowing from below.
  - The plaza: OBSIDIAN STADIUM monuments (black stone, gold crest, lit lettering) at the entrances.
  - The Level 6 concourse: double-sided hanging banners down the concourse (crest, the car, Founder Edition,
    Home of the Show).
Everything is placed by testing the venue model's own triangles (floors below, ceilings above, nothing in the way).

Writes unreal/SourceArt/Obsidian/: SM_Obsidian_Ribbons, SM_Obsidian_CentreRing, SM_Obsidian_Roof,
SM_Obsidian_Monuments, SM_Obsidian_Banners (venue frame), T_Obsidian_Ribbon.png; adds "branding" to
content/sponsor/obsidian.json.

    python pipeline/obsidian/build_obsidian_branding.py [--preview out.png]
"""
import argparse
import collections
import glob
import json
import math
import os
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import blender_util as bu  # noqa: E402
import obsidian_art as art  # noqa: E402
from build_obsidian_assets import USoup, OUT, DATA, SITES  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[2]
VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
SEATS = VENUE / "seats.json"
FLOOR6 = 33.08
RIBBON_H = 0.9
RIBBON_TILE = RIBBON_H * 16          # metres of ribbon per texture repeat (4096 x 256 art)
AVOID = [(90.0, 8.0), (270.0, 8.0)] + [(s["theta"], 8.0) for s in SITES]   # merch stores and showrooms (deg)


# ---------------- the venue, for placement tests ----------------
def venue_triangles():
    import bpy  # type: ignore
    T, names = [], []
    files = [f for f in sorted(glob.glob(str(VENUE / "SM_Stadium_Main_*.fbx")))
             if os.path.basename(f)[16:-4] not in ("Seats", "Bowl", "Landscape", "LandscapeFeatures")]
    files.append(str(VENUE / "Suites/SM_Stadium_Main_Bowl_Suites.fbx"))
    for f in files:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=f)
        for o in bpy.data.objects:
            if o.type != "MESH":
                continue
            me = o.data
            me.calc_loop_triangles()
            mw = np.array(o.matrix_world)
            nv = len(me.vertices)
            v = np.empty(nv * 3)
            me.vertices.foreach_get("co", v)
            v = (np.c_[v.reshape(-1, 3), np.ones(nv)] @ mw.T)[:, :3]
            t = np.empty(len(me.loop_triangles) * 3, np.int64)
            me.loop_triangles.foreach_get("vertices", t)
            T.append(v[t.reshape(-1, 3)])
            names += [os.path.basename(f)[16:-4]] * len(me.loop_triangles)
    return np.concatenate(T), np.array(names)


class Space:
    """The venue's surfaces on a 1 m grid (up faces, down faces, everything, by height) for 'what is here', plus
    the few huge triangles (the plaza ground) tested exactly."""

    BIG = 60.0

    def __init__(self, T, cell=1.0):
        self.cell = cell
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        nz = n[:, 2] / (np.linalg.norm(n, axis=1) + 1e-12)
        L = np.max(np.linalg.norm(T[:, [1, 2, 0]] - T, axis=2), axis=1)
        big = L > self.BIG
        self.big, self.big_nz = T[big], nz[big]
        self.blo, self.bhi = self.big.min(1), self.big.max(1)
        keys, zs, ks = [], [], []
        for k in (1, 2, 4, 8, 16, 32, 64, 128):
            m = ~big & (L <= 0.7 * k) & ((L > 0.35 * k) if k > 1 else True)
            if not m.any():
                continue
            pts = self._samples(T[m], k)
            kind = np.tile(nz[m], (k + 1) * (k + 2) // 2)
            ij = np.floor(pts[:, :2] / cell).astype(np.int64)
            keys.append((ij[:, 0] + 100000) * 200000 + (ij[:, 1] + 100000))
            zs.append(pts[:, 2].astype(np.float32))
            ks.append(np.where(kind > 0.9, 1, np.where(kind < -0.9, -1, 0)).astype(np.int8))
        keys, zs, ks = np.concatenate(keys), np.concatenate(zs), np.concatenate(ks)
        o = np.argsort(keys, kind="stable")
        self.keys, self.z, self.k = keys[o], zs[o], ks[o]

    @staticmethod
    def _samples(tri, k):
        out = []
        for i in range(k + 1):
            for j in range(k + 1 - i):
                a, b = i / k, j / k
                out.append(tri[:, 0] * a + tri[:, 1] * b + tri[:, 2] * (1 - a - b))
        return np.concatenate(out)

    def _cell(self, x, y):
        i, j = int(math.floor(x / self.cell)), int(math.floor(y / self.cell))
        key = (i + 100000) * 200000 + (j + 100000)
        a, b = np.searchsorted(self.keys, key), np.searchsorted(self.keys, key, side="right")
        z, k = self.z[a:b].astype(float), self.k[a:b]
        bz, bk = self._big(x, y)
        return np.r_[z, bz], np.r_[k, bk]

    def _big(self, x, y):
        m = (self.blo[:, 0] <= x) & (self.bhi[:, 0] >= x) & (self.blo[:, 1] <= y) & (self.bhi[:, 1] >= y)
        if not m.any():
            return np.zeros(0), np.zeros(0, np.int8)
        t = self.big[m]
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        v0, v1, v2 = c - a, b - a, np.array([x, y]) - a[:, :2]
        d00, d01, d11 = (v0[:, :2] ** 2).sum(1), (v0[:, :2] * v1[:, :2]).sum(1), (v1[:, :2] ** 2).sum(1)
        d20, d21 = (v2 * v0[:, :2]).sum(1), (v2 * v1[:, :2]).sum(1)
        den = d00 * d11 - d01 * d01 + 1e-18
        u, v = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
        ok = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        z = (a[:, 2] + u * v0[:, 2] + v * v1[:, 2])[ok]
        nz = self.big_nz[m][ok]
        return z, np.where(nz > 0.9, 1, np.where(nz < -0.9, -1, 0)).astype(np.int8)

    def floor_below(self, x, y, z):
        zz, kk = self._cell(x, y)
        zz = zz[(kk == 1) & (zz <= z)]
        return float(zz.max()) if len(zz) else None

    def ceiling_above(self, x, y, z):
        zz, kk = self._cell(x, y)
        zz = zz[(kk == -1) & (zz >= z)]
        return float(zz.min()) if len(zz) else None

    def clear(self, x, y, z0, z1):
        zz, _ = self._cell(x, y)
        return not np.any((zz > z0) & (zz < z1))


def polar(r, th_deg, z=0.0):
    t = math.radians(th_deg)
    return np.array([r * math.cos(t), r * math.sin(t), z])


def avoided(th):
    return any(abs((th - a + 180) % 360 - 180) < w for a, w in AVOID)


# ---------------- ribbon boards ----------------
def ribbons(space):
    seats = json.load(open(SEATS))
    tiers = collections.defaultdict(list)
    for sec in seats["sections"]:
        for s in sec["seats"]:
            tiers[sec["tier"]].append((s[0] / 100, -s[1] / 100, s[2] / 100))
    so = USoup()
    runs_out = []
    for tier, pts in tiers.items():
        if tier == "lower":
            continue
        P = np.array(pts)
        th = np.degrees(np.arctan2(P[:, 1], P[:, 0])) % 360
        r = np.hypot(P[:, 0], P[:, 1])
        bins = np.arange(0, 360, 0.5)
        front = []
        for b in bins:
            m = (th >= b) & (th < b + 0.5)
            if not m.any():
                front.append(None)
                continue
            i = np.argmin(r[m])
            front.append((float(r[m][i]), float(P[m][i, 2])))
        # smooth the front line (aisles and vomitories make it jumpy)
        ok = [f is not None for f in front]
        rr = np.array([f[0] if f else np.nan for f in front])
        zz = np.array([f[1] if f else np.nan for f in front])
        for arr in (rr, zz):
            sm = arr.copy()
            for i in range(len(arr)):
                w = arr[[(i + k) % len(arr) for k in range(-3, 4)]]
                if np.isfinite(w).sum() >= 3:
                    sm[i] = np.nanmedian(w)
            arr[:] = sm
        good = []
        for i, b in enumerate(bins):
            if not ok[i] or not np.isfinite(rr[i]):
                good.append(None)
                continue
            t = b + 0.25
            placed = None
            edge, edge_fl = None, None
            for d in np.arange(0.3, 8.0, 0.3):              # walk toward the field until the floor drops away
                x, y, _ = polar(rr[i] - d, t)
                fl = space.floor_below(x, y, zz[i] + 0.5)
                if fl is not None and fl > zz[i] - 2.0:
                    edge, edge_fl = d, fl
                    continue
                if edge is not None and (fl is None or fl < edge_fl - 2.6):
                    rb = rr[i] - edge - 0.15
                    zt = edge_fl - 0.12
                    zb = zt - RIBBON_H
                    x, y, _ = polar(rb - 1.1, t)                # open air in front of the band: it can be seen
                    below = space.floor_below(x, y, zb - 0.05)
                    if (below is None or below < zb - 1.0) and space.clear(x, y, zb - 0.02, zt + 0.02):
                        placed = (rb, zb, zt)
                break
            good.append(placed)
        # contiguous runs, at least 6 m long
        runs, cur = [], []
        for i, g in enumerate(good):
            if g is None:
                if cur:
                    runs.append(cur)
                cur = []
            else:
                cur.append((bins[i] + 0.25, *g))
        if cur:
            if runs and good[0] is not None and runs[0][0][0] < 1.0:
                runs[0] = cur + runs[0]                    # wraps through 0 degrees
            else:
                runs.append(cur)
        for run in runs:
            if len(run) < 2:
                continue
            pts3 = [(polar(rb, t), zb, zt) for t, rb, zb, zt in run]
            length = sum(np.linalg.norm(pts3[k + 1][0] - pts3[k][0]) for k in range(len(pts3) - 1))
            if length < 6.0:
                continue
            band(so, pts3)
            runs_out.append({"tier": tier, "from_deg": round(run[0][0], 1), "to_deg": round(run[-1][0], 1),
                             "length_m": round(length, 1)})
    return so, runs_out


def band(so, pts3, depth=0.18):
    """An LED band along points [(xy0, z_bottom, z_top)], lit face toward the field, black box behind."""
    s = 0.0
    for k in range(len(pts3) - 1):
        (p0, b0, t0), (p1, b1, t1) = pts3[k], pts3[k + 1]
        seg = float(np.linalg.norm(p1[:2] - p0[:2]))
        u0, u1 = -s / RIBBON_TILE, -(s + seg) / RIBBON_TILE      # reads left to right from the field
        s += seg
        n0 = -p0[:2] / np.linalg.norm(p0[:2])
        n1 = -p1[:2] / np.linalg.norm(p1[:2])
        a, b = p0[:2], p1[:2]
        # lit face (faces the field: -radial); counter-clockwise points make this winding face inward
        q = [(*a, b0), (*b, b1), (*b, t1), (*a, t0)]
        so.quad(*q, "ObsRibbon", [(u0, 0), (u1, 0), (u1, 1), (u0, 1)])
        # housing: top, bottom and back
        ab, bb = a - n0 * depth, b - n1 * depth
        so.quad((*a, t0 + 0.02), (*b, t1 + 0.02), (*bb, t1 + 0.02), (*ab, t0 + 0.02), "ObsWall")
        so.quad((*ab, b0 - 0.02), (*bb, b1 - 0.02), (*b, b1 - 0.02), (*a, b0 - 0.02), "ObsWall")
        so.quad((*ab, b0 - 0.02), (*ab, t0 + 0.02), (*bb, t1 + 0.02), (*bb, b1 - 0.02), "ObsWall")


def fix_ribbon_winding(so):
    """Make every ribbon face point toward the field (its normal against the outward radial)."""
    for i, (f, m) in enumerate(zip(so.f, so.m)):
        if m != "ObsRibbon":
            continue
        a, b, c = (np.array(so.v[j]) for j in f)
        n = np.cross(b - a, c - a)
        ctr = (a + b + c) / 3
        if n[:2] @ ctr[:2] > 0:
            so.f[i] = (f[0], f[2], f[1])
            # swap the corner UVs to match the new order
            so.uv[f[1]], so.uv[f[2]] = so.uv[f[2]], so.uv[f[1]]
            so.v[f[1]], so.v[f[2]] = so.v[f[2]], so.v[f[1]]
            so.f[i] = f


# ---------------- centre board ring ----------------
def centre_ring(T, names):
    V = T[names == "CenterBoard"].reshape(-1, 3)
    c = np.array([(V[:, 0].min() + V[:, 0].max()) / 2, (V[:, 1].min() + V[:, 1].max()) / 2])
    a = (V[:, 0].max() - V[:, 0].min()) / 2 + 0.3
    b = (V[:, 1].max() - V[:, 1].min()) / 2 + 0.3
    z_top = float(V[:, 2].min()) - 0.4
    z_bot = z_top - 2.2
    so = USoup()
    N = 240
    ang = np.linspace(0, 2 * math.pi, N + 1)
    P = np.c_[c[0] + a * np.cos(ang), c[1] + b * np.sin(ang)]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    tile = 2.2 * 16
    for k in range(N):
        p0, p1 = P[k], P[k + 1]
        u0, u1 = s[k] / tile, s[k + 1] / tile
        # outer face (normal outward), inner face (inward), each reading left to right for its viewer
        so.quad((*p0, z_bot), (*p1, z_bot), (*p1, z_top), (*p0, z_top), "ObsRibbon", [(u0, 0), (u1, 0), (u1, 1), (u0, 1)])
        so.quad((*p1, z_bot), (*p0, z_bot), (*p0, z_top), (*p1, z_top), "ObsRibbon", [(-u1, 0), (-u0, 0), (-u0, 1), (-u1, 1)])
        so.quad((*p0, z_top), (*p1, z_top), (*p1, z_top + 0.05), (*p0, z_top + 0.05), "ObsGold")
        so.quad((*p0, z_bot - 0.05), (*p1, z_bot - 0.05), (*p1, z_bot), (*p0, z_bot), "ObsGold")
    # hangers up to the board
    for k in range(0, N, 20):
        x, y = P[k]
        so.box((x, y, (z_top + z_top + 0.4) / 2 + 0.02), (0.06, 0.06, 0.45), "ObsGold")
    return so, {"centre": [round(float(c[0]), 2), round(float(c[1]), 2)], "a_m": round(a, 1), "b_m": round(b, 1),
                "z_m": [round(z_bot, 2), round(z_top, 2)]}


# ---------------- the roof ----------------
def roof(T, names, length=150.0):
    """OBSIDIAN STADIUM across the glass roof, draped on it (lit both ways)."""
    m = np.isin(names, ["CanopyGlass", "Canopy", "CanopyBody", "CanopyFrame"])
    C = T[m]
    lo, hi = C.min(1), C.max(1)
    def top(x, y):
        k = (lo[:, 0] <= x) & (hi[:, 0] >= x) & (lo[:, 1] <= y) & (hi[:, 1] >= y)
        t = C[k]
        if not len(t):
            return None
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        v0, v1, v2 = c - a, b - a, np.array([x, y]) - a[:, :2]
        d00, d01, d11 = (v0[:, :2] ** 2).sum(1), (v0[:, :2] * v1[:, :2]).sum(1), (v1[:, :2] ** 2).sum(1)
        d20, d21 = (v2 * v0[:, :2]).sum(1), (v2 * v1[:, :2]).sum(1)
        den = d00 * d11 - d01 * d01 + 1e-18
        u, v = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
        ok = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1 + 1e-6)
        if not ok.any():
            return None
        return float((a[:, 2] + u * v0[:, 2] + v * v1[:, 2])[ok].max())
    h = length / 16
    nx, ny = 64, 4
    xs = np.linspace(-length / 2, length / 2, nx + 1)
    ys = np.linspace(-h / 2, h / 2, ny + 1)
    Z = np.zeros((nx + 1, ny + 1))
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            z = top(x, y)
            Z[i, j] = (z if z is not None else np.nan) + 0.4
    if np.isnan(Z).any():
        Z = np.where(np.isnan(Z), np.nanmax(Z), Z)
    u0, v0, u1, v1 = art.uv_rect("stadium")
    so = USoup()
    for i in range(nx):
        for j in range(ny):
            P = lambda ii, jj: (xs[ii], ys[jj], Z[ii, jj])  # noqa: E731
            U = lambda ii, jj: (u0 + (u1 - u0) * ii / nx, v0 + (v1 - v0) * jj / ny)  # noqa: E731
            # from above: text reads along +X with +Y up the letters
            so.quad(P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1), "ObsScreen",
                    [U(i, j), U(i + 1, j), U(i + 1, j + 1), U(i, j + 1)])
            # from below (inside the bowl looking up): mirrored so it reads the right way round
            Ub = lambda ii, jj: (u0 + (u1 - u0) * (nx - ii) / nx, v0 + (v1 - v0) * jj / ny)  # noqa: E731
            Pd = lambda ii, jj: (xs[ii], ys[jj], Z[ii, jj] - 0.08)  # noqa: E731
            so.quad(Pd(i, j + 1), Pd(i + 1, j + 1), Pd(i + 1, j), Pd(i, j),
                    "ObsScreen", [Ub(i, j + 1), Ub(i + 1, j + 1), Ub(i + 1, j), Ub(i, j)])
    return so, {"length_m": length, "z_m": [round(float(Z.min()), 1), round(float(Z.max()), 1)]}


# ---------------- plaza monuments ----------------
def monument(so, c, yaw_deg):
    """A 16 m black stone slab with the lit OBSIDIAN STADIUM lettering on both faces and a gold crest on top."""
    t = math.radians(yaw_deg)
    R = np.array([[math.cos(t), -math.sin(t), 0], [math.sin(t), math.cos(t), 0], [0, 0, 1]])
    loc = lambda x, y, z: tuple(np.asarray(c) + R @ np.array([x, y, z]))  # noqa: E731
    W, Dp, H = 18.0, 1.4, 3.4
    so.box(loc(0, 0, 0.15), (W + 1.0, Dp + 1.0, 0.3), "ObsGloss", R)          # plinth
    so.box(loc(0, 0, 0.3 + H / 2), (W, Dp, H), "ObsWall", R)                   # slab
    so.box(loc(0, 0, 0.3 + H + 0.03), (W + 0.1, Dp + 0.1, 0.06), "ObsGold", R)
    u0, v0, u1, v1 = art.uv_rect("stadium")
    for side in (1, -1):
        y = side * (Dp / 2 + 0.01)
        a, b = (-8.0, 8.0) if side < 0 else (8.0, -8.0)
        q = [loc(a, y, 1.45), loc(b, y, 1.45), loc(b, y, 2.45), loc(a, y, 2.45)]
        so.quad(*q, "ObsScreen", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        so.box(loc(0, side * (Dp / 2 + 0.03), 0.55), (W - 0.6, 0.04, 0.05), "ObsLightGold", R)
    # crest block on top
    cu0, cv0, cu1, cv1 = art.uv_rect("crest")
    so.box(loc(0, 0, 0.3 + H + 1.3), (2.6, 0.5, 2.5), "ObsWall", R)
    for side in (1, -1):
        y = side * 0.26
        a, b = (-1.2, 1.2) if side < 0 else (1.2, -1.2)
        so.quad(loc(a, y, H + 0.4), loc(b, y, H + 0.4), loc(b, y, H + 2.8), loc(a, y, H + 2.8), "ObsScreen",
                [(cu0, cv0), (cu1, cv0), (cu1, cv1), (cu0, cv1)])


def monuments(space):
    so = USoup()
    placed = []
    for th in (0.0, 45.0, 315.0, 90.0, 270.0, 135.0, 225.0):
        for r in np.arange(196.0, 262.0, 2.0):
            c = polar(r, th, FLOOR6)
            tang = np.array([-math.sin(math.radians(th)), math.cos(math.radians(th))])
            rad = c[:2] / np.linalg.norm(c[:2])
            ok = True
            for u in np.linspace(-10, 10, 11):
                for v in (-1.5, 0.0, 1.5):
                    x, y = c[:2] + tang * u + rad * v
                    fl = space.floor_below(x, y, FLOOR6 + 0.2)
                    if fl is None or abs(fl - FLOOR6) > 0.1 or not space.clear(x, y, FLOOR6 + 0.15, FLOOR6 + 8.0):
                        ok = False
                        break
                if not ok:
                    break
            if ok:
                monument(so, c, th + 90.0)            # long side along the tangent, faces in and out
                placed.append({"theta_deg": th, "r_m": float(r)})
                break
    return so, placed


# ---------------- concourse banners ----------------
def banners(space):
    so = USoup()
    placed = []
    kinds = ["banner0", "banner1", "banner2", "banner3"]
    n = 0
    for th in np.arange(0.0, 360.0, 5.0):
        if avoided(th) or 160 <= th <= 200:
            continue
        best = None
        for r in np.arange(128.0, 175.0, 1.0):
            x, y, _ = polar(r, th)
            fl = space.floor_below(x, y, FLOOR6 + 0.2)
            if fl is None or abs(fl - FLOOR6) > 0.1:
                continue
            ce = space.ceiling_above(x, y, FLOOR6 + 3.0)
            if ce is None or ce - FLOOR6 < 8.5 or ce - FLOOR6 > 14.0:
                continue
            if not space.clear(x, y, FLOOR6 + 0.2, ce - 0.1):
                continue
            # clear a metre either side along the tangent too
            t = np.array([-math.sin(math.radians(th)), math.cos(math.radians(th))])
            if all(space.clear(*(np.array([x, y]) + t * d), FLOOR6 + 4.0, ce - 0.1) for d in (-1.3, 1.3)):
                best = (r, ce)
                break
        if best is None:
            continue
        r, ce = best
        r += 2.0
        c = polar(r, th)
        t = np.array([-math.sin(math.radians(th)), math.cos(math.radians(th)), 0.0])
        rad = np.array([math.cos(math.radians(th)), math.sin(math.radians(th)), 0.0])
        zt, zb = ce - 0.6, ce - 0.6 - 4.8
        if zb < FLOOR6 + 3.2:
            zb = FLOOR6 + 3.2
            zt = zb + 4.8
        k1, k2 = kinds[n % 4], kinds[(n + 2) % 4]
        n += 1
        # a banner across the concourse (its faces look along it, at people walking the concourse)
        hw = 1.2
        A, B = c - rad * hw, c + rad * hw
        for (p, q), reg in (((A, B), k1), ((B, A), k2)):
            u0, v0, u1, v1 = art.uv_rect(reg)
            off = t * (0.02 if reg == k1 else -0.02)
            so.quad(tuple(p + off + [0, 0, zb]), tuple(q + off + [0, 0, zb]), tuple(q + off + [0, 0, zt]),
                    tuple(p + off + [0, 0, zt]), "ObsScreen", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        for z in (zb - 0.04, zt + 0.04):
            so.box(tuple(c + [0, 0, z]), (0.06, 0.06, 0.06), "ObsGold")
            mid = c + [0, 0, z]
            Rr = np.stack([rad, t, [0, 0, 1.0]], 1)
            so.box(tuple(mid), (2 * hw + 0.2, 0.05, 0.05), "ObsGold", Rr)
        for d in (-hw + 0.1, hw - 0.1):
            p = c + rad * d
            so.box(tuple(p + [0, 0, (zt + ce) / 2]), (0.02, 0.02, ce - zt), "ObsGold")
        placed.append({"theta_deg": float(th), "r_m": float(r), "z_m": [round(zb, 2), round(zt, 2)]})
    return so, placed


def ribbon_texture(path):
    from PIL import Image, ImageDraw
    w, h = 4096, 256
    img = Image.new("RGB", (w, h), art.INK)
    img.paste(art.wordmark(1700, 256, "OBSIDIAN"), (0, 0))
    art.gold_text(img, (2330, 128), "V8 FOUNDER EDITION", art.font(art.SANS, 62), tracking=0.3, anchor="mm")
    art.gold_text(img, (3530, 128), "LAUNCHING 2028", art.font(art.SANS, 74), tracking=0.3, anchor="mm", glow=8)
    d = ImageDraw.Draw(img)
    for x in (1730, 2944, 4060):  # gold diamond separators between phrases (last one meets the wrap)
        d.polygon([(x, 104), (x + 22, 128), (x, 152), (x - 22, 128)], fill=art.GOLD)
    for y in (12, 243):
        d.line([(0, y), (w, y)], fill=art.GOLD, width=6)
    img.save(path, optimize=True)


def main():
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default="")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    T, names = venue_triangles()
    print(f"venue: {len(T):,} triangles")
    space = Space(T)
    OUT.mkdir(parents=True, exist_ok=True)
    ribbon_texture(OUT / "T_Obsidian_Ribbon.png")
    rib, runs = ribbons(space)
    fix_ribbon_winding(rib)
    ring, ring_info = centre_ring(T, names)
    rf, roof_info = roof(T, names)
    mon, mon_info = monuments(space)
    ban, ban_info = banners(space)
    parts = []
    for name, so in (("SM_Obsidian_Ribbons", rib), ("SM_Obsidian_CentreRing", ring), ("SM_Obsidian_Roof", rf),
                     ("SM_Obsidian_Monuments", mon), ("SM_Obsidian_Banners", ban)):
        if not so.f:
            print(f"{name}: nothing placed")
            continue
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob = bu.to_object(name, so, merge=0.0)
        bu.export(ob, OUT / f"{name}.fbx")
        parts.append({"file": f"{name}.fbx", "frame": "venue", "tris": bu.tris(ob),
                      "solid": name == "SM_Obsidian_Monuments", "slots": [m.name for m in ob.data.materials]})
        print(f"{name}: {bu.tris(ob):,} triangles")
    total = sum(r["length_m"] for r in runs)
    print(f"ribbons: {len(runs)} runs, {total:,.0f} m; banners {len(ban_info)}; monuments {len(mon_info)}; "
          f"centre ring {ring_info}; roof {roof_info}")
    man_path = OUT / "obsidian_manifest.json"
    man = json.loads(man_path.read_text()) if man_path.exists() else {"parts": []}
    man["parts"] = [p for p in man["parts"] if not any(p["file"] == q["file"] for q in parts)] + parts
    man["ribbon_texture"] = "T_Obsidian_Ribbon.png"
    man_path.write_text(json.dumps(man, indent=1) + "\n")
    data = json.loads(DATA.read_text()) if DATA.exists() else {}
    data["branding"] = {"ribbons": runs, "ribbon_total_m": round(total, 1), "centre_ring": ring_info,
                        "roof": roof_info, "monuments": mon_info, "banners": ban_info}
    DATA.write_text(json.dumps(data, indent=1) + "\n")
    if a.preview:
        preview(a.preview)


def preview(path):
    """Cycles check render: the bowl with the branding, from the far end, and the plaza."""
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for f in ["SM_Stadium_Main_BowlFrame", "SM_Stadium_Main_CenterBoard", "SM_Stadium_Main_Glass2",
              "SM_Stadium_Main_Ground", "SM_Stadium_Main_CanopyBody"]:
        p = VENUE / f"{f}.fbx"
        if p.exists():
            bpy.ops.import_scene.fbx(filepath=str(p))
    bpy.ops.import_scene.fbx(filepath=str(VENUE / "Suites/SM_Stadium_Main_Bowl_Suites.fbx"))
    for f in ("SM_Obsidian_Ribbons", "SM_Obsidian_CentreRing", "SM_Obsidian_Roof", "SM_Obsidian_Monuments",
              "SM_Obsidian_Banners"):
        if (OUT / f"{f}.fbx").exists():
            bpy.ops.import_scene.fbx(filepath=str(OUT / f"{f}.fbx"))
    looks = {"ObsWall": dict(color=(0.02, 0.02, 0.022), rough=0.7), "ObsGloss": dict(color=(0.01, 0.01, 0.011), rough=0.2),
             "ObsGold": dict(color=(0.78, 0.58, 0.30), rough=0.25, metal=1.0),
             "ObsLightGold": dict(color=(1, 0.75, 0.4), emit=10.0),
             "ObsScreen": dict(color=(1, 1, 1), emit=3.0, image=str(OUT / "T_Obsidian_Signs.png"), emit_image=True),
             "ObsRibbon": dict(color=(1, 1, 1), emit=3.0, image=str(OUT / "T_Obsidian_Ribbon.png"), emit_image=True)}
    bu.look(looks)
    for mat in bpy.data.materials:
        if not any(mat.name.startswith(k) for k in looks):
            bu.look({mat.name: dict(color=(0.35, 0.35, 0.36), rough=0.8)})
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.015, 0.02, 0.04, 1)
    bu.light("SUN", "moon", (0, 0, 200), 0.15)
    for k, (eye, tgt, lens) in enumerate((((-20.0, -30.0, 12.0), (0.0, 120.0, 35.0), 16),
                                          ((40.0, 20.0, 14.0), (-120.0, -40.0, 45.0), 16),
                                          ((330.0, -120.0, 180.0), (0.0, 0.0, 60.0), 30))):
        sc.camera = bu.camera(f"c{k}", eye, tgt, lens)
        sc.camera.data.clip_end = 3000
        sc.render.filepath = path.replace(".png", f"_{k}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
