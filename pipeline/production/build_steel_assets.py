"""Steel and sound for an end-stage stadium show, at real size, from the stage kit (step 3 of the production).

Builds, in the floor frame (kit metres: field centre at the origin, +x toward the audience, Z up, z 0 = floor top):
  SM_Prod_Steel     ground-supported steel: 20.5" box-truss backbones with rear rakers and ballast behind every LED
                    column, IMAG towers (30" truss) carrying the side PA, the main PA wings with cantilever headers,
                    delay / follow-spot towers with a platform, rails and two follow spots, chain motors and chains
  SM_Prod_PA        line arrays: main hangs of 16, flown subs of 12, side hangs of 12, delay hangs of 12, lip fills
  SM_Prod_Deck      deck dressing: pleated black skirts with vent panels, white edge tape, cable ramps to FOH,
                    black cabinet backs behind every LED face, deck panel seams, a warm light line under every deck
                    edge, the pit camera on its dolly track, amp racks under the PA wings, road cases in rows,
                    a jacketed barricade ring and a skirt round each delay tower
                    (SM_Prod_Steel also carries crew stairs with handrails, tower outriggers and ladders)
  SM_Prod_StructureDrape  black ground cover laid on the treads where seats come out for the steel (venue frame)
and steel_manifest.json with the seats the steel stands on ("structureKills", seat indexes per section of seats.json):
seats inside the deck, the LED columns, the IMAG and PA towers and under raker feet are taken out of the house.

Where the steel lands in the bowl (rakers, IMAG legs), feet stand on the seating: ground height comes from the seat
map (the tread under the nearest seats).
Run with Blender's Python module (bpy 5.0.1):
    bpyenv/bin/python -I pipeline/production/build_steel_assets.py --kit content/stages/stadium/stadium_horizon.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_floor_assets import Mesh, drape, to_blender  # noqa: E402
from build_bowl_assets import TREAD_BELOW_SEAT  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
T20, T30, T12 = 0.52, 0.76, 0.30  # box truss sizes (m): 20.5", 30", 12"


# ---------------- primitives ----------------
def frame(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    L = float(np.linalg.norm(d))
    z = d / L
    x = np.cross(z, [0, 0, 1]) if abs(z[2]) < 0.99 else np.array([1.0, 0, 0])
    x /= np.linalg.norm(x)
    return a, b, L, x, np.cross(z, x), z


def truss(m, a, b, s, mat="Aluminium"):
    """Box truss of section s from a to b: four chords, a diagonal per face per bay, end frames every 3 m section."""
    a, b, L, x, y, z = frame(a, b)
    h = s / 2 - 0.025
    corners = [(-h, -h), (h, -h), (h, h), (-h, h)]
    for cx, cy in corners:
        o = cx * x + cy * y
        m.beam(a + o, b + o, 0.05, mat)
    n = max(1, int(round(L / s)))
    per_section = max(1, int(round(3.0 / s)))
    for i in range(n):
        t0, t1 = a + z * L * i / n, a + z * L * (i + 1) / n
        for f in range(4):
            c0, c1 = corners[f], corners[(f + 1) % 4]
            p0 = c0[0] * x + c0[1] * y
            p1 = c1[0] * x + c1[1] * y
            if (i + f) % 2:
                m.beam(t0 + p0, t1 + p1, 0.025, mat)
            else:
                m.beam(t0 + p1, t1 + p0, 0.025, mat)
        if i % per_section == 0 or i == n - 1:
            t = t0 if i % per_section == 0 else t1
            for f in range(4):
                c0, c1 = corners[f], corners[(f + 1) % 4]
                m.beam(t + c0[0] * x + c0[1] * y, t + c1[0] * x + c1[1] * y, 0.03, mat)


def base(m, c, z, size=1.2):
    """Steel base plate with two concrete ballast blocks."""
    x, y = c
    m.box((x, y, z + 0.03), (size, size, 0.06), "SteelBlack")
    for s in (-1, 1):
        m.box((x + s * size * 0.27, y, z + 0.06 + 0.3), (size * 0.48, size, 0.6), "Ballast")


def motor(m, top, bottom):
    """Chain hoist hanging under a header: chain from the header to the body, hook chain on to the load."""
    top, bottom = np.asarray(top, float), np.asarray(bottom, float)
    body = top + (bottom - top) * 0.25
    m.beam(top, body + [0, 0, 0.22], 0.015, "Chain")
    m.box(body, (0.28, 0.30, 0.42), "Motor")
    m.beam(body - [0, 0, 0.22], bottom, 0.015, "Chain")


def rail(m, pts, h=1.1):
    pts = [np.asarray(p, float) for p in pts]
    for p, q in zip(pts, pts[1:]):
        m.beam(p + [0, 0, h], q + [0, 0, h], 0.045, "Aluminium")
        m.beam(p + [0, 0, h / 2], q + [0, 0, h / 2], 0.035, "Aluminium")
        m.beam(p, p + [0, 0, h], 0.045, "Aluminium")


def Ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def Rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


# ---------------- PA ----------------
def pa_box(kind):
    """One cabinet in its own frame: +X forward, origin at the top-front rigging point. Returns (Mesh, front height)."""
    c = Mesh()
    if kind == "line":
        W, hf, hb, D = 1.34, 0.42, 0.34, 0.56
    elif kind == "sub":
        W, hf, hb, D = 1.34, 0.55, 0.55, 0.85
    else:  # lip fill
        W, hf, hb, D = 0.55, 0.30, 0.30, 0.32
    v = np.array([[0, -W / 2, 0], [0, W / 2, 0], [0, W / 2, -hf], [0, -W / 2, -hf],
                  [-D, -W / 2, -(hf - hb) / 2], [-D, W / 2, -(hf - hb) / 2], [-D, W / 2, -(hf + hb) / 2], [-D, -W / 2, -(hf + hb) / 2]])
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [3, 7, 6], [3, 6, 2], [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]]
    c.add(v, f, "PABox")
    c.box((0.006, 0, -hf / 2), (0.012, W - 0.06, hf - 0.04), "PAGrille")       # front grille
    if kind != "fill":
        for s in (-1, 1):  # side rigging plates front and back
            c.box((-0.04, s * (W / 2 + 0.01), -0.06), (0.10, 0.02, 0.10), "SteelBlack")
            c.box((-D + 0.06, s * (W / 2 + 0.01), -(hf - hb) / 2 - 0.06), (0.10, 0.02, 0.10), "SteelBlack")
        c.box((-D / 2, 0, -(hf - hb) / 4 + 0.012), (D * 0.5, 0.16, 0.025), "SteelBlack")  # handle / top rail
    return c, hf


def line_array(m, grid, yaw_deg, n, kind="line", tilt_deg=-1.0, splays=None, header_z=None):
    """Hang n cabinets under a bumper grid at grid=(x, y, z), facing yaw. J-curve from the splay list.
    Two chain motors from the bumper up to header_z."""
    box, hf = pa_box(kind)
    V = np.concatenate(box.v)
    F = np.concatenate(box.f)
    Mm = np.concatenate(box.m)
    R0 = Rz(math.radians(yaw_deg))
    if splays is None:
        splays = [0, 0.5, 0.5, 1, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 10][:n] if kind == "line" else [0] * n
    p = np.asarray(grid, float) - [0, 0, 0.14]
    ang = math.radians(tilt_deg)
    for k in range(n):
        ang += math.radians(splays[k] if k < len(splays) else 0)
        R = R0 @ Ry(ang)
        m.v.append(V @ R.T + p)
        m.f.append(F + m.n)
        m.m.append(Mm)
        m.n += len(V)
        p = p + R @ np.array([0, 0, -hf])
    gx, gy, gz = grid
    W = 1.5 if kind != "fill" else 0.7
    m.box((gx, gy, gz - 0.07), (0.9, W, 0.12), "SteelBlack", Rz(math.radians(yaw_deg)))  # bumper
    if header_z is not None:
        off = R0 @ np.array([0, W / 2 - 0.15, 0])
        for s in (-1, 1):
            motor(m, (gx + s * off[0], gy + s * off[1], header_z), (gx + s * off[0], gy + s * off[1], gz))
    return p[2]


# ---------------- deck dressing ----------------
def pleated(m, pts, z0, z1, pleat=0.16, depth=0.025, closed=False):
    """Pleated black skirt along a polyline. Give the points clockwise as seen from above: the skirt then faces
    outward (the left of travel). It used to face the other way: seen from the house the skirt was not drawn at all,
    only the bare side of the deck behind it."""
    pts = [np.asarray(p, float) for p in pts] + ([np.asarray(pts[0], float)] if closed else [])
    for p, q in zip(pts, pts[1:]):
        d = q - p
        L = float(np.linalg.norm(d))
        t = d / L
        nrm = np.array([-t[1], t[0]])  # left of travel
        k = max(1, int(L / pleat))
        for i in range(k):
            a = p + t * L * i / k
            b = p + t * L * (i + 1) / k
            mid = (a + b) / 2 + nrm * depth
            for u, w in ((a, mid), (mid, b)):
                v = [[u[0], u[1], z0], [w[0], w[1], z0], [w[0], w[1], z1], [u[0], u[1], z1]]
                m.add(v, [[0, 2, 1], [0, 3, 2]], "Skirt")


def rect_outline(x0, x1, y0, y1, off):
    """Clockwise seen from above, the order pleated() wants."""
    return [(x0 - off, y1 + off), (x0 - off, y0 - off), (x1 + off, y0 - off), (x1 + off, y1 + off)][::-1]


# ---------------- the build ----------------
class Ground:
    """Height of the bowl's treads under a point (from the seat map); 0 (the floor) where there are no seats."""

    def __init__(self, seats):
        from scipy.spatial import cKDTree
        P = []
        self.where = []
        for sec in seats["sections"]:
            for k, s in enumerate(sec["seats"]):
                P.append((s[0] / 100, -s[1] / 100, s[2] / 100 - TREAD_BELOW_SEAT))
                self.where.append((sec["id"], k))
        self.P = np.array(P)
        self.tree = cKDTree(self.P[:, :2])

    def z(self, x, y, r=1.5):
        idx = self.tree.query_ball_point((x, y), r)
        return float(self.P[idx, 2].min()) if idx else 0.0


