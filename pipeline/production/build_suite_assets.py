"""Patio suites on the two suite levels behind the 200-level club seats, built to the real venue's layout (Phase 2a).

The purchased model has only a solid facade behind those seats (the "blurred" band). The real building has two
stacked levels of Patio suites there (20-28 guests each: balcony seats, glass front, bar and kitchenette, lounge,
restroom, door off a back corridor). This script:
  - splits each level's balcony into suites about 5.6 m wide along the back row (the seat map's "200 club front"
    tier: two levels, five rows each); the back two rows of each suite are its balcony seats, the front three
    rows stay club seats;
  - cuts the model's facade and slabs out of that zone (a copy of the bowl: SM_Stadium_Main_Bowl_Suites.fbx), so
    the rooms show through the glass;
  - models the suite shells to fit the curve, per level (floor, ceiling with light panels, glass front with a
    sliding door, party walls, balcony dividers and drink rail, back wall and suite door, corridor, fascia):
    SM_Suite_Shell_L4.fbx, SM_Suite_Shell_L5.fbx (venue frame);
  - models the furniture once each, in its own frame (+X = into the room, metres): bar with back bar and fridge,
    buffet with chafing dishes, sofa, lounge chair, coffee table, high-top with stools, wall TV, restroom pod,
    drink-rail stool; placed per suite as instances;
  - writes content/venues/stadium_main/suites.json: every suite (id, level, side, sections, balcony seats,
    guests, view score, price tier) and the furniture placements, and unreal/SourceArt/Venues/Stadium_Main/Suites/
    suites_manifest.json for the Unreal step (unreal/Scripts/build_suites.py).

Frames: venue model metres (field centre origin, Z up; seats.json is Unreal cm with Y flipped: model = (x, -y, z)/100).
Run with Blender's Python module (bpy 5.0.1):
    bpyenv/bin/python -I pipeline/production/build_suite_assets.py [--preview out.png]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_floor_assets as bfa  # noqa: E402
import mesh_cut  # noqa: E402
from build_floor_assets import Mesh  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
OUT = VENUE / "Suites"
INVENTORY = REPO / "content/venues/stadium_main/suites.json"
CIRCULATION = REPO / "content/venues/stadium_main/circulation.json"   # stair towers (pipeline/circulation): their
#                                                                       doors into the corridors, their cuts in the bowl
NEW_SLOTS = ["Carpet", "Tile", "Plaster", "WoodVeneer", "Stone", "Upholstery", "Leather", "BrushedSteel", "GlassClear",
             "Screen", "CeilingLight", "Bottle", "Mirror", "Porcelain", "Concrete", "Fascia",
             # the luxury fit-out (the Obsidian store's black and gold): smoked panels, piano black, black marble,
             # a dark ceiling, gold trim, warm cove light, cream boucle
             "LuxWall", "LuxGloss", "LuxMarble", "LuxCeiling", "Gold", "CoveLight", "Velvet"]
for s in NEW_SLOTS:
    if s not in bfa.M:
        bfa.SLOTS.append(s)
        bfa.M[s] = len(bfa.SLOTS) - 1

SUITE_W = 5.6          # target suite width along the back row (m): ~10 balcony seats a row
GLASS_OUT = 3.6        # glass line behind the back row (the model's facade line)
ROOM_D = 8.0           # room depth behind the glass
CORR_D = 2.6           # back corridor
CEIL = 3.2             # finished ceiling height
RAIL_GAP = 1.3         # opening at one end of each balcony drink rail
AISLE_W = 1.3          # the clear way through each suite, from the glass door to the suite door
LEVELS = ((24.0, 27.5, 4), (28.5, 32.5, 5))   # (seat z lo, hi, real level number)


# ---------------- the suite bays ----------------
def club_seats(seats):
    rows = []
    for sec in seats["sections"]:
        if sec["tier"] != "200 club front":
            continue
        for k, s in enumerate(sec["seats"]):
            yaw = math.radians(-s[3])
            rows.append((s[0] / 100, -s[1] / 100, s[2] / 100, math.cos(yaw), math.sin(yaw), sec["id"], k))
    return rows


def bays(seats):
    """Per level: the back row as a polyline (ordered round the bowl) split into suites. Returns a list of levels:
    {level, floor_z, line [P], out [n], cuts [arc positions], suites [(s0, s1)], rows {seat: (row, arc)}}."""
    allseats = club_seats(seats)
    levels = []
    for z0, z1, num in LEVELS:
        L = [r for r in allseats if z0 < r[2] < z1]
        zs = sorted({round(r[2], 2) for r in L})
        rowz = {z: i for i, z in enumerate(zs)}             # 0 = front row
        back = [r for r in L if round(r[2], 2) == zs[-1]]
        ang = np.array([math.atan2(r[1], r[0]) for r in back])
        # order round the bowl starting at the biggest angular gap (the level is not a full ring)
        o = np.argsort(ang)
        a = ang[o]
        gaps = np.diff(np.r_[a, a[0] + 2 * math.pi])
        start = (int(np.argmax(gaps)) + 1) % len(a)
        o = np.r_[o[start:], o[:start]]
        P = np.array([[back[i][0], back[i][1]] for i in o])
        N = -np.array([[back[i][3], back[i][4]] for i in o])  # outward = away from the field
        N /= np.linalg.norm(N, axis=1)[:, None]
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        arc = np.r_[0.0, np.cumsum(seg)]
        # suites run end to end along the whole level (aisles between seat blocks fall inside a suite's balcony)
        total = arc[-1]
        n = max(1, int(round(total / SUITE_W)))
        cuts = np.linspace(0.0, total, n + 1)
        floor_z = zs[-1]                                      # the walkway behind the back row is at seat height
        # every seat on the level: its row and its arc position (nearest back-row point)
        from scipy.spatial import cKDTree
        t = cKDTree(P)
        seat_pos = {}
        for r in L:
            _, i = t.query([r[0], r[1]])
            seat_pos[(r[5], r[6])] = (rowz[round(r[2], 2)], float(arc[i]))
        levels.append({"level": num, "floor_z": float(floor_z), "line": P, "out": N, "arc": arc, "cuts": cuts,
                       "rows": len(zs), "seats": seat_pos})
    return levels


def at(lv, s, out=0.0):
    """Point on a level's back-row line at arc position s, pushed `out` metres outward; and the outward normal."""
    arc, P, N = lv["arc"], lv["line"], lv["out"]
    s = float(np.clip(s, 0, arc[-1]))
    i = int(np.clip(np.searchsorted(arc, s) - 1, 0, len(arc) - 2))
    f = (s - arc[i]) / max(arc[i + 1] - arc[i], 1e-6)
    p = P[i] * (1 - f) + P[i + 1] * f
    n = N[i] * (1 - f) + N[i + 1] * f
    n /= np.linalg.norm(n)
    return p + n * out, n


