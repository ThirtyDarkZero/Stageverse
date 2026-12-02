"""Lighting and haze for an end-stage stadium show, at real counts and real positions on the steel (step 4).

A touring rig the way a stadium lighting crew hangs it, all on the structure built in step 3:
  column tops      four beams and four profile spots on the header of every LED column, two strobes at the top
                   of each LED face (the centre beam of each column is a real volumetric light, the "skyline" key)
  upstage floor    a floor package of profile spots and LED washes along the foot of the LED columns
  downstage edge   beams and strobes along the downstage lip, between the lip fills
  runway / B-stage beams on both edges of the runway, strobes between them, a ring of beams round the B-stage
  side light       profile spots on shelves on the inboard face of both IMAG towers
  key front        profile spots on a key bar on each delay tower and on top of the PA wing cantilevers
                   (four of them are real lights that light the deck), follow spots on the delay towers (real)
  blinders         4-lite blinders on the PA wing towers and on top of the IMAG towers, facing the house
  lasers           eight lasers on the column tops and the downstage edge, each a fan of beams over the crowd
  haze             hazers upstage, low-fog machines downstage, and a low-fog layer on the decks
  house            amber aisle step lights at the end of every row (from the seat map); the house is at show level

Writes, to unreal/SourceArt/Production/<kit>/:
  fixture parts, each in its own frame (metres, +X = where the light points, origin at the tilt pivot for moving
  heads, at the mounting foot otherwise): SM_Prod_Fx_{Spot,Beam,Wash}_{Base,Yoke,Head}, SM_Prod_Fx_Strobe,
  SM_Prod_Fx_Blinder, SM_Prod_Fx_Laser, SM_Prod_Fx_Aisle; SM_Prod_BeamCone (unit beam: 1 m long, radius 1 m at
  the far end, smooth normals, UV0.x = distance along the beam 0..1)
  SM_Prod_LightRigging   shelves, key bars, hazers and low-fog machines (floor frame)
  SM_Prod_LowFog         three soft layers of low fog over the decks (floor frame, UV0 = metres, UV1.x = edge fade)
  lights_manifest.json   every fixture (type, group, position, aim, beam, DMX patch), the groups (colour, level,
                         movement), the real lights, and the aisle lights (in the seat map's Unreal frame)
  lighting_patch.csv     the DMX patch sheet a lighting crew would work from
Run with Blender's Python module (bpy 5.0.1):
    bpyenv/bin/python -I pipeline/production/build_light_assets.py --kit content/stages/stadium/stadium_horizon.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_floor_assets import M, Mesh, to_blender  # noqa: E402
from build_bowl_assets import TREAD_BELOW_SEAT  # noqa: E402
from build_steel_assets import T12, T20, T30, truss  # noqa: E402

REPO = Path(__file__).resolve().parents[2]

ICE = (0.66, 0.91, 1.0)
RED = (1.0, 0.12, 0.18)
PAPER = (0.95, 0.93, 0.91)
WARM = (1.0, 0.93, 0.84)
AMBER = (1.0, 0.55, 0.22)
WHITE = (1.0, 1.0, 1.0)

# fixture types: tilt-pivot height above the mounting foot (moving heads), beam half-angle, DMX footprint
TYPES = {
    "spot":    {"name": "Profile spot (moving head)", "pivot": 0.63, "half": 2.5, "channels": 42},
    "beam":    {"name": "Beam (moving head)", "pivot": 0.41, "half": 1.0, "channels": 24},
    "wash":    {"name": "LED wash (moving head)", "pivot": 0.48, "half": 9.0, "channels": 46},
    "strobe":  {"name": "LED strobe bar", "pivot": 0.0, "half": 0.0, "channels": 16},
    "blinder": {"name": "4-lite blinder", "pivot": 0.0, "half": 0.0, "channels": 4},
    "laser":   {"name": "Laser (DMX controlled)", "pivot": 0.0, "half": 0.06, "channels": 20},
    "follow":  {"name": "Follow spot (operated)", "pivot": 0.0, "half": 1.5, "channels": 0},
}
# groups: what the desk calls them, colour, lens level, beam level in haze, pan sweep (degrees, bars per cycle),
# strobe (flashes per beat, 0 = steady). Levels are for the night exposure in night_look.py (bias 10).
GROUPS = {
    "col_beams":    {"cue": "column_tops", "color": ICE, "lens": 6.0, "beam": 0.10, "sweep": 22.0, "bars": 4, "strobe": 0},
    "col_key":      {"cue": "column_tops", "color": ICE, "lens": 6.0, "beam": 0.0, "sweep": 0.0, "bars": 4, "strobe": 0},
    "col_spots":    {"cue": "column_tops", "color": PAPER, "lens": 4.0, "beam": 0.03, "sweep": 12.0, "bars": 8, "strobe": 0},
    "floor_spots":  {"cue": "upstage_floor", "color": RED, "lens": 4.0, "beam": 0.06, "sweep": 15.0, "bars": 8, "strobe": 0},
    "floor_washes": {"cue": "upstage_floor", "color": RED, "lens": 3.0, "beam": 0.035, "sweep": 0.0, "bars": 8, "strobe": 0},
    "edge_beams":   {"cue": "downstage_edge", "color": ICE, "lens": 6.0, "beam": 0.10, "sweep": 20.0, "bars": 2, "strobe": 0},
    "runway_beams": {"cue": "runway_edges", "color": ICE, "lens": 6.0, "beam": 0.08, "sweep": 4.0, "bars": 8, "strobe": 0},
    "bstage_beams": {"cue": "runway_edges", "color": PAPER, "lens": 6.0, "beam": 0.08, "sweep": 10.0, "bars": 8, "strobe": 0},
    "side_spots":   {"cue": "side_light", "color": PAPER, "lens": 3.0, "beam": 0.025, "sweep": 0.0, "bars": 8, "strobe": 0},
    "key_front":    {"cue": "key_front", "color": WARM, "lens": 3.0, "beam": 0.012, "sweep": 0.0, "bars": 8, "strobe": 0},
    "follow":       {"cue": "follow_spots", "color": WARM, "lens": 3.0, "beam": 0.02, "sweep": 0.0, "bars": 8, "strobe": 0},
    "blinders":     {"cue": "stadium_blinders", "color": AMBER, "lens": 1.2, "beam": 0.0, "sweep": 0.0, "bars": 8, "strobe": 0},
    "strobes":      {"cue": "strobes", "color": WHITE, "lens": 6.0, "beam": 0.0, "sweep": 0.0, "bars": 8, "strobe": 0.25},
    "lasers":       {"cue": "lasers", "color": ICE, "lens": 8.0, "beam": 0.15, "sweep": 28.0, "bars": 1, "strobe": 0},
    "aisle":        {"cue": "house", "color": AMBER, "lens": 0.25, "beam": 0.0, "sweep": 0.0, "bars": 8, "strobe": 0},
}


# ---------------- primitives ----------------
def ring_pts(r, seg, ax):
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    return np.c_[np.zeros(seg), r * np.cos(a), r * np.sin(a)] if ax == "x" else np.c_[r * np.cos(a), np.zeros(seg), r * np.sin(a)]


def frustum_x(m, x0, x1, r0, r1, mat, c=(0, 0), seg=16, caps=True, cap_mat=None):
    """Cylinder / cone section along +X from x0 (radius r0) to x1 (radius r1), centred on (y, z) = c."""
    cy, cz = c
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    v0 = np.c_[np.full(seg, x0), cy + r0 * np.cos(a), cz + r0 * np.sin(a)]
    v1 = np.c_[np.full(seg, x1), cy + r1 * np.cos(a), cz + r1 * np.sin(a)]
    f = []
    for i in range(seg):
        j = (i + 1) % seg
        f += [[i, j, seg + j], [i, seg + j, seg + i]]
    m.add(np.r_[v0, v1], f, mat)
    if caps:
        disc_x(m, x0, r0, cap_mat or mat, c, seg, back=True)
        disc_x(m, x1, r1, cap_mat or mat, c, seg)


def disc_x(m, x, r, mat, c=(0, 0), seg=16, back=False):
    cy, cz = c
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    v = np.r_[np.c_[np.full(seg, x), cy + r * np.cos(a), cz + r * np.sin(a)], [[x, cy, cz]]]
    f = [[seg, i, (i + 1) % seg] if not back else [seg, (i + 1) % seg, i] for i in range(seg)]
    m.add(v, f, mat)


def cyl_y(m, c, r, half, mat, seg=12):
    """Short cylinder along Y (trunnion caps on a yoke)."""
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    x, y, z = c
    v = np.r_[np.c_[x + r * np.cos(a), np.full(seg, y - half), z + r * np.sin(a)],
              np.c_[x + r * np.cos(a), np.full(seg, y + half), z + r * np.sin(a)], [[x, y - half, z], [x, y + half, z]]]
    f = []
    for i in range(seg):
        j = (i + 1) % seg
        f += [[i, seg + j, j], [i, seg + i, seg + j], [2 * seg, j, i], [2 * seg + 1, seg + i, seg + j]]
    m.add(v, f, mat)


# ---------------- fixtures (own frame) ----------------
def moving_head(kind):
    """(base, yoke, head) meshes. Base: origin at the foot. Yoke and head: origin at the tilt pivot, head along +X."""
    base, yoke, head = Mesh(), Mesh(), Mesh()
    if kind == "spot":
        bw, bd, bh, piv, arm_y, arm = 0.52, 0.40, 0.17, 0.63, 0.29, (0.16, 0.06)
    elif kind == "beam":
        bw, bd, bh, piv, arm_y, arm = 0.36, 0.30, 0.13, 0.41, 0.17, (0.12, 0.04)
    else:
        bw, bd, bh, piv, arm_y, arm = 0.40, 0.34, 0.14, 0.48, 0.25, (0.14, 0.05)
    base.box((0, 0, bh / 2), (bw, bd, bh), "Fixture")
    base.box((0, 0, 0.005), (bw * 0.9, bd * 0.9, 0.01), "Fixture")                      # rubber feet / omega plate
    for s in (-1, 1):
        base.box((0, s * (bd / 2 + 0.012), bh * 0.6), (bw * 0.45, 0.024, 0.03), "Fixture")  # carry handles
    base.box((bw / 2 + 0.003, 0, bh * 0.55), (0.006, bd * 0.35, bh * 0.35), "Lens")     # menu display (glows)
    z0 = bh - piv
    yoke.cyl((0, 0, z0), bw * 0.38, 0.05, "Fixture")                                     # pan bearing
    for s in (-1, 1):
        zc = (z0 + 0.05 + arm[0] * 0.5) / 2
        yoke.box((0, s * arm_y, zc), (arm[0], arm[1], (arm[0] * 0.5) - (z0 + 0.05)), "Fixture")
        cyl_y(yoke, (0, s * arm_y, 0), arm[0] * 0.5, arm[1] * 0.55, "Fixture")
    yoke.box((0, 0, z0 + 0.06), (arm[0], 2 * arm_y + arm[1], 0.04), "Fixture")          # yoke crossbar
    if kind == "spot":
        frustum_x(head, -0.30, 0.12, 0.21, 0.21, "Fixture")
        frustum_x(head, 0.12, 0.40, 0.19, 0.17, "Fixture", caps=False)
        disc_x(head, 0.40, 0.17, "Fixture")
        disc_x(head, 0.402, 0.15, "Lens")
        for k in range(5):                                                               # cooling fins
            head.box((-0.25 + k * 0.08, 0, 0.215), (0.02, 0.30, 0.02), "Fixture")
    elif kind == "beam":
        frustum_x(head, -0.16, 0.10, 0.125, 0.125, "Fixture")
        frustum_x(head, 0.10, 0.22, 0.12, 0.09, "Fixture", caps=False)
        disc_x(head, 0.22, 0.09, "Fixture")
        disc_x(head, 0.222, 0.075, "Lens")
    else:
        frustum_x(head, -0.12, 0.13, 0.21, 0.21, "Fixture")
        for i in range(-2, 3):                                                           # 19 LED lenses, hex pack
            for j in range(-2, 3):
                y = 0.075 * (j + 0.5 * (i % 2))
                z = 0.075 * 0.866 * i
                if math.hypot(y, z) < 0.17:
                    disc_x(head, 0.133, 0.031, "Lens", (y, z), 10)
    return base, yoke, head


def strobe_bar():
    m = Mesh()
    m.box((0, 0, 0.03), (0.08, 0.5, 0.06), "Fixture")          # mounting bracket
    m.box((0, 0, 0.13), (0.16, 1.0, 0.14), "Fixture")          # housing
    m.box((0.081, 0, 0.13), (0.004, 0.94, 0.10), "Lens")       # LED face
    return m


def blinder():
    m = Mesh()
    m.box((0, 0, 0.02), (0.18, 0.40, 0.04), "Fixture")         # stand / clamp plate
    m.box((0, 0, 0.33), (0.22, 0.58, 0.58), "Fixture")
    for y in (-0.14, 0.14):
        for z in (0.19, 0.47):
            disc_x(m, 0.111, 0.125, "Fixture", (y, z), 14)
            disc_x(m, 0.113, 0.10, "Lens", (y, z), 14)
    return m


def laser():
    m = Mesh()
    m.box((0, 0, 0.10), (0.45, 0.30, 0.20), "Fixture")
    m.box((0.226, 0, 0.12), (0.004, 0.08, 0.05), "Lens")
    return m


LASER_APERTURE = (0.23, 0.0, 0.12)


def aisle_light():
    m = Mesh()
    m.box((0, 0, 0.035), (0.03, 0.14, 0.07), "Fixture")
    m.box((0.016, 0, 0.035), (0.002, 0.11, 0.04), "Lens")
    return m


def beam_cone(seg=20):
    """Unit beam along +X: radius 0.02 at the lens to 1 at x = 1. Open ends. UV0 = (x, around)."""
    xs = [0.0, 0.03, 0.1, 0.25, 0.5, 0.75, 1.0]
    V, U, F = [], [], []
    for k, x in enumerate(xs):
        r = 0.02 + 0.98 * x
        for i in range(seg + 1):
            a = 2 * math.pi * i / seg
            V.append((x, r * math.cos(a), r * math.sin(a)))
            U.append((x, i / seg))
    for k in range(len(xs) - 1):
        for i in range(seg):
            a, b = k * (seg + 1) + i, k * (seg + 1) + i + 1
            c, d = a + seg + 1, b + seg + 1
            F += [[a, b, d], [a, d, c]]
    return np.array(V), np.array(U), np.array(F)


# ---------------- placement ----------------
def aim(p, t):
    d = np.asarray(t, float) - np.asarray(p, float)
    return math.degrees(math.atan2(d[1], d[0])), math.degrees(math.atan2(d[2], math.hypot(d[0], d[1])))


def dir_of(yaw, tilt):
    y, t = math.radians(yaw), math.radians(tilt)
    return np.array([math.cos(t) * math.cos(y), math.cos(t) * math.sin(y), math.sin(t)])


class Rig:
    def __init__(self):
        self.fx = []

    def add(self, typ, group, pos, yaw, tilt, beam_len=None, real=None, half=None, where=""):
        f = {"id": f"{group}_{sum(1 for x in self.fx if x['group'] == group) + 1:02d}", "type": typ, "group": group,
             "pos": [round(float(v), 3) for v in pos], "yaw": round(float(yaw), 2), "tilt": round(float(tilt), 2),
             "where": where}
        if beam_len and GROUPS[group]["beam"] > 0:
            f["beam"] = {"len": float(beam_len), "half": float(half if half is not None else TYPES[typ]["half"])}
        if real:
            f["real"] = real
        self.fx.append(f)
        return f

    def head(self, typ, group, foot, target, beam_len, **kw):
        piv = np.asarray(foot, float) + [0, 0, TYPES[typ]["pivot"]]
        yaw, tilt = aim(piv, target)
        return self.add(typ, group, foot, yaw, tilt, beam_len, **kw)


def build(kit):
    els = {e["id"]: e for e in kit["elements"]}
    dm = els["deck_main"]
    front = dm["x"] + dm["w"] / 2                     # downstage edge (-54)
    up = dm["x"] - dm["w"] / 2                        # upstage edge (-72)
    centre = np.array([dm["x"] + 3.0, 0.0, dm["z"] + 1.5])
    rig, dress = Rig(), Mesh()
    lasers_on = {"column_1", "column_2", "column_4", "column_6", "column_8", "column_9"}

    # ---- column tops ----
    for e in kit["elements"]:
        if e["kind"] != "led_surface" or e["id"].startswith("imag"):
            continue
        face_x = e["x"] + e["w"] / 2
        bx = face_x - 0.14 - T20 / 2
        y0, y1 = e["y"] - e["d"] / 2 + 0.45, e["y"] + e["d"] / 2 - 0.45
        top = e["z"] + e["h"] + 0.5 + 0.01
        n = 8
        for i in range(n):
            y = y0 + (y1 - y0) * i / (n - 1)
            foot = (bx, y, top)
            spread = (y / 40.0)                       # fan out from the centre line
            if i in (0, 2, 5, 7):                     # profile spots: out over the house
                tgt = (-10.0 + 12.0 * (i % 3), y * 1.6 + (6 if i < 4 else -6), 0.0)   # down onto the field crowd
                rig.head("spot", "col_spots", foot, tgt, 75.0, where=e["id"])
            elif i == 3:                              # the column's key beam: a real volumetric light, straight up
                rig.head("beam", "col_key", foot, (bx + 12.0, y * 1.25, top + 60.0), 70.0, where=e["id"],
                         real={"cd": 600000.0, "cone": 1.2, "haze": 4.0, "shadows": False})
            else:                                     # beams: a fan up and out over the crowd
                lean = 30.0 if i in (1, 6) else 14.0
                tgt = (bx + lean, y + spread * 40.0 + (-6 if i == 1 else 6 if i == 6 else 0), top + 55.0)
                rig.head("beam", "col_beams", foot, tgt, 70.0, where=e["id"])
        zt = e["z"] + e["h"]
        for dy in (-e["d"] / 4, e["d"] / 4):          # strobes on the top edge of the LED face
            rig.add("strobe", "strobes", (face_x + 0.12, e["y"] + dy, zt + 0.02), 0.0, -8.0, where=e["id"])
        if e["id"] in lasers_on:                      # lasers on the header, at the back so they clear the heads
            pos = (bx - 0.05, e["y"], top)
            f = rig.add("laser", "lasers", pos, 0.0, 6.0, where=e["id"])
            f["fan"] = {"count": 10, "spread": 54.0, "len": 160.0}

    # ---- upstage floor package (along the foot of the columns, on the deck) ----
    ys = np.linspace(-28.8, 28.8, 32)
    for k, y in enumerate(ys):
        foot = (up + 2.8, y, dm["z"])
        if k % 2 == 0:
            rig.head("spot", "floor_spots", foot, (40.0, y * 3.0, 40.0), 90.0, where="upstage floor")
        else:
            rig.head("wash", "floor_washes", foot, (up + 6.0, y * 1.1, dm["z"] + 40.0), 30.0, where="upstage floor")

    # ---- downstage edge: beams between the lip fills, strobes just upstage of them ----
    for yy in (3.0, 8.0, 14.0, 20.0, 26.0):
        for s in (1, -1):
            foot = (front - 0.45, s * yy, dm["z"])
            rig.head("beam", "edge_beams", foot, (front + 70.0, -s * yy * 2.2, 45.0), 80.0, where="downstage edge")
    for yy in (1.0, 6.5, 12.5, 18.5, 24.5, 28.0):
        for s in (1, -1):
            rig.add("strobe", "strobes", (front - 1.2, s * yy, dm["z"]), 0.0, 10.0, where="downstage edge")
    for s in (1, -1):
        # tilted so the fan stays more than 3 m above the floor crowd's heads (laser safety)
        f = rig.add("laser", "lasers", (front - 0.6, s * 28.8, dm["z"]), -s * 4.0, 9.0, where="downstage edge")
        f["fan"] = {"count": 10, "spread": 40.0, "len": 160.0}

    # ---- runway: beams on both edges, strobes between them; B-stage ring ----
    rw = els["runway"]
    for k in range(12):
        x = -50.0 + 4.0 * k
        for s in (1, -1):
            foot = (x, s * (rw["d"] / 2 - 0.25), rw["z"])
            rig.head("beam", "runway_beams", foot, (x + 3.0, s * 6.0, rw["z"] + 50.0), 60.0, where="runway")
    for x in (-44.0, -32.0, -20.0, -8.0):
        for s in (1, -1):
            rig.add("strobe", "strobes", (x, s * (rw["d"] / 2 - 0.15), rw["z"]), s * 90.0, 60.0, where="runway")
    bs = els["bstage"]
    for k in range(8):
        a = math.radians(22.5 + 45.0 * k)
        p = (bs["x"] + (bs["r"] - 0.6) * math.cos(a), bs["y"] + (bs["r"] - 0.6) * math.sin(a), bs["z"])
        tgt = (p[0] + 14.0 * math.cos(a), p[1] + 14.0 * math.sin(a), bs["z"] + 50.0)
        rig.head("beam", "bstage_beams", p, tgt, 60.0, where="B-stage")

    # ---- side light: shelves on the inboard face of both IMAG towers ----
    for e in (els["imag_sl"], els["imag_sr"]):
        sgn = 1 if e["y"] > 0 else -1
        face_x = e["x"] + e["w"] / 2
        bx = face_x - 0.14 - T30 / 2 - 0.1
        inb = e["y"] - sgn * (e["d"] / 2 - 0.45)        # inboard leg line
        sx = bx - 1.2
        for z in (9.5, 13.0, 16.5, 20.0, 23.5, 27.0):
            dress.box((sx, inb - sgn * 0.75, z - 0.04), (1.0, 1.1, 0.08), "SteelBlack")        # shelf
            dress.beam((sx, inb - sgn * 0.2, z - 0.08), (sx, inb - sgn * 1.25, z - 0.5), 0.05, "SteelBlack")  # brace
            foot = (sx, inb - sgn * 0.75, z)
            tgt = (centre[0] + (z - 18.0) * 0.4, -sgn * 6.0 + (z - 18.0) * 0.5 * sgn, dm["z"] + 1.2)
            rig.head("spot", "side_spots", foot, tgt, 60.0, where=e["id"])
        # blinders and strobes on top of the tower header, facing the house
        top = e["z"] + e["h"] + 1.0
        for k, y in enumerate(np.linspace(e["y"] - e["d"] / 2 + 0.8, e["y"] + e["d"] / 2 - 0.8, 10)):
            if k in (0, 2, 4, 5, 7, 9):
                rig.add("blinder", "blinders", (bx, y, top), 0.0, -6.0, where=e["id"])
            else:
                rig.add("strobe", "strobes", (bx + 0.05, y, top), 0.0, -4.0, where=e["id"])

    # ---- PA wings: key front on the cantilevers, blinders on the front legs ----
    half = dm["d"] / 2
    key_targets = [(centre[0], 0.0, 4.0), (front - 1.5, 0.0, 3.5), (front - 1.5, 10.0, 3.5), (front - 1.5, -10.0, 3.5),
                   (-27.0, 0.0, 3.0), (centre[0], 14.0, 4.0), (centre[0], -14.0, 4.0), (8.0, 0.0, 3.0)]
    kt = 0
    for sgn in (1, -1):
        for ly in (sgn * (half + 0.6), sgn * (half + 6.6)):
            for x in (front - 2.4, front - 4.0):
                foot = (x, ly, 25.0 + 0.01)
                rig.head("spot", "key_front", foot, key_targets[kt % len(key_targets)], 80.0, where="PA wing")
                kt += 1
            for z in (8.0, 11.0, 14.0):
                rig.add("blinder", "blinders", (front - 4.5 + T30 / 2 + 0.14, ly, z), 0.0, -4.0, where="PA wing")

    # ---- delay towers: key bar (two of them real key lights), follow spots ----
    for e in kit["elements"]:
        if e["kind"] != "truss":
            continue
        cx, cy, w, d, h = e["x"], e["y"], e["w"], e["d"], e["h"]
        bar_x, bar_z = cx - w / 2 - 0.35, h + 2.2
        for yy in (cy - d / 2 - 0.2, cy + d / 2 + 0.2):
            dress.beam((bar_x, yy, h + 0.1), (bar_x, yy, bar_z - T20 / 2), 0.08, "SteelBlack")      # posts
        truss(dress, (bar_x, cy - d / 2 - 0.5, bar_z - T20 / 2), (bar_x, cy + d / 2 + 0.5, bar_z - T20 / 2), T20, "Aluminium")
        for k, yy in enumerate(np.linspace(cy - d / 2 - 0.2, cy + d / 2 + 0.2, 6)):
            foot = (bar_x, yy, bar_z + 0.01)
            tgt = key_targets[(k + (0 if cy > 0 else 3)) % len(key_targets)]
            real = None
            if k in (1, 4):                              # these light the deck for real
                tgt = (centre[0] - 1.0, (6.0 if k == 1 else -6.0) * (1 if cy > 0 else -1), dm["z"] + 1.0)
                real = {"cd": 6000.0, "cone": 10.0, "haze": 0.15, "shadows": False}
            rig.head("spot", "key_front", foot, tgt, 100.0, real=real, where=e["id"])
        stage = np.array([dm["x"], 0.0, dm["z"] + 1.5])
        for dy in (-0.7, 0.7):                           # the follow-spot bodies modelled in step 3
            p = np.array([cx - 0.5, cy + dy, h + 0.1 + 1.1])
            yaw, tilt = aim(p, stage)
            rig.add("follow", "follow", p, yaw, tilt, beam_len=float(np.linalg.norm(stage - p)) + 2.0,
                    real={"cd": 8000.0, "cone": 1.8, "haze": 0.3, "shadows": True}, where=e["id"])

    # ---- haze: hazers upstage, low-fog machines downstage ----
    for s in (1, -1):
        for (x, kind) in ((up + 6.0, "hazer"), (front - 3.0, "lowfog")):
            y = s * (half - 0.8)
            if kind == "hazer":
                dress.box((x, y, dm["z"] + 0.2), (0.62, 0.36, 0.40), "Fixture")
                dress.box((x + 0.315, y, dm["z"] + 0.24), (0.01, 0.26, 0.26), "PAGrille")
            else:
                dress.box((x, y, dm["z"] + 0.24), (0.72, 0.42, 0.48), "Fixture")
                frustum_x(dress, x + 0.36, x + 0.9, 0.07, 0.09, "Fixture", c=(y, dm["z"] + 0.12), seg=10)
    return rig, dress


def low_fog(kit):
    """Three soft layers of low fog lying on the decks (floor frame). UV0 = metres, UV1.x = fade toward the edges."""
    els = {e["id"]: e for e in kit["elements"]}
    V, U0, U1, F = [], [], [], []

    def grid(x0, x1, y0, y1, z, inside):
        nx, ny = max(2, int((x1 - x0) / 1.0) + 1), max(2, int((y1 - y0) / 1.0) + 1)
        base = len(V)
        for j in range(ny):
            for i in range(nx):
                x, y = x0 + (x1 - x0) * i / (nx - 1), y0 + (y1 - y0) * j / (ny - 1)
                V.append((x, y, z))
                U0.append((x, y))
                U1.append((float(np.clip(inside(x, y) / 2.5, 0, 1)), z))
        for j in range(ny - 1):
            for i in range(nx - 1):
                a = base + j * nx + i
                F.extend([[a, a + 1, a + nx + 1], [a, a + nx + 1, a + nx]])

    for e in (els["deck_main"], els["runway"]):
        x0, x1 = e["x"] - e["w"] / 2, e["x"] + e["w"] / 2
        y0, y1 = e["y"] - e["d"] / 2, e["y"] + e["d"] / 2
        for lift in (0.06, 0.22, 0.42):
            grid(x0, x1, y0, y1, e["z"] + lift,
                 lambda x, y, x0=x0, x1=x1, y0=y0, y1=y1: min(x - x0, x1 - x, y - y0, y1 - y))
    b = els["bstage"]
    for lift in (0.06, 0.22, 0.42):
        grid(b["x"] - b["r"], b["x"] + b["r"], b["y"] - b["r"], b["y"] + b["r"], b["z"] + lift,
             lambda x, y, b=b: b["r"] - math.hypot(x - b["x"], y - b["y"]))
    return np.array(V), np.array(U0), np.array(U1), np.array(F)


def aisle_lights(seats, killed):
    """Amber step lights at both ends of every row and at every aisle gap inside a row, in the seat map's Unreal
    frame (cm, Y as in seats.json): [x, y, z, yaw]. Seats the steel stands on get none."""
    out = []
    for sec in seats["sections"]:
        out_k = killed.get(sec["id"], set())
        rows = {}
        for k, s in enumerate(sec["seats"]):
            rows.setdefault(s[4], []).append((k, s))
        for row in rows.values():
            yaw = math.radians(np.median([s[3] for _, s in row]))
            fwd = np.array([math.cos(yaw), math.sin(yaw)])
            along = np.array([-fwd[1], fwd[0]])
            P = np.array([[s[0], s[1]] for _, s in row])
            t = P @ along
            order = np.argsort(t)
            ends = [(order[0], -1.0), (order[-1], 1.0)]           # (seat, which side of it the aisle is on)
            for a, b in zip(order, order[1:]):
                if t[b] - t[a] > 100.0:                          # an aisle inside the row
                    ends += [(a, 1.0), (b, -1.0)]
            for i, side in ends:
                k, s = row[i]
                if k in out_k:
                    continue
                p = np.array([s[0], s[1]]) + along * side * 32.0 + fwd * 30.0
                out.append([round(float(p[0]), 1), round(float(p[1]), 1), round(s[2] - TREAD_BELOW_SEAT * 100.0, 1),
                            round(float(s[3]), 1)])
    if not out:
        return out
    from scipy.spatial import cKDTree
    A = np.array(out)
    keep = np.ones(len(A), bool)
    for i, j in sorted(cKDTree(A[:, :3]).query_pairs(60.0)):
        if keep[i] and keep[j]:
            keep[j] = False
    return A[keep].tolist()


HOUSE_CD = 40000.0      # per bowl flood (2026-12-02: Rob wants the house well lit; 24 x 8000 cd read too dark)
FIELD_CD = 30000.0      # per floor flood


def house_lights(seats, n=48):
    """The building's house lights, like a stadium's roof-ring LED sports lighting: a ring of floods under the roof
    edge, one per slice of the bowl, each aimed at the middle of the seats in its slice so every section is lit at
    walk-in and after the show, plus a ring of floods washing the floor. Seat-map frame (Unreal cm, venue actor),
    like the aisle lights. Returns [{id, pos [x, y, z], aim [x, y, z], cone, cd}]."""
    A = np.array([s[:3] for sec in seats["sections"] for s in sec["seats"]], float)
    c = np.median(A[:, :2], 0)
    ang = np.arctan2(A[:, 1] - c[1], A[:, 0] - c[0])
    r = np.hypot(A[:, 0] - c[0], A[:, 1] - c[1])
    top = float(A[:, 2].max())
    out = []
    for k in range(n):
        a0 = -math.pi + 2 * math.pi * k / n
        m = (ang >= a0) & (ang < a0 + 2 * math.pi / n)
        if not m.any():
            continue
        B, rb = A[m], r[m]
        mid = a0 + math.pi / n
        u = np.array([math.cos(mid), math.sin(mid)])
        rl = float(np.percentile(rb, 2)) * 0.85                 # just inside the front row, under the roof edge
        pos = [c[0] + u[0] * rl, c[1] + u[1] * rl, top + 900.0]
        aim = [float(np.median(B[:, 0])), float(np.median(B[:, 1])), float(np.median(B[:, 2]))]
        # cone wide enough to reach the slice's front row, back row and both edges
        d = np.array(aim) - np.array(pos)
        d /= np.linalg.norm(d)
        P = B[np.random.default_rng(k).choice(len(B), min(len(B), 400), replace=False)] - np.array(pos)
        cos = (P @ d) / np.linalg.norm(P, axis=1)
        cone = float(np.degrees(np.arccos(np.clip(np.percentile(cos, 3), -1, 1)))) + 4.0
        out.append({"id": f"HouseLight_{k + 1:02d}", "pos": [round(v, 1) for v in pos], "aim": [round(v, 1) for v in aim],
                    "cone": round(min(cone, 80.0), 1), "cd": HOUSE_CD, "color": [1.0, 0.92, 0.82],
                    "seats": int(m.sum())})
    # the floor: 12 floods from the same ring, each washing its part of the field (z 0 = field level)
    rf = float(np.percentile(r, 2)) * 0.85
    for k in range(12):
        a = -math.pi + 2 * math.pi * (k + 0.5) / 12
        pos = [c[0] + math.cos(a) * rf, c[1] + math.sin(a) * rf, top + 900.0]
        aim = [c[0] + math.cos(a) * rf * 0.25, c[1] + math.sin(a) * rf * 0.2, 0.0]
        out.append({"id": f"HouseLight_F{k + 1:02d}", "pos": [round(v, 1) for v in pos],
                    "aim": [round(v, 1) for v in aim], "cone": 38.0, "cd": FIELD_CD, "color": [1.0, 0.95, 0.88],
                    "seats": 0})
    return out


def patch(fx):
    """Universe / address for every fixture, in group order, never splitting a fixture across universes."""
    uni, addr = 1, 1
    last = None
    order = list(GROUPS)
    for f in sorted(fx, key=lambda f: order.index(f["group"])):
        ch = TYPES[f["type"]]["channels"]
        if not ch:
            continue
        if last is not None and f["group"] != last:   # each group starts on a fresh universe, like a real patch
            uni, addr = (uni + 1, 1) if addr > 1 else (uni, addr)
        if addr + ch - 1 > 512:
            uni, addr = uni + 1, 1
        f["dmx"] = {"universe": uni, "address": addr, "channels": ch}
        addr += ch
        last = f["group"]
    return uni


# ---------------- export ----------------
def export(bpy, ob, path):
    for o in bpy.data.objects:
        o.select_set(o == ob)
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, axis_forward="-Y", axis_up="Z",
                             mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False)


def uv_mesh(bpy, name, V, F, uvs, slot, smooth):
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(len(F) * 3)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", (np.arange(len(F)) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(F), 3, np.int32))
    me.update(calc_edges=True)
    me.validate()
    me.polygons.foreach_set("use_smooth", np.full(len(F), smooth))
    for k, U in enumerate(uvs):
        lay = me.uv_layers.new(name=f"UV{k}")
        u = U[F.ravel()].copy()
        u[:, 1] = 1.0 - u[:, 1]                       # Unreal's FBX import flips V
        lay.data.foreach_set("uv", u.astype(np.float32).ravel())
    me.materials.append(bpy.data.materials.get(slot) or bpy.data.materials.new(slot))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, len(F)


def main() -> None:
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(REPO / "content/stages/stadium/stadium_horizon.json"))
    ap.add_argument("--out", default=str(REPO / "unreal/SourceArt/Production"))
    a = ap.parse_args()
    kit = json.load(open(a.kit))
    out = Path(a.out) / kit["stageKit"]
    out.mkdir(parents=True, exist_ok=True)
    seats = json.load(open(REPO / "unreal/SourceArt/Venues/Stadium_Main/seats.json"))
    floor = json.load(open(Path(a.kit).with_suffix(".floor.json")))
    # aisle lights run in every section, draped ones included (they are the building's, not the show's); only seats
    # the steel physically stands on lose theirs
    killed = {}
    sm = out / "steel_manifest.json"
    if sm.exists():
        for k, v in json.load(open(sm))["structureKills"]["seats"].items():
            killed.setdefault(k, set()).update(v)

    rig, dress = build(kit)
    universes = patch(rig.fx)
    parts = {}
    for kind in ("spot", "beam", "wash"):
        b, y, h = moving_head(kind)
        cap = kind.capitalize()
        parts.update({f"SM_Prod_Fx_{cap}_Base": b, f"SM_Prod_Fx_{cap}_Yoke": y, f"SM_Prod_Fx_{cap}_Head": h})
    parts.update({"SM_Prod_Fx_Strobe": strobe_bar(), "SM_Prod_Fx_Blinder": blinder(), "SM_Prod_Fx_Laser": laser(),
                  "SM_Prod_Fx_Aisle": aisle_light(), "SM_Prod_LightRigging": dress})
    manifest = {"stageKit": kit["stageKit"], "units": "metres; fixture positions in the floor frame (z 0 = floor top)",
                "types": TYPES, "groups": GROUPS, "laserAperture": LASER_APERTURE, "parts": [], "fixtures": rig.fx}
    bpy.ops.wm.read_factory_settings(use_empty=True)

    def clear():
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)

    for name, mesh in parts.items():
        clear()
        ob, tris = to_blender(name, mesh)
        export(bpy, ob, out / f"{name}.fbx")
        V = mesh.arrays()[0]
        manifest["parts"].append({"file": f"{name}.fbx", "frame": "floor" if name == "SM_Prod_LightRigging" else "own",
                                  "tris": int(tris), "slots": [m.name for m in ob.data.materials],
                                  "bbox_m": [[round(float(v), 3) for v in V.min(0)], [round(float(v), 3) for v in V.max(0)]]})
    clear()
    V, U, F = beam_cone()
    ob, tris = uv_mesh(bpy, "SM_Prod_BeamCone", V, F, [U], "Beam", True)
    export(bpy, ob, out / "SM_Prod_BeamCone.fbx")
    manifest["parts"].append({"file": "SM_Prod_BeamCone.fbx", "frame": "own", "tris": int(tris), "slots": ["Beam"],
                              "bbox_m": [V.min(0).round(3).tolist(), V.max(0).round(3).tolist()]})
    clear()
    V, U0, U1, F = low_fog(kit)
    ob, tris = uv_mesh(bpy, "SM_Prod_LowFog", V, F, [U0, U1], "LowFog", False)
    export(bpy, ob, out / "SM_Prod_LowFog.fbx")
    manifest["parts"].append({"file": "SM_Prod_LowFog.fbx", "frame": "floor", "tris": int(tris), "slots": ["LowFog"],
                              "bbox_m": [V.min(0).round(2).tolist(), V.max(0).round(2).tolist()]})

    aisle = aisle_lights(seats, killed)
    manifest["aisleLights"] = {"frame": "seats.json (Unreal cm, venue actor)", "count": len(aisle), "lights": aisle}
    house = house_lights(seats)
    manifest["houseLights"] = {"frame": "seats.json (Unreal cm, venue actor)", "count": len(house), "lights": house}
    counts = {}
    for f in rig.fx:
        counts[f["type"]] = counts.get(f["type"], 0) + 1
    manifest["counts"] = counts
    manifest["dmxUniverses"] = universes
    manifest["realLights"] = sum(1 for f in rig.fx if "real" in f)
    manifest["beams"] = sum(f["fan"]["count"] if "fan" in f else 1 if "beam" in f else 0 for f in rig.fx)
    (out / "lights_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    with open(out / "lighting_patch.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Fixture", "Type", "Group", "Position", "Universe", "Address", "Channels", "X m", "Y m", "Z m", "Pan deg", "Tilt deg"])
        for f in rig.fx:
            d = f.get("dmx", {})
            w.writerow([f["id"], TYPES[f["type"]]["name"], GROUPS[f["group"]]["cue"], f["where"], d.get("universe", ""),
                        d.get("address", ""), d.get("channels", ""), *f["pos"], f["yaw"], f["tilt"]])
    print("fixtures:", counts, f"real lights {manifest['realLights']}, beams {manifest['beams']}, "
          f"DMX universes {universes}, aisle lights {len(aisle)}, house lights {len(house)}")


if __name__ == "__main__":
    main()