def build(kit, seats):
    steel, pa, deck = Mesh(), Mesh(), Mesh()
    G = Ground(seats)
    kills = []  # (kind, polygon-ish test) collected as callables over seat points
    els = {e["id"]: e for e in kit["elements"]}

    # LED columns: cabinet back, truss backbone, ladders, rakers into the killed seats behind, ballast
    for e in kit["elements"]:
        if e["kind"] != "led_surface":
            continue
        face_x = e["x"] + e["w"] / 2
        y0, y1, zb, zt = e["y"] - e["d"] / 2, e["y"] + e["d"] / 2, e["z"], e["z"] + e["h"]
        deck.box((face_x - 0.06, e["y"], (zb + zt) / 2), (0.12, e["d"], e["h"]), "SteelBlack")  # cabinet backs
        imag = e["id"].startswith("imag")
        s = T30 if imag else T20
        bx = face_x - 0.14 - s / 2 - (0.0 if not imag else 0.1)
        legs_y = [y0 + 0.45, y1 - 0.45]
        if not imag:
            for ly in legs_y:
                truss(steel, (bx, ly, zb), (bx, ly, zt + 0.5), s, "SteelBlack")
                # raker: from 60% up the leg back to the ground behind the stage, ballasted
                top = np.array([bx, ly, zb + 0.6 * e["h"]])
                fx = bx - 0.5 * e["h"]
                fz = max(0.0, G.z(fx, ly))
                truss(steel, top, (fx, ly, fz + 0.7), T12, "SteelBlack")
                base(steel, (fx, ly), fz)
                kills.append(("line", (bx, ly), (fx, ly), 1.0))
            truss(steel, (bx, legs_y[0], zt + 0.5 - s / 2), (bx, legs_y[1], zt + 0.5 - s / 2), s, "SteelBlack")  # header
            z = zb + 6.0
            while z < zt - 2:
                truss(steel, (bx, legs_y[0], z), (bx, legs_y[1], z), T12, "SteelBlack")  # ladder ties
                z += 6.0
            kills.append(("box", (e["x"] - e["w"] / 2 - 1.0, face_x + 0.5, y0 - 0.8, y1 + 0.8)))
        else:
            # IMAG tower: front and back legs at both edges, header, girts; the side PA hangs off the outboard end
            sgn = 1 if e["y"] > 0 else -1
            back_x = bx - 2.4
            top = zt + 1.0
            for ly in legs_y:
                for lx in (bx, back_x):
                    gz = max(0.0, G.z(lx, ly))
                    truss(steel, (lx, ly, gz + 0.06), (lx, ly, top), s, "SteelBlack")
                    base(steel, (lx, ly), gz)
                for z in np.arange(4.0, top - 1.0, 6.0):
                    truss(steel, (back_x, ly, z), (bx, ly, z), T12, "SteelBlack")
            for lx in (bx, back_x):
                truss(steel, (lx, legs_y[0] - s / 2, top - s / 2), (lx, legs_y[1] + s / 2, top - s / 2), s, "SteelBlack")
            out_y = (y1 if sgn > 0 else y0) + sgn * 2.4
            truss(steel, (bx, (y1 if sgn > 0 else y0), top - s / 2), (bx, out_y + sgn * 0.6, top - s / 2), s, "SteelBlack")
            truss(steel, (back_x, (y1 if sgn > 0 else y0), top - s / 2), (back_x, out_y + sgn * 0.6, top - s / 2), s, "SteelBlack")
            line_array(pa, (bx + 0.3, out_y, top - 1.6), 55.0 * sgn, 12, header_z=top - s)
            kills.append(("box", (back_x - 1.0, face_x + 0.5, y0 - 1.0, y1 + 1.0)))

    # main PA wings: four-leg towers just off the downstage corners, cantilever header, main + flown sub hangs
    dm = els["deck_main"]
    front = dm["x"] + dm["w"] / 2
    half = dm["d"] / 2
    for sgn in (1, -1):
        ly = [sgn * (half + 0.6), sgn * (half + 6.6)]
        lx = [front - 4.5, front - 7.0]
        top = 25.0
        for x_ in lx:
            for y_ in ly:
                gz = max(0.0, G.z(x_, y_, 1.0))
                truss(steel, (x_, y_, gz + 0.06), (x_, y_, top), T30, "Aluminium")
                base(steel, (x_, y_), gz)
            truss(steel, (x_, ly[0], top - T30 / 2), (x_, ly[1], top - T30 / 2), T30, "Aluminium")
            for z in (6.0, 12.0, 18.0):
                truss(steel, (x_, ly[0], z), (x_, ly[1], z), T12, "Aluminium")
        for y_ in ly:
            truss(steel, (lx[1], y_, top - T30 / 2), (front - 1.2, y_, top - T30 / 2), T30, "Aluminium")  # cantilever
            for z in (6.0, 12.0, 18.0):
                truss(steel, (lx[1], y_, z), (lx[0], y_, z), T12, "Aluminium")
        hx = front - 2.0
        line_array(pa, (hx, sgn * (half + 5.2), top - 1.2), -6.0 * sgn, 16, header_z=top - T30)
        line_array(pa, (hx - 0.2, sgn * (half + 1.9), top - 1.2), 0.0, 12, kind="sub", header_z=top - T30)
        kills.append(("box", (lx[1] - 1.5, front - 1.0, min(ly) - 1.2, max(ly) + 1.2)))

    # lip fills along the downstage edge
    for yy in (5.0, 11.0, 17.0, 23.0):
        for sgn in (1, -1):
            line_array(pa, (front - 0.35, sgn * yy, dm["z"] + 0.32), -6.0 * sgn, 1, kind="fill", tilt_deg=-12.0)

    # delay / follow-spot towers
    for e in kit["elements"]:
        if e["kind"] != "truss":
            continue
        cx, cy, w, d, h = e["x"], e["y"], e["w"], e["d"], e["h"]
        legs = [(cx + sx * (w / 2 - T20 / 2), cy + sy * (d / 2 - T20 / 2)) for sx in (-1, 1) for sy in (-1, 1)]
        for lx_, ly_ in legs:
            truss(steel, (lx_, ly_, 0.06), (lx_, ly_, h), T20, "Aluminium")
            steel.box((lx_, ly_, 0.03), (1.0, 1.0, 0.06), "SteelBlack")
        ring = legs[0], legs[1], legs[3], legs[2]
        for z in list(np.arange(4.0, h - 1.0, 4.0)) + [h - T20 / 2]:
            for p, q in zip(ring, ring[1:] + ring[:1]):
                truss(steel, (p[0], p[1], z), (q[0], q[1], z), T12 if z < h - 1 else T20, "Aluminium")
        for k in range(4):  # water ballast tanks round the base
            a = math.pi / 4 + k * math.pi / 2
            steel.box((cx + math.cos(a) * (w / 2 + 0.9), cy + math.sin(a) * (d / 2 + 0.9), 0.58), (1.2, 1.0, 1.15), "Ballast")
        # platform on top, rails, two follow spots aimed at the stage
        steel.box((cx, cy, h + 0.05), (w + 0.4, d + 0.4, 0.1), "SteelBlack")
        hw, hd = w / 2 + 0.2, d / 2 + 0.2
        rail(steel, [(cx - hw, cy - hd, h + 0.1), (cx + hw, cy - hd, h + 0.1), (cx + hw, cy + hd, h + 0.1), (cx - hw, cy + hd, h + 0.1), (cx - hw, cy - hd, h + 0.1)])
        stage = np.array([dm["x"], 0.0, dm["z"] + 1.5])
        for k, dy in enumerate((-0.7, 0.7)):
            p = np.array([cx - 0.5, cy + dy, h + 0.1])
            steel.box(p + [0, 0, 0.45], (0.5, 0.5, 0.9), "SteelBlack")                     # stand
            aim = stage - (p + [0, 0, 1.1])
            aim /= np.linalg.norm(aim)
            steel.beam(p + [0, 0, 1.1] - aim * 0.55, p + [0, 0, 1.1] + aim * 0.65, 0.34, "Motor")  # follow spot body
        # delay hang on a cantilever toward the back of the house
        arm_z = h - 1.0
        for ly_ in (cy - d / 2 + T20 / 2, cy + d / 2 - T20 / 2):
            truss(steel, (cx + w / 2 - T20 / 2, ly_, arm_z), (cx + w / 2 + 2.6, ly_, arm_z), T12, "Aluminium")
        truss(steel, (cx + w / 2 + 2.45, cy - d / 2, arm_z), (cx + w / 2 + 2.45, cy + d / 2, arm_z), T12, "Aluminium")
        line_array(pa, (cx + w / 2 + 2.0, cy, arm_z - 0.7), -8.0 * (1 if cy > 0 else -1), 12, tilt_deg=2.0, header_z=arm_z - 0.15)

    # deck dressing: skirts (pleated), vent panels, white edge tape
    for e in kit["elements"]:
        if e["kind"] not in ("deck",):
            continue
        z1 = e["z"] - 0.06
        if e["shape"] == "rect":
            x0, x1 = e["x"] - e["w"] / 2, e["x"] + e["w"] / 2
            y0, y1 = e["y"] - e["d"] / 2, e["y"] + e["d"] / 2
            pleated(deck, rect_outline(x0, x1, y0, y1, 0.03), 0.0, z1, closed=True)
            for (a, b) in zip(rect_outline(x0, x1, y0, y1, 0.0), rect_outline(x0, x1, y0, y1, 0.0)[1:] + rect_outline(x0, x1, y0, y1, 0.0)[:1]):
                a, b = np.array(a), np.array(b)
                L = np.linalg.norm(b - a)
                c = (a + b) / 2
                deck.box((c[0], c[1], e["z"] + 0.002), (abs(b[0] - a[0]) + 0.05 if abs(b[0] - a[0]) > 0.1 else 0.05,
                                                        abs(b[1] - a[1]) + 0.05 if abs(b[1] - a[1]) > 0.1 else 0.05, 0.004), "Tape")
            if e["id"] == "deck_main":  # vent panels in the front skirt either side of the runway
                for sgn in (1, -1):
                    for k in range(6):
                        yy = sgn * (4.5 + k * 4.0)
                        deck.box((x1 + 0.06, yy, z1 * 0.45), (0.03, 2.4, 0.9), "PAGrille")
        else:
            r = e["r"] + 0.03
            n = int(2 * math.pi * r / 0.5)
            pts = [(e["x"] + r * math.cos(2 * math.pi * k / n), e["y"] - r * math.sin(2 * math.pi * k / n)) for k in range(n)]
            pleated(deck, pts, 0.0, z1, closed=True)
            for k in range(n):
                a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
                p = (e["x"] + e["r"] * math.cos((a0 + a1) / 2), e["y"] + e["r"] * math.sin((a0 + a1) / 2))
                deck.box((p[0], p[1], e["z"] + 0.002), (0.05, 2 * math.pi * e["r"] / n + 0.02, 0.004), "Tape", Rz((a0 + a1) / 2))
    # cable ramps from the B-stage to front of house (sound, light and video snakes)
    bs = els["bstage"]
    x = bs["x"] + bs["r"] + 0.6
    while x < 29.5:
        deck.box((x + 0.45, 4.5, 0.04), (0.9, 0.55, 0.08), "CableRamp")
        deck.box((x + 0.45, 4.5, 0.085), (0.9, 0.18, 0.01), "SteelBlack")  # lid hinge stripe
        x += 0.92
    dressing(kit, G, steel, deck)
    return steel, pa, deck, kills, G