def arc_of(lv, p):
    """Arc position on a level's back-row line of the point nearest to p (x, y)."""
    P, arc = lv["line"], lv["arc"]
    p = np.asarray(p, float)
    a, b = P[:-1], P[1:]
    f = np.clip(np.einsum("ij,ij->i", p - a, b - a) / np.maximum(np.einsum("ij,ij->i", b - a, b - a), 1e-9), 0, 1)
    i = int(np.argmin(np.linalg.norm(a + f[:, None] * (b - a) - p, axis=1)))
    return float(arc[i] + f[i] * (arc[i + 1] - arc[i]))


# ---------------- shells (per level, fitted to the curve) ----------------
def quad(m, a, b, c, d, mat):
    m.add([a, b, c, d], [[0, 1, 2], [0, 2, 3]], mat)


def strip(m, lv, s0, s1, out0, out1, z, mat, up=True, step=1.0):
    """Horizontal band between two outward offsets along the arc (a floor if up, a ceiling if not)."""
    n = max(1, int(math.ceil((s1 - s0) / step)))
    for k in range(n):
        a0, a1 = s0 + (s1 - s0) * k / n, s0 + (s1 - s0) * (k + 1) / n
        p00, _ = at(lv, a0, out0)
        p01, _ = at(lv, a0, out1)
        p10, _ = at(lv, a1, out0)
        p11, _ = at(lv, a1, out1)
        v = [[*p00, z], [*p10, z], [*p11, z], [*p01, z]]
        quad(m, *(v if up else v[::-1]), mat)


def wall_along(m, lv, s0, s1, out, z0, z1, mat, face_in=True, step=1.0, thick=0.12):
    """Vertical wall following the curve at an outward offset (a slab of `thick`)."""
    n = max(1, int(math.ceil((s1 - s0) / step)))
    for k in range(n):
        a0, a1 = s0 + (s1 - s0) * k / n, s0 + (s1 - s0) * (k + 1) / n
        for o, flip in ((out - thick / 2, face_in), (out + thick / 2, not face_in)):
            p0, _ = at(lv, a0, o)
            p1, _ = at(lv, a1, o)
            v = [[*p0, z0], [*p1, z0], [*p1, z1], [*p0, z1]]
            quad(m, *(v if flip else v[::-1]), mat)


def wall_across(m, lv, s, out0, out1, z0, z1, mat, thick=0.12):
    """A party wall across the suite line at arc position s, from out0 to out1 (a thin box)."""
    p0, n = at(lv, s, out0)
    p1, _ = at(lv, s, out1)
    d = p1 - p0
    L = float(np.linalg.norm(d))
    ang = math.atan2(d[1], d[0])
    c = (p0 + p1) / 2
    R = np.array([[math.cos(ang), -math.sin(ang), 0], [math.sin(ang), math.cos(ang), 0], [0, 0, 1]])
    m.box((c[0], c[1], (z0 + z1) / 2), (L, thick, z1 - z0), mat, R)


def glass_front(m, lv, s0, s1, z):
    """Floor-to-ceiling glass on the facade line with brushed mullions every ~1.4 m and a sliding door bay."""
    L = s1 - s0
    n = max(3, int(round(L / 1.4)))
    for k in range(n + 1):
        s = s0 + L * k / n
        p, nn = at(lv, s, GLASS_OUT)
        ang = math.atan2(nn[1], nn[0])
        R = np.array([[math.cos(ang), -math.sin(ang), 0], [math.sin(ang), math.cos(ang), 0], [0, 0, 1]])
        m.box((p[0], p[1], z + CEIL / 2), (0.10, 0.06, CEIL), "BrushedSteel", R)
    for k in range(n):
        a0, a1 = s0 + L * k / n, s0 + L * (k + 1) / n
        door = k == n // 2
        o = GLASS_OUT - (0.06 if door else 0.0)     # the sliding door rides just in front of the line
        if door:  # slid open over the next panel: a 1.3 m walk-through onto the balcony, in line with the room's aisle
            slide = (a1 - a0) * 0.94
            a0, a1 = a0 + slide, a1 + slide
        p0, _ = at(lv, a0, o)
        p1, _ = at(lv, a1, o)
        quad(m, [*p0, z + 0.05], [*p1, z + 0.05], [*p1, z + CEIL - 0.05], [*p0, z + CEIL - 0.05], "GlassClear")
        quad(m, [*p0, z + CEIL - 0.05], [*p1, z + CEIL - 0.05], [*p1, z + 0.05], [*p0, z + 0.05], "GlassClear")
        if door:  # door pull on the leading edge
            pm, nn = at(lv, a0 + 0.08, o - 0.05)
            m.box((pm[0], pm[1], z + 1.05), (0.03, 0.03, 0.9), "BrushedSteel")
    # head and sill
    wall_along(m, lv, s0, s1, GLASS_OUT, z, z + 0.05, "BrushedSteel", thick=0.14)
    wall_along(m, lv, s0, s1, GLASS_OUT, z + CEIL - 0.05, z + CEIL, "BrushedSteel", thick=0.14)