def stairs(m, top, run_dir, width, z_top, z_bot=0.0, rise=0.18, going=0.28):
    """Crew stairs with handrails: a landing at `top` (x, y: the middle of its outer edge) level with z_top, treads
    stepping down along run_dir (a unit x/y vector). Black treads with a white nosing, aluminium stringers and rails."""
    top = np.asarray(top, float)
    d = np.asarray(run_dir, float)
    side = np.array([-d[1], d[0]])
    n = max(1, int(round((z_top - z_bot) / rise)) - 1)
    r = (z_top - z_bot) / (n + 1)
    land = 1.2
    c = top + d * land / 2
    size = lambda along, across, h: (abs(d[0]) * along + abs(side[0]) * across, abs(d[1]) * along + abs(side[1]) * across, h)
    m.box((c[0], c[1], z_top - 0.03), size(land, width, 0.06), "DeckBlack")
    for a in (-1, 1):
        for b in (-1, 1):
            p = c + d * a * (land / 2 - 0.06) + side * b * (width / 2 - 0.06)
            m.beam((p[0], p[1], z_bot), (p[0], p[1], z_top - 0.06), 0.048, "Aluminium")
    start = top + d * land
    for k in range(n):
        p = start + d * going * (k + 0.5)
        z = z_top - r * (k + 1)
        m.box((p[0], p[1], z - 0.02), size(going, width, 0.04), "DeckBlack")
        e = p - d * (going / 2 - 0.02)
        m.box((e[0], e[1], z + 0.002), size(0.04, width, 0.004), "Tape")
    end = start + d * going * n
    for b in (-1, 1):
        o = side * b * (width / 2 + 0.03)
        m.beam((start[0] + o[0], start[1] + o[1], z_top - 0.12), (end[0] + o[0], end[1] + o[1], z_bot + 0.05), 0.09, "Aluminium")   # stringer
        pts = [(top[0] + o[0], top[1] + o[1], z_top), (start[0] + o[0], start[1] + o[1], z_top), (end[0] + o[0], end[1] + o[1], z_bot + r)]
        for p, q in zip(pts, pts[1:]):
            for h in (1.0, 0.5):
                m.beam((p[0], p[1], p[2] + h), (q[0], q[1], q[2] + h), 0.042, "Aluminium")
        for p in pts + [((pts[1][0] + pts[2][0]) / 2, (pts[1][1] + pts[2][1]) / 2, (pts[1][2] + pts[2][2]) / 2)]:
            m.beam(p, (p[0], p[1], p[2] + 1.0), 0.042, "Aluminium")