def shell(lv, z_top, doors=()):
    """All suites of one level: their rooms, balconies, corridor and fascia, fitted to the curve. doors: openings
    in the corridor's back wall (the stair towers behind it), as {"from": [x, y], "to": [x, y], "height": m}."""
    m = Mesh()
    cuts = lv["cuts"]
    z = lv["floor_z"]
    s_end = cuts[-1]
    back = GLASS_OUT + ROOM_D
    corr = back + CORR_D
    # floors: balcony deck (concrete), suites (carpet), corridor (tile); a 0.3 m slab under it all
    strip(m, lv, 0, s_end, 0.45, GLASS_OUT, z + 0.01, "Concrete")
    # suites: black marble by the glass, a gold inlay, then carpet; corridor: black marble between two gold lines
    strip(m, lv, 0, s_end, GLASS_OUT, GLASS_OUT + 1.7, z + 0.01, "LuxMarble")
    strip(m, lv, 0, s_end, GLASS_OUT + 1.7, GLASS_OUT + 1.74, z + 0.012, "Gold")
    strip(m, lv, 0, s_end, GLASS_OUT + 1.74, back, z + 0.01, "Carpet")
    strip(m, lv, 0, s_end, back, corr, z + 0.01, "LuxMarble")
    for o in (back + 0.22, corr - 0.26):
        strip(m, lv, 0, s_end, o, o + 0.04, z + 0.012, "Gold")
    strip(m, lv, 0, s_end, 0.45, corr, z - 0.3, "Concrete", up=False)
    wall_along(m, lv, 0, s_end, 0.45, z - 0.3, z + 0.01, "Fascia", face_in=False, thick=0.02)
    # ceilings: suites and corridor, with light panels; balcony soffit
    strip(m, lv, 0, s_end, GLASS_OUT, corr, z + CEIL, "LuxCeiling", up=False)
    strip(m, lv, 0, s_end, back + CORR_D / 2 - 0.05, back + CORR_D / 2 + 0.05, z + CEIL - 0.004, "CoveLight", up=False)
    strip(m, lv, 0, s_end, 0.45, GLASS_OUT, z_top - 0.02, "Plaster", up=False)
    # fascia between the ceiling and the level above (or the zone top), on the glass line and at the balcony edge
    wall_along(m, lv, 0, s_end, GLASS_OUT, z + CEIL, z_top, "Fascia", face_in=False, thick=0.3)
    # back of the corridor and the two ends of the level
    gaps = sorted(sorted((arc_of(lv, d["from"]), arc_of(lv, d["to"]))) + [d["height"]] for d in doors)
    at_s = 0.0
    for g0, g1, gh in gaps:
        wall_along(m, lv, at_s, g0, corr, z, z + CEIL, "Plaster", face_in=True, thick=0.2)
        wall_along(m, lv, g0, g1, corr, z + gh, z + CEIL, "Plaster", face_in=True, thick=0.2)
        at_s = g1
    wall_along(m, lv, at_s, s_end, corr, z, z + CEIL, "Plaster", face_in=True, thick=0.2)
    for s in (0.0, s_end):
        wall_across(m, lv, s, 0.45, corr, z, z + CEIL, "Plaster", thick=0.25)
    for i in range(len(cuts) - 1):
        s0, s1 = cuts[i], cuts[i + 1]
        glass_front(m, lv, s0 + 0.08, s1 - 0.08, z)
        # back wall to the corridor with a door opening near the bar end, door leaf ajar, number plate
        dw, dpos = 1.2, s1 - 1.325
        wall_along(m, lv, s0, dpos - dw / 2, back, z, z + CEIL, "Plaster", thick=0.15)
        wall_along(m, lv, dpos + dw / 2, s1, back, z, z + CEIL, "Plaster", thick=0.15)
        wall_along(m, lv, dpos - dw / 2, dpos + dw / 2, back, z + 2.25, z + CEIL, "Plaster", thick=0.15)
        p, nn = at(lv, dpos, back + 0.02)
        ang = math.atan2(nn[1], nn[0])
        R = np.array([[math.cos(ang), -math.sin(ang), 0], [math.sin(ang), math.cos(ang), 0], [0, 0, 1]])
        # door leaf swung open into the room on its bar side, in the nook between the bar's end and the back wall, so
        # the doorway and the way to it from the aisle are clear
        h, _ = at(lv, dpos + dw / 2 - 0.04, back - (dw - 0.04) / 2 - 0.08)
        Rh = np.array([[-math.sin(ang), -math.cos(ang), 0], [math.cos(ang), -math.sin(ang), 0], [0, 0, 1]])
        m.box((h[0], h[1], z + 1.12), (0.05, dw - 0.04, 2.22), "WoodVeneer", Rh)
        q, _ = at(lv, dpos + 0.88, back + 0.09)
        m.box((q[0], q[1], z + 1.6), (0.02, 0.28, 0.16), "Gold", R)                # suite number plate
        # the room's back wall in piano black, with a gold line at dado height
        for a0, a1 in ((s0 + 0.08, dpos - dw / 2), (dpos + dw / 2, s1 - 0.08)):
            wall_along(m, lv, a0, a1, back - 0.085, z, z + CEIL, "LuxGloss", thick=0.02)
            wall_along(m, lv, a0, a1, back - 0.10, z + 1.0, z + 1.03, "Gold", thick=0.02)
        # party wall between suites (rooms) and a glass divider on the balcony
        if i > 0:
            # smoked-walnut panels with gold reveals, a gold band and a warm cove light under the ceiling
            wall_across(m, lv, s0, GLASS_OUT, back, z, z + CEIL, "LuxWall", thick=0.15)
            for o in np.arange(GLASS_OUT + 1.0, back - 0.4, 1.4):
                wall_across(m, lv, s0, float(o), float(o) + 0.025, z + 0.1, z + CEIL - 0.24, "Gold", thick=0.17)
            wall_across(m, lv, s0, GLASS_OUT + 0.2, back - 0.2, z + CEIL - 0.24, z + CEIL - 0.20, "Gold", thick=0.19)
            wall_across(m, lv, s0, GLASS_OUT + 0.2, back - 0.2, z + CEIL - 0.17, z + CEIL - 0.11, "CoveLight", thick=0.21)
            wall_across(m, lv, s0, 0.5, GLASS_OUT, z, z + 1.1, "GlassClear", thick=0.03)
        # balcony drink rail just behind the back row
        # (open at the -v end: the way down from the balcony to the suite's own seats)
        wall_along(m, lv, s0 + RAIL_GAP, s1 - 0.3, 1.05, z + 1.02, z + 1.07, "LuxMarble", thick=0.32)
        wall_along(m, lv, s0 + RAIL_GAP, s1 - 0.3, 1.05, z, z + 1.02, "WoodVeneer", thick=0.10)
        # a cream ceiling tray floating under the dark ceiling: gold edge, a glowing cove round it, slim light lines
        W = s1 - s0
        # (it stops short of the restroom pod in the back corner)
        c, nn = at(lv, (s0 + s1) / 2, GLASS_OUT + 3.5)
        ang = math.atan2(nn[1], nn[0])
        Rc = np.array([[math.cos(ang), -math.sin(ang), 0], [math.sin(ang), math.cos(ang), 0], [0, 0, 1]])
        m.box((c[0], c[1], z + CEIL - 0.09), (4.1, W - 1.6, 0.06), "Plaster", Rc)
        m.box((c[0], c[1], z + CEIL - 0.09), (4.16, W - 1.54, 0.02), "Gold", Rc)
        m.box((c[0], c[1], z + CEIL - 0.035), (4.34, W - 1.36, 0.02), "CoveLight", Rc)
        for fo in (GLASS_OUT + 2.3, GLASS_OUT + 4.7):
            for f in (0.26, 0.5, 0.74):
                c2, _ = at(lv, s0 + W * f, fo)
                m.box((c2[0], c2[1], z + CEIL - 0.125), (1.3, 0.09, 0.012), "CeilingLight", Rc)
        # over the lounge: a gold ring pendant with a lit underside, and a cream rug with a gold border under it
        c3, _ = at(lv, (s0 + s1) / 2 - 0.35, GLASS_OUT + 3.9)
        m.cyl((c3[0], c3[1], z + CEIL - 0.74), 0.55, 0.06, "Gold", 28)
        m.cyl((c3[0], c3[1], z + CEIL - 0.752), 0.49, 0.012, "CoveLight", 28)
        for k in range(3):
            w = 2 * math.pi * k / 3
            m.cyl((c3[0] + 0.45 * math.cos(w), c3[1] + 0.45 * math.sin(w), z + CEIL - 0.68), 0.006, 0.56, "Gold", 6)
        m.box((c3[0], c3[1], z + 0.016), (3.3, 3.0, 0.012), "Gold", Rc)
        m.box((c3[0], c3[1], z + 0.020), (3.2, 2.9, 0.012), "Velvet", Rc)
        # corridor downlights
        c, _ = at(lv, (s0 + s1) / 2, back + CORR_D / 2)
        m.box((c[0], c[1], z + CEIL - 0.01), (0.25, 0.25, 0.02), "CeilingLight")
    return m


# ---------------- furniture (own frame: +X into the room, Y along the wall, Z up, metres) ----------------
def bar():
    """3.0 m bar parallel to its wall (wall at +Y): black marble top on a gold edge, piano-black front with a lit
    toe line and a gold foot rail, back bar with lit glass shelves, bottles, mirror, fridge and a sink."""
    m = Mesh()
    L = 3.0
    m.box((0, -0.35, 0.53), (L, 0.62, 1.06), "LuxGloss")                # counter body
    m.box((0, -0.38, 1.052), (L + 0.12, 0.80, 0.016), "Gold")            # gold edge under the top
    m.box((0, -0.38, 1.08), (L + 0.1, 0.78, 0.04), "LuxMarble")          # top with overhang
    m.box((0, -0.665, 0.05), (L - 0.1, 0.012, 0.03), "CoveLight")        # lit toe line
    for x in (-L / 2 + 0.5, 0.0, L / 2 - 0.5):                            # gold reveals down the front
        m.box((x, -0.665, 0.56), (0.02, 0.012, 0.9), "Gold")
    m.beam((-L / 2, -0.74, 0.2), (L / 2, -0.74, 0.2), 0.04, "Gold")      # foot rail
    m.box((0, 0.42, 0.45), (L, 0.55, 0.9), "LuxGloss")                   # back bar cabinet
    m.box((0, 0.42, 0.92), (L + 0.04, 0.58, 0.03), "LuxMarble")
    m.box((0.85, 0.15, 0.42), (0.6, 0.02, 0.7), "GlassClear")            # fridge door
    m.box((0.85, 0.16, 0.42), (0.64, 0.02, 0.74), "BrushedSteel")
    m.box((-0.8, 0.40, 0.935), (0.45, 0.35, 0.02), "BrushedSteel")       # sink
    m.cyl((-0.8, 0.58, 0.94), 0.015, 0.3, "Gold", 8)                     # faucet
    m.box((0, 0.69, 1.65), (L, 0.02, 1.0), "Mirror")                     # mirror back
    m.box((0, 0.685, 2.17), (L, 0.03, 0.04), "Gold")
    for h in (1.3, 1.65, 2.0):                                            # glass shelves, lit along the back, bottles
        m.box((0, 0.60, h), (L - 0.2, 0.18, 0.02), "GlassClear")
        m.box((0, 0.675, h - 0.015), (L - 0.2, 0.012, 0.02), "CoveLight")
        for k in range(14):
            x = -L / 2 + 0.25 + k * (L - 0.5) / 13
            m.cyl((x, 0.60, h + 0.01), 0.04, 0.28 if k % 3 else 0.22, "Bottle", 8)
    return m


def buffet():
    """2.4 m catering counter against a wall (+Y), four chafing dishes and plates."""
    m = Mesh()
    m.box((0, 0, 0.45), (2.4, 0.6, 0.9), "LuxGloss")
    m.box((0, -0.02, 0.895), (2.52, 0.68, 0.014), "Gold")
    m.box((0, -0.02, 0.92), (2.5, 0.66, 0.04), "LuxMarble")
    m.box((0, -0.305, 0.05), (2.3, 0.012, 0.03), "CoveLight")
    for k in range(4):
        x = -0.9 + k * 0.6
        m.box((x, -0.02, 1.0), (0.5, 0.32, 0.12), "BrushedSteel")
        m.box((x, -0.02, 1.08), (0.5, 0.32, 0.06), "BrushedSteel")
    m.cyl((1.05, 0.12, 0.94), 0.13, 0.12, "Porcelain", 12)              # plate stack
    return m


def sofa():
    """2.3 m three-seat sofa, seat facing -X."""
    m = Mesh()
    m.box((0.05, 0, 0.22), (0.95, 2.3, 0.28), "Velvet")
    for y in (-0.75, 0, 0.75):
        m.box((-0.03, y, 0.43), (0.72, 0.72, 0.16), "Velvet")
    m.box((0.43, 0, 0.62), (0.2, 2.3, 0.56), "Velvet")
    for s in (-1, 1):
        m.box((0.05, s * 1.08, 0.48), (0.95, 0.16, 0.26), "Velvet")
    for x in (-0.38, 0.45):
        for y in (-1.05, 1.05):
            m.box((x, y, 0.04), (0.05, 0.05, 0.08), "Gold")
    return m


def lounge_chair():
    m = Mesh()
    m.box((0.05, 0, 0.24), (0.8, 0.8, 0.26), "Leather")
    m.box((0.38, 0, 0.6), (0.16, 0.8, 0.5), "Leather")
    for s in (-1, 1):
        m.box((0.05, s * 0.36, 0.48), (0.8, 0.1, 0.22), "Leather")
    m.box((0.05, 0, 0.05), (0.7, 0.7, 0.1), "Gold")
    return m


def coffee_table():
    m = Mesh()
    m.box((0, 0, 0.40), (0.7, 1.3, 0.04), "LuxMarble")
    m.box((0, 0, 0.372), (0.72, 1.32, 0.014), "Gold")
    m.box((0, 0, 0.19), (0.5, 1.1, 0.36), "LuxGloss")
    return m