def outrigger(m, leg, out, z_at=3.2, reach=1.7, gz=0.0, mat="SteelBlack"):
    """A tower outrigger: a strut from the leg at z_at down to a screw-jack foot `reach` out along `out`, tied back
    to the base of the leg."""
    leg = np.asarray(leg, float)
    o = np.asarray(out, float) / np.linalg.norm(out)
    foot = leg + o * reach
    m.beam((leg[0], leg[1], gz + z_at), (foot[0], foot[1], gz + 0.22), 0.09, mat)
    m.beam((leg[0], leg[1], gz + 0.22), (foot[0], foot[1], gz + 0.22), 0.07, mat)
    m.cyl((foot[0], foot[1], gz + 0.03), 0.035, 0.22, "Steel", 8)                       # jack screw
    m.box((foot[0], foot[1], gz + 0.015), (0.38, 0.38, 0.03), "Steel")                  # foot plate
    m.box((foot[0], foot[1], gz - 0.0 + 0.045), (0.5, 0.5, 0.03), "Ballast")            # timber pad under it


def dressing(kit, G, steel, deck):
    """The detail a load-in leaves behind: outriggers and braces on the towers, crew stairs with rails at the wings
    and off the runway, deck panel seams, a warm light line under every deck edge, the pit camera's track, amp racks
    under the PA wings, road cases in rows, and a jacketed barricade ring with a ladder at each delay tower."""
    import foh_kit
    from build_floor_assets import Mesh
    els = {e["id"]: e for e in kit["elements"]}
    dm, rw, bs = els["deck_main"], els["runway"], els["bstage"]
    front, back = dm["x"] + dm["w"] / 2, dm["x"] - dm["w"] / 2
    half = dm["d"] / 2

    # deck panel seams: 4 x 8 ft panels, the long side across the stage
    for e in (dm, rw):
        x0, x1 = e["x"] - e["w"] / 2, e["x"] + e["w"] / 2
        y0, y1 = e["y"] - e["d"] / 2, e["y"] + e["d"] / 2
        x = x0 + 1.22
        while x < x1 - 0.05:
            deck.box((x, e["y"], e["z"] + 0.0015), (0.012, e["d"] - 0.1, 0.003), "PAGrille")
            x += 1.22
        y = y0 + (2.44 if e is dm else 2.0)
        while y < y1 - 0.05:
            deck.box((e["x"], y, e["z"] + 0.0015), (e["w"] - 0.1, 0.012, 0.003), "PAGrille")
            y += 2.44
    # a warm light line under the lip of every edge the house sees
    lip = lambda e: e["z"] - 0.13
    for sgn in (-1, 1):
        deck.box((front + 0.075, sgn * (half + rw["d"] / 2) / 2, lip(dm)), (0.02, half - rw["d"] / 2, 0.025), "EdgeLight")
        deck.box((rw["x"] + 0.3, sgn * (rw["d"] / 2 + 0.075), lip(rw)), (rw["w"] - 1.2, 0.02, 0.025), "EdgeLight")
    n = 72
    r = bs["r"] + 0.075
    for k in range(n):
        a0, a1 = 2 * math.pi * k / n, 2 * math.pi * (k + 1) / n
        am = (a0 + a1) / 2
        px, py = bs["x"] + r * math.cos(am), bs["y"] + r * math.sin(am)
        if px < bs["x"] and abs(py) < rw["d"] / 2 + 0.2:                                  # where the runway joins
            continue
        deck.box((px, py, lip(bs)), (0.02, 2 * math.pi * r / n + 0.01, 0.025), "EdgeLight", Rz(am))

    # crew stairs: up to the main deck at both ends of the pit (the bowl's first rows stand where wing stairs would
    # go), and off the runway into the pit lane
    for sgn in (-1, 1):
        stairs(steel, (front + 0.52, sgn * (half - 0.9)), (0, -sgn), 0.9, dm["z"])
        stairs(steel, (front + 5.0, sgn * (rw["d"] / 2 + 0.5)), (1, 0), 0.9, rw["z"])
    # outriggers: the PA wing towers (outboard and downstage), braces on the delay towers
    for sgn in (1, -1):
        ly = [sgn * (half + 0.6), sgn * (half + 6.6)]
        lx = [front - 4.5, front - 7.0]
        for x_ in lx:
            gz = max(0.0, G.z(x_, ly[1], 1.0))
            outrigger(steel, (x_, ly[1]), (0, sgn), gz=gz, mat="Aluminium")
        for y_ in ly:
            gz = max(0.0, G.z(lx[0], y_, 1.0))
            outrigger(steel, (lx[0], y_), (1, 0), reach=1.3, gz=gz, mat="Aluminium")
        # amp world beside the wing, on the floor between the deck and the bowl's first row: amp racks in a row with
        # their faces outboard, the feeder distribution at the end, road cases stacked under the wing
        amp = Mesh()
        k = foh_kit.Kit(amp, (0.0, 0.0))
        for i in range(5):
            k.rack(0.0, -1.52 + 0.76 * i, 0.0, h=1.5, w=0.6, face=1)
        k.edged(0.0, 2.55, 0.0, (0.7, 0.9, 1.0))
        deck.merge(amp, [(front - 2.1, sgn * (half + 1.75), 0.0, 90.0 * sgn)])
        cases = Mesh()
        k = foh_kit.Kit(cases, (0.0, 0.0))
        for i, (u, v) in enumerate(((0, 0), (0, 0.72), (1.35, 0), (1.35, 0.72))):
            k.case(u, v, 0.0, (1.2, 0.6, 0.78))
            if i in (0, 3):
                k.case(u, v, 0.78, (1.2, 0.6, 0.6))
        deck.merge(cases, [(front - 6.45, sgn * (half + 1.9) - 0.36, 0.0, 0.0)])
    # the pit camera: a dolly track along the front of the stage on stage left, the camera on its pedestal
    px = (front + 1.8 / 2) + 0.05
    y0, y1 = rw["d"] / 2 + 2.6, half - 7.5
    for o in (-0.31, 0.31):
        deck.beam((px + o, y0, 0.06), (px + o, y1, 0.06), 0.04, "Aluminium")
    y = y0 + 0.4
    while y < y1:
        deck.box((px, y, 0.02), (0.8, 0.09, 0.03), "SteelBlack")
        y += 1.2
    cy = (y0 + y1) / 2 - 3.0
    deck.box((px, cy, 0.16), (0.85, 1.1, 0.07), "SteelBlack")                            # the dolly
    for o in (-0.31, 0.31):
        for q in (-0.4, 0.4):
            deck.cyl((px + o, cy + q, 0.07), 0.05, 0.06, "Skirt", 8)
    deck.cyl((px, cy, 0.19), 0.07, 1.15, "SteelBlack", 10)                               # pedestal
    deck.box((px - 0.05, cy, 1.48), (0.55, 0.26, 0.3), "Console")                        # camera, lens to the stage
    deck.beam((px - 0.3, cy, 1.48), (px - 0.75, cy, 1.52), 0.16, "Console")
    deck.box((px + 0.32, cy, 1.62), (0.05, 0.2, 0.14), "Screen")                         # viewfinder
    deck.cyl((px + 0.2, cy - 0.35, 0.19), 0.17, 0.5, "Skirt", 10)                        # the operator's seat

    # delay towers: brace struts to jacked feet, a crew ladder, a jacketed barricade ring with a gate
    for e in kit["elements"]:
        if e["kind"] != "truss":
            continue
        cx, cy, w, d, h = e["x"], e["y"], e["w"], e["d"], e["h"]
        for ox, oy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            leg = (cx + ox * (w / 2 - T20 / 2), cy + oy * (d / 2 - T20 / 2))
            outrigger(steel, leg, (ox, oy), z_at=7.5, reach=1.55)
        lx_, ly_ = cx + w / 2 + 0.06, cy - d / 2 + T20 + 0.25                             # ladder up the house side
        for o in (-0.2, 0.2):
            steel.beam((lx_, ly_ + o, 0.1), (lx_, ly_ + o, h + 1.1), 0.04, "Aluminium")
        z = 0.4
        while z < h:
            steel.beam((lx_, ly_ - 0.2, z), (lx_, ly_ + 0.2, z), 0.028, "Aluminium")
            z += 0.3
        k = foh_kit.Kit(deck, (cx, cy))
        R = w / 2 + 1.9
        corners = [(-R, R), (R, R), (R, -R), (-R, -R)]                                    # clockwise from above
        j = 0
        for a, b in zip(corners, corners[1:] + corners[:1]):
            a, b = np.array(a), np.array(b)
            for i in range(3):
                if not (j == 4):                                                          # the gate, on the house side
                    k.bike_rack(a + (b - a) * i / 3, a + (b - a) * (i + 1) / 3, "BrandScrim" if j % 2 == 0 else "Skirt")
                j += 1
        q = w / 2 + 0.35                                                                  # a black skirt round the tower's foot
        pleated(deck, [(cx - q, cy + q), (cx + q, cy + q), (cx + q, cy - q), (cx - q, cy - q)], 0.0, 1.2, pleat=0.2, closed=True)