def high_top():
    """Round bar-height table (1.07 m) with four stools."""
    m = Mesh()
    m.cyl((0, 0, 1.04), 0.4, 0.04, "LuxMarble", 20)
    m.cyl((0, 0, 0.0), 0.04, 1.04, "Gold", 10)
    m.cyl((0, 0, 0.0), 0.25, 0.02, "Gold", 16)
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        x, y = 0.62 * math.cos(a), 0.62 * math.sin(a)
        m.cyl((x, y, 0.72), 0.19, 0.06, "Leather", 14)
        m.cyl((x, y, 0.0), 0.025, 0.72, "Gold", 8)
        m.cyl((x, y, 0.28), 0.17, 0.015, "Gold", 12)
        m.cyl((x, y, 0.0), 0.2, 0.015, "Gold", 12)
    return m


def stool():
    m = Mesh()
    m.cyl((0, 0, 0.72), 0.19, 0.06, "Leather", 14)
    m.cyl((0, 0, 0.0), 0.025, 0.72, "Gold", 8)
    m.cyl((0, 0, 0.28), 0.17, 0.015, "Gold", 12)
    m.cyl((0, 0, 0.0), 0.2, 0.015, "Gold", 12)
    return m


def tv():
    """65-inch wall TV, screen facing -X (mounted on a wall at +X)."""
    m = Mesh()
    m.box((0.03, 0, 0), (0.05, 1.46, 0.85), "Fixture")
    # the picture: one panel with its own UVs (0 to 1), so Unreal can show the show's camera feed on it
    m.quad([(-0.002, 0.71, -0.40), (-0.002, -0.71, -0.40), (-0.002, -0.71, 0.40), (-0.002, 0.71, 0.40)], "Screen")
    m.box((0.062, 0, 0), (0.012, 1.66, 1.05), "CoveLight")               # a halo of light on the wall behind it
    m.box((0.058, 0, 0), (0.012, 1.56, 0.95), "LuxGloss")
    return m


def restroom():
    """In-suite restroom pod 1.9 x 2.2 m, door on its -Y... the room side (-X face), toilet and vanity inside."""
    m = Mesh()
    W, D, H = 2.2, 1.9, CEIL
    for (c, s) in (((0, -D / 2, H / 2), (W, 0.1, H)), ((0, D / 2, H / 2), (W, 0.1, H)), ((W / 2, 0, H / 2), (0.1, D, H))):
        m.box(c, s, "LuxWall")
    # front wall (facing the room, -X) with a door opening at its +Y end
    m.box((-W / 2, -0.35, H / 2), (0.1, D - 0.9, H), "LuxWall")
    m.box((-W / 2, D / 2 - 0.45, H - 0.4), (0.1, 0.9, 0.8), "LuxWall")
    m.box((-W / 2 - 0.03, D / 2 - 0.45, 1.05), (0.04, 0.86, 2.1), "WoodVeneer")
    m.box((0.6, -0.55, 0.2), (0.6, 0.4, 0.4), "Porcelain")              # toilet
    m.box((0.85, -0.55, 0.55), (0.2, 0.4, 0.35), "Porcelain")
    m.box((0.85, 0.5, 0.82), (0.45, 0.8, 0.06), "LuxMarble")                 # vanity
    m.box((1.05, 0.5, 1.5), (0.02, 0.8, 0.9), "Mirror")
    m.box((0, 0, H - 0.02), (W, D, 0.04), "Plaster")                     # its own ceiling
    return m


PROPS = {"SM_Suite_Bar": bar, "SM_Suite_Buffet": buffet, "SM_Suite_Sofa": sofa, "SM_Suite_LoungeChair": lounge_chair,
         "SM_Suite_CoffeeTable": coffee_table, "SM_Suite_HighTop": high_top, "SM_Suite_Stool": stool,
         "SM_Suite_TV": tv, "SM_Suite_Restroom": restroom}


def suite_layout(lv, s0, s1):
    """Furniture placements for one suite: [(mesh, x, y, z, yaw_deg)] in the venue frame. Local frame of the room:
    u = into the room (outward), v = along the arc toward s1."""
    z = lv["floor_z"]
    W = s1 - s0
    sm = (s0 + s1) / 2
    out = []

    def put(mesh, du, dv, dz, rot):
        """du metres behind the glass, dv metres from the suite centre along the arc; rot: prop's +X turned to
        'in' (outward), 'out' (toward the field), '+v' or '-v'."""
        p, n = at(lv, sm + dv, GLASS_OUT + du)
        tvec = np.array([-n[1], n[0]])                       # along the arc (increasing s)
        _, n2 = at(lv, sm + dv + 0.01, GLASS_OUT + du)
        if (at(lv, sm + dv + 0.5, GLASS_OUT + du)[0] - p) @ tvec < 0:
            tvec = -tvec
        d = {"in": n, "out": -n, "+v": tvec, "-v": -tvec}[rot]
        out.append((mesh, float(p[0]), float(p[1]), float(z + dz), math.degrees(math.atan2(d[1], d[0]))))

    # The room is laid out round one clear aisle, AISLE_W wide, straight from the sliding door in the glass back along
    # the front of the bar to the suite door: a player is 0.6 m wide and everything here is solid, so nothing may
    # stand in it (pipeline/venues/walk_check.py --suites walks every suite to make sure).
    aisle1 = W / 2 - 1.59               # the bar's foot rail
    aisle0 = aisle1 - AISLE_W
    # bar along the +v party wall (its +Y side to the wall): prop +X runs into the room, wall at +Y = +v
    put("SM_Suite_Bar", 4.3, W / 2 - 0.85, 0.0, "in")
    # buffet along the -v wall, near the glass half; TV above it
    put("SM_Suite_Buffet", 2.6, -W / 2 + 0.42, 0.0, "in")
    put("SM_Suite_TV", 2.6, -W / 2 + 0.16, 1.75, "-v")
    # restroom pod in the back -v corner, its door facing the room
    put("SM_Suite_Restroom", ROOM_D - 1.15, -W / 2 + 1.02, 0.0, "in")
    # lounge on the -v side of the aisle: sofa facing the field, coffee table, a chair facing the sofa; 0.8 m is
    # left between the sofa's back and the restroom
    lounge = min(aisle0 - 0.27 - 1.15, -0.35)           # the sofa's middle: its end stays 0.27 m off the aisle
    put("SM_Suite_Sofa", 4.42, lounge, 0.0, "in")
    put("SM_Suite_CoffeeTable", 3.35, lounge + 0.2, 0.0, "in")
    put("SM_Suite_LoungeChair", 2.35, lounge + 0.2, 0.0, "out")
    put("SM_Suite_TV", ROOM_D - 0.17, 0.15, 1.6, "in")      # its +X to the wall behind it: the screen faces the room
    # two high-tops by the glass, one each side of the aisle
    put("SM_Suite_HighTop", 0.95, min(-W / 4, aisle0 - 0.9), 0.0, "in")
    put("SM_Suite_HighTop", 0.95, W / 2 - 0.95, 0.0, "in")
    # balcony: stools at the drink rail
    run = W - RAIL_GAP - 0.3
    n = max(2, int(run / 0.62))
    for k in range(n):
        put("SM_Suite_Stool", -GLASS_OUT + 1.45, -W / 2 + RAIL_GAP + (k + 0.5) * run / n, 0.0, "out")
    return out


# ---------------- the model's facade, cut out of the bowl ----------------
CUT_EDGE = 0.6      # m: straddling faces are split down to this size along the zone edge
END_PAST = 0.6      # m: the model is cleared this far past each end wall, so no cut edge shows through the wall


def _spans(W, inside, n=6):
    """Does a face whose corners are all outside the zone still cover part of it (a big slab over the suites)?"""
    a = np.linspace(0, 1, n)
    pts = [W[0] * (1 - u - v) + W[1] * u + W[2] * v for u in a for v in a if u + v <= 1]
    return bool(inside(np.array(pts)).any())


def _split(V, W, uvs, inside, keep, depth=0, edge=None):
    """Recursively halve a triangle (local V, world W, per-corner UVs) on its longest edge until each piece is wholly
    in or out of the zone or small; keep the pieces whose middle is outside."""
    c = W.mean(0, keepdims=True)
    ins = inside(np.vstack([W, c]))
    L = np.linalg.norm(W[[1, 2, 0]] - W, axis=1)
    edge = edge or CUT_EDGE
    if depth > 22 or L.max() < edge or (ins.all() and L.max() < 4 * edge) or \
            (not ins.any() and not _spans(W, inside, max(4, int(math.ceil(L.max() / 4.0))))):
        if not ins[-1]:
            keep.append((V, uvs))
        return
    k = int(np.argmax(L))
    a, b, o = k, (k + 1) % 3, (k + 2) % 3
    mV, mW = (V[a] + V[b]) / 2, (W[a] + W[b]) / 2
    mU = [(u[a] + u[b]) / 2 for u in uvs]
    _split(np.array([V[a], mV, V[o]]), np.array([W[a], mW, W[o]]), [np.array([u[a], m, u[o]]) for u, m in zip(uvs, mU)],
           inside, keep, depth + 1, edge)
    _split(np.array([mV, V[b], V[o]]), np.array([mW, W[b], W[o]]), [np.array([m, u[b], u[o]]) for u, m in zip(uvs, mU)],
           inside, keep, depth + 1, edge)


def zone(lo):
    """-> f(world points) = (how far out from the balcony line each is, whether it is between the ends of the level).
    The ends are the shell's own end walls: they run out from the line's two ends along the seats' facing there, which
    is not square to the line, so a room at an end reaches past the square end of the line on one side."""
    from scipy.spatial import cKDTree
    line, nrm, arc = lo["line"], lo["out"], lo["arc"]
    t = cKDTree(line)
    ends = []
    for e, nxt in ((0, 1), (len(line) - 1, len(line) - 2)):
        n = nrm[e]
        inward = np.array([-n[1], n[0]])
        if (line[nxt] - line[e]) @ inward < 0:
            inward = -inward
        ends.append((line[e], inward))

    def place(W):
        d, i = t.query(W[:, :2])
        P, N = line[i], nrm[i]
        out = np.einsum("ij,ij->i", W[:, :2] - P, N)
        ok = np.ones(len(W), bool)
        for (P0, inward), near in zip(ends, (arc[i] < 25.0, arc[i] > arc[-1] - 25.0)):
            ok &= ~(near & ((W[:, :2] - P0) @ inward < -END_PAST))
        return out, ok
    return place