def structure_kills(kills, G, deck_els):
    """Seat indexes (per section) inside the deck, the steel footprints and along raker lines."""
    P = G.P
    hit = np.zeros(len(P), bool)
    for e in deck_els:
        if e["shape"] == "rect":
            hit |= (np.abs(P[:, 0] - e["x"]) < e["w"] / 2 + 0.6) & (np.abs(P[:, 1] - e["y"]) < e["d"] / 2 + 0.6) & (P[:, 2] < e["z"] + 1.0)
        else:
            hit |= (np.hypot(P[:, 0] - e["x"], P[:, 1] - e["y"]) < e["r"] + 0.6) & (P[:, 2] < e["z"] + 1.0)
    for k in kills:
        if k[0] == "box":
            x0, x1, y0, y1 = k[1]
            hit |= (P[:, 0] > x0) & (P[:, 0] < x1) & (P[:, 1] > min(y0, y1)) & (P[:, 1] < max(y0, y1))
        else:
            (ax, ay), (bx, by), r = k[1], k[2], k[3]
            a, b = np.array([ax, ay]), np.array([bx, by])
            d = b - a
            t = np.clip(((P[:, :2] - a) @ d) / max(d @ d, 1e-9), 0, 1)
            near = np.linalg.norm(P[:, :2] - (a + t[:, None] * d), axis=1) < r
            hit |= near
    out = {}
    for i in np.where(hit)[0]:
        sec, k = G.where[i]
        out.setdefault(sec, []).append(int(k))
    return out, int(hit.sum())