def cut_bowl(levels, z_top, cuts=()):
    """Copy of the bowl with every face inside the suite zone removed (facade, slabs, soffits between the levels),
    and with the stair towers' openings cut through it (mesh_cut boxes)."""
    import bpy  # type: ignore
    import bmesh  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(VENUE / "SM_Stadium_Main_Bowl.fbx"))
    ob = next(o for o in bpy.data.objects if o.type == "MESH")
    lo = levels[0]
    z0, z1 = lo["floor_z"] - 0.6, z_top + 0.05
    mw = np.array(ob.matrix_world)
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    zone_out = GLASS_OUT + ROOM_D + CORR_D + 0.6

    place = zone(lo)

    def inside(W):
        """Per point: inside the suite zone (behind the balcony line, in front of the corridor, between the ends)."""
        out, ok = place(W)
        return (out > 0.7) & (out < zone_out) & ok

    def front(W):
        """Every corner in the zone and clear of the hall's columns behind it (they stand from u 14.5)."""
        out, ok = place(W)
        return bool(((out > 0.7) & (out < 14.0) & ok).all())

    def core(W):
        """Per point: in the suites themselves, in plan and in height (short of the hall's columns behind them)."""
        out, ok = place(W)
        return (out > 0.7) & (out < 14.0) & ok & (W[:, 2] > z0) & (W[:, 2] < z1)

    uv_layers = list(bm.loops.layers.uv.values())
    kill, pieces = [], []
    n_tall = n_through = 0
    for f in bm.faces:
        V = np.array([list(v.co) for v in f.verts])
        W = V @ mw[:3, :3].T + mw[:3, 3]
        if W[:, 2].max() <= z0 or W[:, 2].min() >= z1:
            continue
        if W[:, 2].min() < z0 - 0.01 or W[:, 2].max() > z1 + 0.01:
            # taller than the zone. Left alone (columns, the decks' edges) unless it stands wholly in the suites:
            # the model's own facade behind the glass line runs from the level below up through Level 4. Those are
            # cut level with the zone and the part in it goes.
            if not front(W):
                # ... or passes through them from outside: raking walls and slabs of the model that start below or
                # beside the suites and run on through a balcony or a room, where the player walks into them. The
                # part inside the suites goes; what is outside stays.
                o_, _ok = place(W)
                reach = float(np.ptp(W[:, :2], 0).max())
                if o_.min() - reach > 14.0 or o_.max() + reach < 0.7:      # nowhere near the suites
                    continue
                uvs = [np.array([list(l[ul].uv) for l in f.loops]) for ul in uv_layers]
                keep, through = [], False
                for k in range(1, len(V) - 1):
                    idx = [0, k, k + 1]
                    if _spans(W[idx], core, max(6, min(60, int(math.ceil(np.ptp(W[idx], 0).max() / 0.4))))):
                        through = True
                        _split(V[idx], W[idx], [u[idx] for u in uvs], core, keep, edge=0.3)
                    else:
                        keep.append((V[idx], [u[idx] for u in uvs]))
                if through:
                    kill.append(f)
                    pieces.append((f.material_index, f.smooth, keep))
                    n_through += 1
                continue
            uvs = [np.array([list(l[ul].uv) for l in f.loops]) for ul in uv_layers]
            A = np.hstack([V] + uvs)
            unpack = lambda Q: (Q[:, :3], [Q[:, 3 + 2 * i:5 + 2 * i] for i in range(len(uv_layers))])  # noqa: E731
            keep = []
            for k in range(1, len(V) - 1):
                idx = [0, k, k + 1]
                mid, below = mesh_cut._split(W[idx], A[idx], 2, z0, True)
                if below is not None:
                    keep.append(unpack(below[1]))
                if mid is not None:
                    _in, above = mesh_cut._split(mid[0], mid[1], 2, z1, False)
                    if above is not None:
                        keep.append(unpack(above[1]))
            kill.append(f)
            pieces.append((f.material_index, f.smooth, keep))
            n_tall += 1
            continue
        ins = inside(W)
        if ins.all():
            kill.append(f)
        elif ins.any() or _spans(W, inside, max(4, int(math.ceil(np.ptp(W[:, :2], 0).max() / 4.0)))):
            # straddles the zone edge (the concourse slab over the Level 5 suites is one big face): cut it finely
            # and keep only the parts outside the zone
            uvs = [np.array([list(l[ul].uv) for l in f.loops]) for ul in uv_layers]
            keep = []
            for k in range(1, len(V) - 1):
                idx = [0, k, k + 1]
                _split(V[idx], W[idx], [u[idx] for u in uvs], inside, keep)
            kill.append(f)
            pieces.append((f.material_index, f.smooth, keep))
    print(f"cut_bowl: {n_tall} tall faces of the old facade cut level with the suite zone, {n_through} more that passed "
          f"through the suites cut out of them")
    n = len(kill)
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    added = 0
    for mat, smooth_, keep in pieces:
        for Vt, uvs in keep:
            vs = [bm.verts.new(tuple(p)) for p in Vt]
            try:
                nf = bm.faces.new(vs)
            except ValueError:
                continue
            nf.material_index = mat
            nf.smooth = smooth_
            for ul, uv in zip(uv_layers, uvs):
                for l, q in zip(nf.loops, uv):
                    l[ul].uv = tuple(q)
            added += 1
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
    print(f"cut_bowl: {len(pieces)} faces straddled the suite zone, re-cut into {added} pieces outside it")
    if cuts:
        bm.faces.ensure_lookup_table()
        print(f"cut_bowl: {mesh_cut.cut_bmesh(bm, mw, cuts)} faces opened for {len(cuts)} circulation cuts")
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
    bm.to_mesh(ob.data)
    bm.free()
    ob.name = ob.data.name = "SM_Stadium_Main_Bowl_Suites"
    return ob, n


# ---------------- inventory ----------------
def inventory(levels, seats):
    stage = np.array([-63.0, 0.0])
    secs = {}
    out = []
    for lv in levels:
        cuts = lv["cuts"]
        side_n = {"E": 0, "W": 0}
        for i in range(len(cuts) - 1):
            s0, s1 = cuts[i], cuts[i + 1]
            c, _ = at(lv, (s0 + s1) / 2, 0.0)
            side = "E" if c[1] > 0 else "W"
            side_n[side] += 1
            bal = [{"section": sec, "seat": k} for (sec, k), (row, s) in lv["seats"].items()
                   if row >= lv["rows"] - 2 and s0 <= s < s1]
            secs_here = sorted({b["section"] for b in bal})
            dist = float(np.linalg.norm(c - stage))
            off = abs(math.degrees(math.atan2(c[1], c[0] - stage[0])))
            score = round(max(0.0, 100 - abs(off - 60) * 0.6 - max(0.0, dist - 90) * 0.3), 1)
            tier = "Prime" if score >= 80 else "Sideline" if score >= 60 else "Corner"
            out.append({"id": f"P{lv['level']}{side}-{side_n[side]:02d}", "type": "Patio", "level": lv["level"],
                        "side": side, "sections": secs_here, "balconySeats": len(bal),
                        "guests": len(bal) + 8 if bal else 12, "widthM": round(s1 - s0, 2), "depthM": ROOM_D,
                        "viewScore": score, "priceTier": tier, "seats": bal,
                        "centre_m": [round(float(c[0]), 2), round(float(c[1]), 2), round(lv["floor_z"], 2)],
                        "furniture": [{"mesh": p[0], "pos_m": [round(p[1], 3), round(p[2], 3), round(p[3], 3)],
                                       "yaw_deg": round(p[4], 2)} for p in suite_layout(lv, s0, s1)]})
    return out