def main() -> None:
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(REPO / "content/stages/stadium/stadium_horizon.json"))
    ap.add_argument("--out", default=str(REPO / "unreal/SourceArt/Production"))
    a = ap.parse_args()
    kit = json.load(open(a.kit))
    seats = json.load(open(REPO / "unreal/SourceArt/Venues/Stadium_Main/seats.json"))
    out = Path(a.out) / kit["stageKit"]
    out.mkdir(parents=True, exist_ok=True)
    steel, pa, deck, kills, G = build(kit, seats)
    sk, n = structure_kills(kills, G, [e for e in kit["elements"] if e["kind"] in ("deck", "led_surface")])
    manifest = {"stageKit": kit["stageKit"], "units": "metres, floor frame (z 0 = floor top)", "parts": [],
                "structureKills": {"note": "seats.json indexes per section that the stage and steel stand on; not placed",
                                   "count": n, "seats": sk}}
    # black ground cover where seats come out for the steel (the rest of the killed seats are draped already)
    floor = json.load(open(Path(a.kit).with_suffix(".floor.json")))
    pk = floor["productionKills"]["seats"]
    cover = {"sections": []}
    for sec in seats["sections"]:
        old = set(pk.get(sec["id"], []))
        ks = [sec["seats"][k] for k in sk.get(sec["id"], []) if sec["seats"][k][5] < 2 and k not in old]
        if ks:
            cover["sections"].append({"id": sec["id"], "seats": [s[:5] + [2] for s in ks]})
    cover_mesh = drape(cover, {}, lift=-TREAD_BELOW_SEAT + 0.08)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for name, mesh in (("SM_Prod_Steel", steel), ("SM_Prod_PA", pa), ("SM_Prod_Deck", deck), ("SM_Prod_StructureDrape", cover_mesh)):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        f = out / f"{name}.fbx"
        if not mesh.v:   # every seat under the steel is draped by the floor plan already (a 180-degree sell)
            f.unlink(missing_ok=True)
            print(f"{name}: nothing to cover")
            continue
        ob, tris = to_blender(name, mesh)
        for o in bpy.data.objects:
            o.select_set(o == ob)
        bpy.ops.export_scene.fbx(filepath=str(f), use_selection=True, apply_unit_scale=True, axis_forward="-Y", axis_up="Z",
                                 mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False)
        V = mesh.arrays()[0]
        manifest["parts"].append({"file": f.name, "frame": "venue" if "Drape" in name else "floor", "tris": int(tris), "slots": [m.name for m in ob.data.materials],
                                  "bbox_m": [[round(float(v), 2) for v in V.min(0)], [round(float(v), 2) for v in V.max(0)]]})
        print(f"{name}: {tris:,} tris")
    (out / "steel_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(f"structure kills: {n} seats")


if __name__ == "__main__":
    main()