def main() -> None:
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default="", help="render a check image of the suites from the field")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    seats = json.load(open(VENUE / "seats.json"))
    levels = bays(seats)
    z_top = levels[1]["floor_z"] + 4.2
    OUT.mkdir(parents=True, exist_ok=True)
    INVENTORY.parent.mkdir(parents=True, exist_ok=True)
    man = {"frame": "venue model metres; Unreal: (x, -y, z) * 100 at the venue actor, yaw -> -yaw", "parts": [],
           "levels": []}

    circ = json.load(open(CIRCULATION)) if CIRCULATION.exists() else {"cuts": [], "doors": []}
    bowl, n_cut = cut_bowl(levels, z_top, circ["cuts"])
    bfa_export(bowl, OUT / "SM_Stadium_Main_Bowl_Suites.fbx")
    man["bowl"] = {"file": "SM_Stadium_Main_Bowl_Suites.fbx", "replaces": "SM_Stadium_Main_Bowl", "faces_cut": n_cut}
    print(f"bowl: {n_cut} facade faces cut out of the suite zone")

    for k, lv in enumerate(levels):
        top = (levels[k + 1]["floor_z"] - 0.3) if k + 1 < len(levels) else z_top
        bpy.ops.wm.read_factory_settings(use_empty=True)
        name = f"SM_Suite_Shell_L{lv['level']}"
        ob, tris = bfa.to_blender(name, shell(lv, top, [d for d in circ["doors"] if d["level"] == lv["level"]]))
        bfa_export(ob, OUT / f"{name}.fbx")
        man["parts"].append({"file": f"{name}.fbx", "frame": "venue", "tris": int(tris),
                             "slots": [m.name for m in ob.data.materials]})
        man["levels"].append({"level": lv["level"], "floor_z_m": lv["floor_z"], "suites": len(lv["cuts"]) - 1,
                              "arc_m": round(float(lv["arc"][-1]), 1)})
        print(f"{name}: {len(lv['cuts']) - 1} suites, {tris:,} triangles")
    for name, fn in PROPS.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob, tris = bfa.to_blender(name, fn())
        bfa_export(ob, OUT / f"{name}.fbx")
        man["parts"].append({"file": f"{name}.fbx", "frame": "own", "tris": int(tris),
                             "slots": [m.name for m in ob.data.materials]})
    suites = inventory(levels, seats)
    INVENTORY.write_text(json.dumps({"venue": "Stadium_Main", "type": "Patio suites (real Levels 4-5)",
                                     "note": "De-branded replica of the real venue's Patio suites: balcony seats "
                                             "(the back two rows), glass front, bar and kitchenette, lounge, "
                                             "restroom, back corridor. Positions in venue model metres.",
                                     "count": len(suites), "suites": suites}, indent=1) + "\n")
    man["suites"] = len(suites)
    (OUT / "suites_manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    tiers = {}
    for s in suites:
        tiers[s["priceTier"]] = tiers.get(s["priceTier"], 0) + 1
    print(f"{len(suites)} suites, guests {min(s['guests'] for s in suites)}-{max(s['guests'] for s in suites)}, "
          f"tiers {tiers}")
    if a.preview:
        preview(levels, suites, a.preview)


def bfa_export(ob, path):
    import bpy  # type: ignore
    for o in bpy.data.objects:
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, axis_forward="-Y",
                             axis_up="Z", mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="RELATIVE",
                             embed_textures=False)


def preview(levels, suites, path):
    """Cycles check render: the cut bowl, both shells and every suite's furniture, from the field."""
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for f in ["SM_Stadium_Main_Bowl_Suites.fbx", "SM_Suite_Shell_L4.fbx", "SM_Suite_Shell_L5.fbx"]:
        bpy.ops.import_scene.fbx(filepath=str(OUT / f))
    protos = {}
    for name in PROPS:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(OUT / f"{name}.fbx"))
        o = next(iter(set(bpy.data.objects) - before))
        o.hide_render = True
        protos[name] = o
    for s in suites:
        for f in s["furniture"]:
            o = protos[f["mesh"]].copy()
            o.hide_render = False
            bpy.context.scene.collection.objects.link(o)
            o.location = f["pos_m"]
            o.rotation_euler = (0, 0, math.radians(f["yaw_deg"]))
    cols = {"Carpet": (0.18, 0.16, 0.15), "Tile": (0.6, 0.6, 0.58), "Plaster": (0.8, 0.78, 0.74),
            "WoodVeneer": (0.35, 0.2, 0.1), "Stone": (0.85, 0.85, 0.82), "Upholstery": (0.25, 0.27, 0.3),
            "Leather": (0.15, 0.08, 0.04), "BrushedSteel": (0.6, 0.6, 0.62), "Screen": (0.02, 0.05, 0.1),
            "CeilingLight": (1, 1, 1), "Bottle": (0.3, 0.5, 0.2), "Mirror": (0.7, 0.7, 0.75),
            "Porcelain": (0.95, 0.95, 0.95), "Concrete": (0.45, 0.45, 0.44), "Fascia": (0.05, 0.05, 0.06),
            "Fixture": (0.02, 0.02, 0.02), "LuxWall": (0.05, 0.034, 0.024), "LuxGloss": (0.008, 0.008, 0.009),
            "LuxMarble": (0.01, 0.01, 0.012), "LuxCeiling": (0.02, 0.02, 0.022), "Gold": (0.8, 0.58, 0.27),
            "CoveLight": (1.0, 0.78, 0.5), "Velvet": (0.52, 0.47, 0.40)}
    shine = {"LuxGloss": (0.12, 0.0), "LuxMarble": (0.06, 0.2), "Gold": (0.3, 0.55), "LuxWall": (0.42, 0.0)}
    for mat in bpy.data.materials:
        mat.use_nodes = True
        b = mat.node_tree.nodes.get("Principled BSDF")
        if not b:
            continue
        key = next((k for k in cols if mat.name.startswith(k)), None)
        if mat.name.startswith("GlassClear"):
            b.inputs["Alpha"].default_value = 0.15
            b.inputs["Base Color"].default_value = (0.6, 0.7, 0.8, 1)
        elif key:
            b.inputs["Base Color"].default_value = (*cols[key], 1)
            if key in shine:
                b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = shine[key]
            if key in ("CeilingLight", "CoveLight"):
                b.inputs["Emission Color"].default_value = (1, 0.95, 0.85, 1) if key == "CeilingLight" else (1, 0.78, 0.5, 1)
                b.inputs["Emission Strength"].default_value = 8.0
        else:
            b.inputs["Base Color"].default_value = (0.5, 0.5, 0.5, 1)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.render.resolution_x, sc.render.resolution_y = 1400, 800
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sc.collection.objects.link(sun)
    sun.data.energy = 2.0
    sun.rotation_euler = (math.radians(50), 0, math.radians(30))
    lv = levels[0]
    mid = lv["arc"][-1] / 2
    import mathutils  # type: ignore
    c, n = at(lv, mid, -14.0)
    t, _ = at(lv, mid, 6.0)
    for k, (eye, look) in enumerate([((c[0], c[1], lv["floor_z"] + 2.0), (t[0], t[1], lv["floor_z"] + 2.5)),
                                     (tuple(at(lv, mid + 2.0, GLASS_OUT + 0.6)[0]) + (lv["floor_z"] + 1.6,),
                                      tuple(at(lv, mid - 2.5, GLASS_OUT + 6.5)[0]) + (lv["floor_z"] + 1.0,))]):
        cam = bpy.data.objects.new(f"cam{k}", bpy.data.cameras.new(f"cam{k}"))
        sc.collection.objects.link(cam)
        cam.location = eye
        d = mathutils.Vector(look) - mathutils.Vector(eye)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 20
        sc.camera = cam
        sc.render.filepath = path.replace(".png", f"_{k}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
