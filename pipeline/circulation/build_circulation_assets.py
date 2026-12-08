"""Ways between the levels of the stadium: stair towers and tier stairs (Blender, bpy + numpy).

As bought, the building's levels are islands: the field and lower bowl, the 200 level, the two suite levels, the
main concourse with the plaza and the 400 level, and the 300 level have no way from one to the next. This adds:

  stair towers  Six, in the hall behind the suites (between its columns, three a side). Each is one switchback
                stair in a walled well with a landing and a door at every level it passes:
                  200 concourse   a lined passage under the lower suites, from the concourse's back edge
                  suite level 4   a door into the suite corridor
                  suite level 5   a door into the suite corridor
                  main concourse  a lined passage through the hall and the concourse wall, with a lit portal
                  300 level       the stair comes up through the view deck, with a parapet round the opening
  lower links   The two middle towers (one a side) carry on down to the lower bowl: four more flights, then a
                tunnel under the 200 level to a door in the back wall of the lower bowl, at the head of an aisle
                of its covered back rows. The last metre of that aisle is levelled (the soffit over the back row
                is low), and a few steps through the kerb at the aisle's foot join the back rows to the cross
                aisle, and so to the whole lower bowl and the field.

Outputs:
  unreal/SourceArt/Venues/Stadium_Main/Circulation/SM_Circ_Towers.fbx (venue frame)
  .../Circulation/SM_Stadium_Main_<Part>_Circ.fbx: copies of the venue parts (other than the bowl) that a cut
      goes through, with the cut made
  content/venues/stadium_main/circulation.json: what the other builders need to make room for these:
      cuts      boxes cut out of the venue model (well through the slabs and the deck, door through the concourse
                wall, the way under the suites): pipeline/production/build_suite_assets.py applies them
      doors     gaps in the suite corridors' back walls (same script)
      portals   places where the walkways meet an aisle: no rail or block there (unreal/Scripts/sv_walk.py)
      swaps     the cut copies and the parts they replace (unreal/Scripts/build_circulation.py)
      keep_clear  stretches of the main concourse wall the fit-out leaves free, and wall_gaps: where its wall paint
                stops for a door (pipeline/concourse)
      lights    where the Unreal step (unreal/Scripts/build_circulation.py) hangs a lamp; signs: its door signs

Frames: venue model metres (field centre origin, Z up). A tower's own frame: u = out from the suite balcony's back
row along its normal, v = along the building (the way theta grows), z up.
    bpyenv/bin/python -I pipeline/circulation/build_circulation_assets.py
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "pipeline/production"))
import build_floor_assets as bfa  # noqa: E402
import build_suite_assets as suites  # noqa: E402  (adds the interior material slots)
from build_floor_assets import Mesh  # noqa: E402

VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
OUT = VENUE / "Circulation"
DATA = REPO / "content/venues/stadium_main/circulation.json"

# ---------------- stair towers ----------------
# Where: the middle of a bay between two of the hall's columns (the columns stand 11-12 m apart at u 14.5-16), away
# from the showrooms and stores on the concourse. Measured on the venue model at each place:
#   s        arc position of the tower's middle on the Level 4 suite line (build_suite_assets.bays)
#   z200     the 200 concourse's floor where the passage meets it, and edge: how far out (u) that floor reaches
#   wall     inner and outer face (u) of the main concourse wall at the door (two sheets; they part at the corners)
#   deck     the 300 view deck's height over the well's first landing
TOWERS = [dict(id="W1", s=13.1, z200=22.485, edge=4.2, wall=(19.25, 22.50), deck=38.36),
          dict(id="W2", s=94.7, z200=22.921, edge=5.1, wall=(21.40, 21.85), deck=38.72),
          dict(id="W3", s=138.1, z200=22.620, edge=4.4, wall=(19.30, 22.50), deck=38.47),
          dict(id="E1", s=389.8, z200=22.496, edge=7.4, wall=(22.30, 25.40), deck=38.36),
          dict(id="E2", s=432.6, z200=22.915, edge=8.5, wall=(24.10, 24.85), deck=38.71),
          dict(id="E3", s=513.2, z200=22.597, edge=7.7, wall=(23.40, 25.05), deck=38.46)]
Z_CONCOURSE = 33.085            # top of the main concourse slab
LANE = 2.20                     # clear width of a flight (the well's outer wall then stands 5 cm inside the main
                                # concourse wall at the two towers where the hall is shallowest, W1 and W3)
SPINE = 0.10                    # the wall between the two lanes
UA0 = 14.55                     # inner lane starts here (the suite corridor's back wall is at u 14.1-14.3)
UA1 = UA0 + LANE
UB0 = UA1 + SPINE
UB1 = UB0 + LANE
WALL = 0.15
VF = 2.52                       # the flights run between -VF and +VF
LAND = 1.90                     # depth of a landing (the elevator beside the well and its lobby door have to end
VE = VF + LAND                  # short of the hall's columns, 6.5 m from the tower's middle); VE: half the well's length
RISE, GOING = 0.178, 0.28       # most a step rises; its depth
SLAB = 0.25
DOOR_W, DOOR_H = 1.70, 2.60     # suite corridor doors
PASS_H = 2.60                   # clear height of the door from the tunnel into a well
PASS2_MAX = 3.00                # the 200 concourse passages: as high as the suite level 4 slab over them allows
PASS6_H = 4.60                  # the main concourse passages: 15 ft

# ---------------- lower links ----------------
# The lower bowl's covered back rows (under the 200 level's front) are a ramp of their own behind a kerb, cut off
# from the cross aisle in front and walled in behind. A link uses the aisle of those rows nearest the middle of its
# side that a walker fits (the others are 0.6 m between the seats). Measured there (d = metres from the aisle's
# last row towards the field):
#   aisle    the aisle at its last row (venue x, y); half: half the clear width between the seats
#   level    d where the ramp is at Z_LINK: from there back the aisle is levelled (the soffit is at 11.99)
#   rear     the ramp's height at its foot, behind the kerb; kerb: d of the kerb (top 9.99) over the cross aisle
#   ramp_end how far behind the last row the ramp ends; walls: the back wall's two sheets behind the last row
LINKS = {"W2": dict(aisle=(-4.30, -72.601), half=0.36, level=1.02, rear=9.30, kerb=4.2, ramp_end=0.6, walls=(1.8, 3.8)),
         "E2": dict(aisle=(4.10, 73.587), half=0.55, level=0.80, rear=9.38, kerb=4.4, ramp_end=1.0, walls=(1.16, 3.16))}
LINK_DOOR = 1.40                # the opening through the lower bowl's back wall
Z_CROSS = 8.58                  # the lower bowl's cross aisle
Z_LINK = 9.95                   # the tunnel's floor (2.0 m under the soffit at the back row)
Z_SOFFIT = 11.95                # just under the 200 level's soffit
TUN_W, TUN_H = 3.20, 4.60
UX0, UX1 = 15.75, 15.75 + TUN_W  # the cross tunnel to the door in the well's end wall (clear of the hall's columns,
END_DOOR = (15.85, 18.65)       # which come down through here at u 14.7-15.7)


# ---------------- elevators ----------------
# One beside each lower-link tower, against the well's end wall on the side away from the tunnel: a shaft from the
# tunnel level to a head house on the 300 deck, with a door at every level. Its floor plan is clear of the hall's
# columns (they stand at u 14-16 from 6.5 m either side of the tower's middle).
LIFT_U = (15.85, UB1)           # the shaft's clear width (its outer wall carries on the line of the well's)
LIFT_V0 = VE + WALL             # the shaft starts behind the well's end wall
LIFT_DEPTH = 2.40
LIFT_PASS = 1.60                # clear width of the lobbies and passages to its doors: they hug the well, because
                                # the hall's columns stand 6.5 m from the tower's middle on the suites' side
LIFT_DOOR_W, LIFT_DOOR_H = 1.60, 2.40
LIFT_HEAD = 3.35                # head house over the 300 deck
LIFT_END_DOOR = (16.65, 18.25)  # the door into the well at the tunnel level
CAB_W, CAB_D, CAB_H = 3.00, 2.20, 2.90
LEAF_W, LEAF_T = 0.80, 0.04
LEVEL_NAMES = {"lower bowl": "LOWER BOWL & FLOOR", "200 concourse": "200 LEVEL", "suite level 4": "SUITE LEVEL 4",
               "suite level 5": "SUITE LEVEL 5", "main concourse": "MAIN CONCOURSE", "300 level": "300 LEVEL"}


class Frame:
    """A tower's own frame on the venue: p(u, v, z) -> venue x, y, z; boxes laid along u and v."""

    def __init__(self, origin, n):
        self.o, self.n = np.asarray(origin, float), np.asarray(n, float)
        self.t = np.array([-self.n[1], self.n[0]])
        self.R = np.array([[self.n[0], self.t[0], 0.0], [self.n[1], self.t[1], 0.0], [0.0, 0.0, 1.0]])

    def p(self, u, v, z=None):
        q = self.o + self.n * u + self.t * v
        return [float(q[0]), float(q[1])] if z is None else [float(q[0]), float(q[1]), float(z)]

    def box(self, m, u, v, z, mat):
        m.box(self.p(sum(u) / 2, sum(v) / 2, sum(z) / 2), (abs(u[1] - u[0]), abs(v[1] - v[0]), abs(z[1] - z[0])), mat, self.R)

    def cut(self, u, v, z, why):
        return {"why": why, "origin": [float(q) for q in self.o], "out": [float(q) for q in self.n],
                "u": [round(min(u), 3), round(max(u), 3)], "v": [round(min(v), 3), round(max(v), 3)],
                "z": [round(min(z), 3), round(max(z), 3)]}


def wall(fr, m, u, v, z, holes, mat, along="v"):
    """A wall slab with door openings: holes are (from, to, z from, z to) along the wall's length."""
    a0, a1 = v if along == "v" else u
    marks = sorted({a0, a1, *[q for h in holes for q in h[:2] if a0 < q < a1]})
    for a, b in zip(marks, marks[1:]):
        spans = [tuple(z)]
        for h0, h1, hz0, hz1 in holes:
            if h0 <= a + 1e-6 and h1 >= b - 1e-6:
                spans = [s for lo, hi in spans for s in ((lo, min(hi, hz0)), (max(lo, hz1), hi)) if s[1] - s[0] > 1e-3]
        for lo, hi in spans:
            fr.box(m, u if along == "v" else (a, b), (a, b) if along == "v" else v, (lo, hi), mat)


def flight(fr, m, lane, z_a, z_b, end_a):
    """Steps from the landing at end_a (-1 or +1, height z_a) up to the landing at the other end (z_b): the top
    step meets the upper landing's edge, and the lower landing is carried on to the foot of the flight."""
    n = int(math.ceil((z_b - z_a) / RISE - 1e-6))
    r = (z_b - z_a) / n
    d = -end_a
    start = d * VF - d * (n - 1) * GOING
    for i in range(1, n):
        a = start + d * (i - 1) * GOING
        top = z_a + i * r
        fr.box(m, lane, (a, a + d * GOING), (top - r - 0.20, top), "Concrete")
    if abs(start - end_a * VF) > 0.01:
        fr.box(m, lane, (end_a * VF, start), (z_a - SLAB, z_a), "Concrete")
    return n, r


def lamp(fr, m, u, v, z, lights):
    """A ceiling light panel (and a lamp for the Unreal step just under it)."""
    fr.box(m, (u - 0.35, u + 0.35), (v - 0.35, v + 0.35), (z - 0.04, z), "CeilingLight")
    lights.append(fr.p(u, v, z - 0.25))


def board(signs, art, at, facing, w, h):
    """One lit sign: art from circ_signs, the middle of its face (venue x, y, z), the way it looks, its size (m)."""
    signs.append({"art": art, "at_m": [round(float(q), 3) for q in at], "facing": [round(float(q), 4) for q in facing[:2]],
                  "w_m": w, "h_m": h})


BRANDS = {"brand_obsidian": (2.4, 0.8), "brand_stageverse": (2.4, 0.8), "brand_tour": (1.0, 1.5),
          "brand_obsidian_v8": (1.0, 1.5), "brand_stageverse_poster": (1.0, 1.5), "brand_crest": (0.9, 1.8)}


def brand(fr, m, signs, art, u, v, z, facing, scale=1.0, fit=None):
    """A lit brand board in a black box with a gold surround on a wall. (u, v, z): its middle on the wall's face;
    facing: 'u+', 'u-', 'v+' or 'v-', the way the wall looks; fit: the most room along the wall (the board is
    scaled down to it)."""
    w, h = BRANDS[art]
    if fit is not None and w * scale > fit:
        scale = fit / w
    w, h = round(w * scale, 3), round(h * scale, 3)
    sg = 1.0 if facing[1] == "+" else -1.0
    for depth, grow, mat in ((0.035, 0.14, "Gold"), (0.055, 0.06, "Fascia")):
        if facing[0] == "u":
            fr.box(m, (u, u + sg * depth), (v - (w + grow) / 2, v + (w + grow) / 2), (z - (h + grow) / 2, z + (h + grow) / 2), mat)
        else:
            fr.box(m, (u - (w + grow) / 2, u + (w + grow) / 2), (v, v + sg * depth), (z - (h + grow) / 2, z + (h + grow) / 2), mat)
    d = (fr.n if facing[0] == "u" else fr.t) * sg
    at = fr.p(u + (sg * 0.06 if facing[0] == "u" else 0.0), v + (sg * 0.06 if facing[0] == "v" else 0.0), z)
    board(signs, art, at, d, w, h)


def blade_sign(fr, m, signs, u_wall, v, zc, front_art, back_art, front_dir):
    """A two-faced sign standing out from a wall on a bracket, across the way people walk; front_dir: the way its
    front face looks (along the wall)."""
    uc = u_wall + 0.95
    fr.box(m, (uc - 0.6, uc + 0.6), (v - 0.02, v + 0.02), (zc - 0.225, zc + 0.225), "Fascia")
    fr.box(m, (u_wall, uc + 0.6), (v - 0.012, v + 0.012), (zc + 0.225, zc + 0.26), "BrushedSteel")
    base = np.array(fr.p(uc, v, zc))
    for art, d in ((front_art, np.asarray(front_dir, float)), (back_art, -np.asarray(front_dir, float))):
        board(signs, art, base + np.array([d[0], d[1], 0.0]) * 0.023, d, 1.2, 0.45)


def lower_link(fr, m, link, zt, lights, signs):
    """The way from the foot of a tower to the lower bowl: a door in the well's end wall, a cross tunnel, the main
    tunnel under the 200 level, a door through the bowl's back wall, the levelled head of the aisle, and steps
    through the kerb at its foot. All in the tower's frame (the aisle runs along -u)."""
    a = np.asarray(link["aisle"], float) - fr.o
    ua, va = float(a @ fr.n), float(a @ fr.t)
    sg = 1.0 if va > 0 else -1.0
    hw = link["half"]
    hd = max(hw, LINK_DOOR / 2)             # the opening through the back wall is wider than the aisle between the seats
    w1, w2 = link["walls"]
    u_bowl = ua + w2
    v_in, v_out, v_end = va - sg * TUN_W / 2, va + sg * TUN_W / 2, sg * (VE + WALL)
    top = zt + TUN_H
    span = lambda p, q: (min(p, q), max(p, q))  # noqa: E731
    volumes = [((u_bowl, UX1), span(v_in, v_out)), ((UX0, UX1), span(v_end, v_in))]
    for u, v in volumes:                                                    # floors and ceilings
        fr.box(m, u, v, (zt - SLAB, zt), "Tile")
        fr.box(m, u, v, (top, top + 0.2), "Plaster")
    walls = [((u_bowl, UX1 + WALL), span(v_out, v_out + sg * WALL)),         # far side of the main tunnel
             ((u_bowl, UX0), span(v_in, v_in - sg * WALL)),                  # near side, up to the cross tunnel
             ((UX0 - WALL, UX0), span(v_end, v_in - sg * WALL)),             # the cross tunnel's two sides
             ((UX1, UX1 + WALL), span(v_end, v_out))]
    for u, v in walls:
        fr.box(m, u, v, (zt - SLAB, top + 0.2), "Plaster")
    for v in (v_out - sg * 0.02, v_in):                                      # a band along the main tunnel
        fr.box(m, (u_bowl + 0.2, (UX1 if v != v_in else UX0) - 0.2), span(v, v + sg * 0.02), (zt + 1.0, zt + 1.18), "Fascia")
    wall(fr, m, (u_bowl, u_bowl + 0.12), span(v_in, v_out), (zt, top), [(va - hd, va + hd, zt, Z_SOFFIT)], "Plaster")
    k = max(int(round((UX1 - u_bowl) / 6.0)), 1)
    for i in range(k):
        lamp(fr, m, u_bowl + (i + 0.5) * (UX1 - u_bowl) / k, va, top, lights)
    k = max(int(round(abs(v_in - v_end) / 6.0)), 1)
    for i in range(k):
        lamp(fr, m, (UX0 + UX1) / 2, v_end + (i + 0.5) * (v_in - v_end) / k, top, lights)
    # through the back wall's two sheets: floor, cheeks and a lintel under the soffit
    fr.box(m, (ua - link["level"], ua + link["ramp_end"]), (va - hw, va + hw), (zt - SLAB, zt), "Concrete")
    fr.box(m, (ua + link["ramp_end"], u_bowl), (va - hd, va + hd), (zt - SLAB, zt), "Concrete")
    for sd in (-1.0, 1.0):
        cheek = lambda h: (va + sd * h, va + sd * (h + 0.1)) if sd > 0 else (va - h - 0.1, va - h)  # noqa: E731
        fr.box(m, (ua + w1 - 0.05, u_bowl), cheek(hd), (zt - SLAB, Z_SOFFIT + 0.15), "Concrete")
        fr.box(m, (ua - link["level"], ua + link["ramp_end"]), cheek(hw), (zt - SLAB, zt + 0.37), "Concrete")   # kerb by the seats
        if w1 - 0.05 - link["ramp_end"] > 0.2:                                                       # over the gap behind them
            fr.box(m, (ua + link["ramp_end"], ua + w1 - 0.05), cheek(hd), (zt - SLAB, zt + 1.1), "Concrete")
        if hd - hw > 0.02:                                                                            # the step out to the wider opening
            fr.box(m, (ua + link["ramp_end"] - 0.1, ua + link["ramp_end"]), span(va + sd * hw, va + sd * (hd + 0.1)),
                   (zt - SLAB, zt + 0.37), "Concrete")
    fr.box(m, (ua + w1 - 0.05, u_bowl), (va - hd - 0.1, va + hd + 0.1), (Z_SOFFIT, Z_SOFFIT + 0.15), "Concrete")
    # the foot of the aisle: the kerb opened, steps down to the cross aisle
    uk = ua - link["kerb"]
    sw = hw + 0.02
    n = int(math.ceil((link["rear"] - Z_CROSS) / 0.18 - 1e-6))
    r = (link["rear"] - Z_CROSS) / n
    fr.box(m, (uk - 0.12, uk + 0.25), (va - sw, va + sw), (Z_CROSS + 0.02, link["rear"]), "Concrete")
    for i in range(1, n):
        fr.box(m, (uk - 0.12 - i * GOING, uk - 0.12 - (i - 1) * GOING), (va - sw, va + sw), (Z_CROSS - 0.05, link["rear"] - i * r), "Concrete")
    for v in ((va - sw - 0.06, va - sw), (va + sw, va + sw + 0.06)):
        fr.box(m, (uk - 0.3, uk + 0.2), v, (link["rear"], link["rear"] + 0.72), "Concrete")
    # signs: where the cross tunnel meets the main one, over the door to the bowl, and a totem at the foot of the
    # aisle that people in the lower bowl see from the cross aisle
    board(signs, "to_bowl_L" if sg > 0 else "to_bowl_R", fr.p((UX0 + UX1) / 2, v_out - sg * 0.03, zt + 1.80), -sg * fr.t, 2.0, 0.5)
    board(signs, "bowl_door", fr.p(u_bowl + 0.13, va, (Z_SOFFIT + top) / 2), fr.n, 1.6, 0.4)
    vt = va + sw + 0.45
    fr.box(m, (uk + 0.05, uk + 0.17), (vt - 0.31, vt + 0.31), (link["rear"] - 0.05, link["rear"] + 2.55), "Fascia")
    board(signs, "totem_up", fr.p(uk + 0.045, vt, link["rear"] + 1.90), -fr.n, 0.6, 1.2)
    # the sponsor's, StageVerse's and the tour's boards along the tunnels' walls
    arts = ("brand_obsidian", "brand_stageverse", "brand_tour", "brand_obsidian", "brand_stageverse_poster", "brand_stageverse")
    run = UX0 - 0.8 - (u_bowl + 1.6)
    k = max(int(run // 4.2), 1)
    for i in range(k):
        u = u_bowl + 1.6 + (i + 0.5) * run / k
        brand(fr, m, signs, arts[i % len(arts)], u, v_out, zt + 2.75, "v-" if sg > 0 else "v+")
        brand(fr, m, signs, arts[(i + 3) % len(arts)], u, v_in, zt + 2.75, "v+" if sg > 0 else "v-")
    run = abs(v_in - v_end) - 1.2
    if run > 2.0:
        vm_ = (v_in + v_end) / 2
        brand(fr, m, signs, "brand_obsidian", UX1, vm_, zt + 2.75, "u-", fit=run - 0.3)
        brand(fr, m, signs, "brand_stageverse", UX0, vm_, zt + 2.75, "u+", fit=run - 0.3)
    cuts = [fr.cut((ua - link["level"] - 0.3, ua + link["ramp_end"]), (va - hw, va + hw), (zt + 0.005, Z_SOFFIT),
                   "the levelled head of the lower bowl's aisle, between its last seats"),
            fr.cut((ua + link["ramp_end"], u_bowl + 0.3), (va - hd, va + hd), (zt + 0.005, Z_SOFFIT),
                   "from behind the lower bowl's back row through its back wall"),
            fr.cut((u_bowl + 0.12, u_bowl + 1.5), span(v_in, v_out), (Z_SOFFIT - 0.1, Z_SOFFIT + 0.2),
                   "the soffit's edge that runs on over the tunnel's first metre"),
            fr.cut((uk - 0.35, uk + 0.25), (va - sw, va + sw), (link["rear"] + 0.02, link["rear"] + 1.3),
                   "the kerb at the foot of the covered back rows' aisle")]
    return {"end": sg, "cuts": cuts, "door": [round(q, 3) for q in fr.p(ua + w1, va, zt)],
            "volumes": [fr.cut((u[0] + 0.3, u[1]), v, (zt, top), "tunnel") for u, v in volumes],
            # the aisle at its front row (3.58 m in front of the last) and at its last row
            "portals": [{"at_m": [round(q, 3) for q in fr.p(ua - 3.58, va, link["rear"])], "radius_m": 0.4},
                        # at the last row: no back wall across the opening, no aisle block above the levelled floor
                        {"at_m": [round(q, 3) for q in fr.p(ua, va, zt)], "radius_m": round(hd + 0.1, 2), "clear_m": 0.5}]}


def pass2(z2, z4):
    """Clear height of a passage from the 200 concourse: up to the underside of the suite level 4 slab."""
    return round(min(PASS2_MAX, z4 - 0.36 - z2), 2)


def lift(fr, m, spec, side, z, lv4, lv5, lights, signs):
    """An elevator on the `side` (-1 or +1 along v) of a tower's well. z: the levels' heights (zt, z2, z4, z5, z6,
    zd). -> its stops and doors for the Unreal step, and the cuts, corridor doors and wall gap it needs."""
    zt, z2, z4, z5, z6, zd = z
    p2 = pass2(z2, z4)
    u0, u1 = LIFT_U
    v0, v1 = LIFT_V0, LIFT_V0 + LIFT_DEPTH
    top = zd + LIFT_HEAD
    sv = lambda a, b: (min(side * a, side * b), max(side * a, side * b))  # noqa: E731
    vcab = v0 + LIFT_DEPTH / 2            # the cab's middle
    vc = v0 + 0.15 + LIFT_PASS / 2        # the doors' middle: the passages' and lobbies' middle
    dv = sv(vc - LIFT_DOOR_W / 2, vc + LIFT_DOOR_W / 2)
    stops = [("lower bowl", zt, "end"), ("200 concourse", z2, "in"), ("suite level 4", z4, "in"),
             ("suite level 5", z5, "in"), ("main concourse", z6, "out"), ("300 level", zd, "out")]
    # the shaft: pit, three walls of its own (the fourth is the well's end wall), a roof over the head house
    fr.box(m, (u0, u1), sv(v0, v1), (zt - 0.45, zt - 0.15), "Concrete")
    hole = lambda face: [(dv[0], dv[1], q, q + LIFT_DOOR_H) for _, q, f in stops if f == face]  # noqa: E731
    wall(fr, m, (u0 - WALL, u0), sv(v0, v1 + WALL), (zt - 0.45, top), hole("in"), "Plaster")
    wall(fr, m, (u1, u1 + WALL), sv(v0, v1 + WALL), (zt - 0.45, top), hole("out"), "Plaster")
    fr.box(m, (u0, u1), sv(v1, v1 + WALL), (zt - 0.45, top), "Plaster")
    fr.box(m, (u0 - WALL, u1 + WALL), sv(VE, VE + WALL), (zd + (1.1 if side > 0 else 0.0), top), "Plaster")
    fr.box(m, (u0 - WALL, u1 + WALL), sv(VE, v1 + WALL), (top, top + 0.15), "Concrete")
    for u in ((u0 - WALL - 0.02, u0 - WALL), (u1 + WALL, u1 + WALL + 0.02)):          # a steel band round the head house
        fr.box(m, u, sv(VE, v1 + WALL), (top - 0.25, top + 0.17), "BrushedSteel")
    # door frames (steel reveals in every opening)
    def frame(face, q):
        if face == "end":
            a, b = LIFT_END_DOOR
            for u in ((a - 0.05, a), (b, b + 0.05)):
                fr.box(m, u, sv(VE - 0.02, VE + WALL + 0.02), (q, q + LIFT_DOOR_H), "BrushedSteel")
            fr.box(m, (a - 0.05, b + 0.05), sv(VE - 0.02, VE + WALL + 0.02), (q + LIFT_DOOR_H, q + LIFT_DOOR_H + 0.06), "BrushedSteel")
            return
        u = (u0 - WALL - 0.02, u0 - WALL) if face == "in" else (u1 + WALL, u1 + WALL + 0.02)
        for v in ((dv[0] - 0.06, dv[0]), (dv[1], dv[1] + 0.06)):
            fr.box(m, u, v, (q, q + LIFT_DOOR_H + 0.06), "BrushedSteel")
        fr.box(m, u, dv, (q + LIFT_DOOR_H, q + LIFT_DOOR_H + 0.06), "BrushedSteel")
    for _, q, face in stops:
        frame(face, q)
    cuts = [fr.cut((u0 - WALL - 0.02, u1 + WALL + 0.02), sv(VE + WALL - 0.02, v1 + WALL + 0.02), (z2 - 0.35, zd + 0.3),
                   "elevator shaft through the concourse slab and the 300 view deck")]
    # 200 concourse: a lined passage under the lower suites, beside the stair's
    pe = 0.30 + LIFT_PASS                 # the passage with its two walls
    pv, pw = sv(v0 + 0.15, v0 + 0.15 + LIFT_PASS), (sv(v0, v0 + 0.15), sv(v0 + 0.15 + LIFT_PASS, v0 + pe))
    ue = spec["edge"]
    fr.box(m, (ue - 0.6, u0 - WALL), pv, (z2 - SLAB, z2), "Concrete")
    for v in pw:
        fr.box(m, (ue + 0.15, u0 - WALL), v, (z2 - SLAB, z2 + p2 + 0.05), "Plaster")
    fr.box(m, (ue + 0.15, u0 - WALL), sv(v0, v0 + pe), (z2 + p2, z2 + p2 + 0.05), "Plaster")
    for k in range(2):
        lamp(fr, m, ue + 0.15 + (k + 0.5) * (u0 - WALL - ue - 0.15) / 2, side * vc, z2 + p2, lights)
    cuts.append(fr.cut((ue - 0.3, u0 - WALL), sv(v0 + 0.13, v0 + 0.17 + LIFT_PASS), (z2 + 0.04, z2 + p2 + 0.02),
                       "elevator passage from the back of the 200 concourse"))
    # suite levels: a short lobby between the shaft and a door in the corridor's back wall
    dw = sv(vc - DOOR_W / 2, vc + DOOR_W / 2)
    doors = []
    for q, lv in ((z4, lv4), (z5, lv5)):
        fr.box(m, (14.02, u0 - WALL), dw, (q - 0.2, q + 0.002), "Tile")
        for v in ((dw[0] - 0.15, dw[0]), (dw[1], dw[1] + 0.15)):
            fr.box(m, (14.22, u0 - WALL), v, (q - 0.2, q + DOOR_H + 0.15), "Plaster")
        fr.box(m, (14.22, u0 - WALL), (dw[0] - 0.15, dw[1] + 0.15), (q + DOOR_H, q + DOOR_H + 0.15), "Plaster")
        lamp(fr, m, (14.3 + u0 - WALL) / 2, side * vc, q + DOOR_H, lights)
        doors.append({"level": lv["level"], "from": fr.p(14.2, dw[0]), "to": fr.p(14.2, dw[1]), "height": DOOR_H})
        cuts.append(fr.cut((14.3, u0 - WALL), (dw[0] - 0.15, dw[1] + 0.15), (q + 0.02, q + DOOR_H + 0.15),
                           f"elevator lobby on suite level {lv['level']} (a slab of the hall crosses it at 31.4)"))
    # main concourse: a lined passage through the hall and the concourse wall, with a lit portal
    u_out = spec["wall"][1]
    uv = (u1 + WALL, u_out + 0.25)
    fr.box(m, uv, pv, (z6 - 0.2, z6), "Tile")
    for v in pw:
        fr.box(m, uv, v, (z6 - 0.2, z6 + PASS6_H + 0.2), "Plaster")
    fr.box(m, uv, sv(v0, v0 + pe), (z6 + PASS6_H, z6 + PASS6_H + 0.2), "Plaster")
    lamp(fr, m, (uv[0] + uv[1]) / 2, side * vc, z6 + PASS6_H, lights)
    for k, v in enumerate((sv(v0 - 0.25, v0), sv(v0 + pe, v0 + pe + 0.25))):
        if k == 0 and side < 0:
            continue                # the stair's own doorway is on this side: its jamb serves both
        fr.box(m, (u_out + 0.02, u_out + 0.32), v, (z6 - 0.03, z6 + PASS6_H + 0.9), "Fascia")
    fr.box(m, (u_out + 0.02, u_out + 0.32), sv(v0, v0 + pe), (z6 + PASS6_H + 0.2, z6 + PASS6_H + 0.9), "Fascia")
    cuts.append(fr.cut((u1 + WALL - 0.05, u_out + 0.6), sv(v0 + 0.13, v0 + 0.17 + LIFT_PASS), (z6 + 0.02, z6 + PASS6_H + 0.02),
                       "elevator door through the main concourse wall"))
    gap = {"from_m": [round(q, 3) for q in fr.p(u_out, min(sv(v0 - 0.25, v0 + pe + 0.25)))],
           "to_m": [round(q, 3) for q in fr.p(u_out, max(sv(v0 - 0.25, v0 + pe + 0.25)))], "height_m": round(PASS6_H + 0.9, 2)}
    mid = fr.p(u_out, side * vc)
    # signs: over the concourse door and a blade out from the wall beside it, a level plate by every door, a list of
    # the levels in the lobbies
    along = fr.t * side
    board(signs, "door_lift", fr.p(u_out + 0.34, side * vc, z6 + PASS6_H + 0.55), fr.n, 2.0, 0.5)
    blade_sign(fr, m, signs, u_out, side * (v0 + pe + 0.65), z6 + 3.0, "blade_lift", "blade_lift", along)
    # 200 concourse: the header hangs under the suite slab (it used to stand up through the suite floor above)
    fr.box(m, (ue - 0.22, ue + 0.15), sv(v0, v0 + pe), (z2 + p2 - 0.45, z2 + p2 + 0.2), "Fascia")
    board(signs, "door_lift", fr.p(ue - 0.245, side * vc, z2 + p2 - 0.22), -fr.n, 1.6, 0.4)
    board(signs, "door_lift", fr.p(u1 + WALL + 0.025, side * vc, zd + LIFT_DOOR_H + 0.36), fr.n, 2.0, 0.5)         # head house
    plate = {"in": (u0 - WALL - 0.025, -fr.n), "out": (u1 + WALL + 0.025, fr.n)}
    for name, q, face in stops:
        key = "level_" + name.replace(" ", "_")
        if face == "end":
            board(signs, key, fr.p(sum(LIFT_END_DOOR) / 2, side * (VE - 0.025), q + LIFT_DOOR_H + 0.28), -along, 1.2, 0.3)
            board(signs, "plate_lift", fr.p(LIFT_END_DOOR[0] - 0.45, side * (VE - 0.025), q + 1.55), -along, 0.5, 0.5)
        elif name != "300 level":
            u, f = plate[face]
            board(signs, key, fr.p(u, side * vc, q + LIFT_DOOR_H + 0.26), f, 1.2, 0.3)
    stops_out = [{"name": name, "label": LEVEL_NAMES[name], "z_m": round(q, 3), "face": face} for name, q, face in stops]
    door_list = []
    for i, (name, q, face) in enumerate(stops):
        if face == "end":
            c, d, v = sum(LIFT_END_DOOR) / 2, fr.n, side * (VE + WALL / 2)
            ends = [(fr.p(c + k * LEAF_W / 2, v, q), fr.p(c + k * 1.5 * LEAF_W, v, q)) for k in (-1, 1)]
        else:
            u, d = (u0 - WALL / 2 if face == "in" else u1 + WALL / 2), fr.t
            ends = [(fr.p(u, side * vc + k * LEAF_W / 2, q), fr.p(u, side * vc + k * 1.5 * LEAF_W, q)) for k in (-1, 1)]
        door_list.append({"stop": i, "yaw_deg": round(math.degrees(math.atan2(d[1], d[0])), 3),
                          "leaves": [{"closed_m": [round(x, 3) for x in a], "open_m": [round(x, 3) for x in b]} for a, b in ends]})
    front = fr.n * side             # the cab's own +x: its back wall is on the side away from the well
    return {"id": spec["id"] + "-EL", "tower": spec["id"], "side": int(side),
            "theta_deg": round(math.degrees(math.atan2(mid[1], mid[0])), 2),
            "cab": {"at_m": [round(q, 3) for q in fr.p(sum(LIFT_U) / 2, side * vcab)],
                    "yaw_deg": round(math.degrees(math.atan2(front[1], front[0])), 3),
                    "lamp_up_m": CAB_H - 0.25},
            "stops": stops_out, "doors": door_list, "cuts": cuts, "suite_doors": doors, "wall_gap": gap,
            "concourse_door_m": [round(mid[0], 3), round(mid[1], 3), round(z6, 3)]}


def lift_parts():
    """The cab (open to the three sides it has doors on, its back wall away from the well) and one door leaf, each in
    its own frame: origin on the floor at the middle, z up; the cab's back wall at +y, a leaf's width along x."""
    cab, leaf = Mesh(), Mesh()
    hw, hd = CAB_W / 2, CAB_D / 2
    cab.box((0, 0, -0.06), (CAB_W, CAB_D, 0.12), "Tile")
    cab.box((0, 0, -0.13), (CAB_W + 0.02, CAB_D + 0.02, 0.03), "BrushedSteel")
    cab.box((0, 0, CAB_H + 0.04), (CAB_W, CAB_D, 0.08), "BrushedSteel")
    cab.box((0, -0.1, CAB_H - 0.015), (CAB_W - 0.5, CAB_D - 0.7, 0.03), "CeilingLight")
    cab.box((0, hd - 0.025, CAB_H / 2), (CAB_W, 0.05, CAB_H), "WoodVeneer")
    cab.box((0, hd - 0.06, 1.55), (CAB_W - 0.5, 0.02, 0.9), "Mirror")
    cab.box((0, hd - 0.10, 0.92), (CAB_W - 0.3, 0.04, 0.04), "BrushedSteel")
    for x in (-hw + 0.25, hw - 0.25):
        cab.box((x, hd - 0.075, 0.92), (0.03, 0.05, 0.03), "BrushedSteel")
    for x in (-hw + 0.03, hw - 0.03):
        for y in (-hd + 0.03, hd - 0.03):
            cab.box((x, y, CAB_H / 2), (0.06, 0.06, CAB_H), "BrushedSteel")
    leaf.box((0, 0, LIFT_DOOR_H / 2), (LEAF_W, LEAF_T, LIFT_DOOR_H), "BrushedSteel")
    leaf.box((0, 0, LIFT_DOOR_H / 2), (0.012, LEAF_T + 0.01, LIFT_DOOR_H - 0.2), "Fascia")
    return cab, leaf


def tower(m, lv4, lv5, spec, signs=None, lifts=None):
    """One stair tower. -> what the other builders need to know about it."""
    o, n = suites.at(lv4, spec["s"], 0.0)
    fr = Frame(o, n)
    z2, z4, z5, z6, zd = spec["z200"] + 0.01, lv4["floor_z"] + 0.01, lv5["floor_z"] + 0.01, Z_CONCOURSE + 0.01, spec["deck"]
    z45, z6d = (z4 + z5) / 2, (z6 + zd) / 2
    u_in, u_out = spec["wall"]
    lane_a, lane_b = (UA0, UA1), (UB0, UB1)
    p2 = pass2(z2, z4)
    lights, steps = [], []
    link = LINKS.get(spec["id"])
    zt = Z_LINK
    z0 = zt if link else z2                 # the well's floor
    # flights, bottom to top; N is the -v end, P the +v end
    runs = [(lane_a, z2, z4, -1), (lane_b, z4, z45, 1), (lane_a, z45, z5, -1), (lane_b, z5, z6, 1),
            (lane_a, z6, z6d, -1), (lane_b, z6d, zd, 1)]
    landings = [(z45, -1), (z6, -1), (zd, -1), (z4, 1), (z5, 1), (z6d, 1)]
    if link:
        h = (z2 - zt) / 4
        runs = [(lane_a, zt, zt + h, -1), (lane_b, zt + h, zt + 2 * h, 1), (lane_a, zt + 2 * h, zt + 3 * h, -1),
                (lane_b, zt + 3 * h, z2, 1)] + runs
        landings += [(z2, -1), (zt + 2 * h, -1), (zt + h, 1), (zt + 3 * h, 1)]
    for lane, za, zb, end in runs:
        steps.append(flight(fr, m, lane, za, zb, end))
    # landings (the lowest is the whole floor of the well)
    fr.box(m, (UA0, UB1), (-VE, VE), (z0 - 0.3, z0), "Concrete")
    for z, end in landings:
        fr.box(m, (UA0, UB1), (end * VF, end * VE), (z - SLAB, z), "Concrete")
        if z < zd:
            lamp(fr, m, (UA0 + UB1) / 2, end * (VF + LAND / 2), z - SLAB, lights)      # lights the landing below
    # the wall between the lanes, the well's walls with their doors
    fr.box(m, (UA1, UB0), (-VF, VF), (z0, zd + 1.1), "Plaster")
    dv = (VF + 0.10, VF + 0.10 + DOOR_W)
    holes = [(-VE, -VF, z2, z2 + p2), (dv[0], dv[1], z4, z4 + DOOR_H), (dv[0], dv[1], z5, z5 + DOOR_H)]
    signs = signs if signs is not None else []
    lower = lower_link(fr, m, link, zt, lights, signs) if link else None
    wall(fr, m, (UA0 - WALL, UA0), (-VE - WALL, VE + WALL), (z0 - 0.3, zd), holes, "Plaster")
    wall(fr, m, (UB1, UB1 + WALL), (-VE - WALL, VE + WALL), (z0 - 0.3, zd), [(-VE, -VF, z6, z6 + PASS6_H)], "Plaster")
    for end in (-1, 1):
        door = [(*END_DOOR, zt, zt + PASS_H)] if lower and lower["end"] == end else []
        if lower and lower["end"] == -end:                      # the elevator's door at the tunnel level
            door = [(*LIFT_END_DOOR, zt, zt + LIFT_DOOR_H)]
        wall(fr, m, (UA0 - WALL, UB1 + WALL), (min(end * VE, end * (VE + WALL)), max(end * VE, end * (VE + WALL))),
             (z0 - 0.3, zd), door, "Plaster", along="u")
    # at the 300 deck: a parapet round the opening, open where the top landing meets the deck
    for u in ((UA0 - WALL, UA0), (UB1, UB1 + WALL)):
        fr.box(m, u, (-VF, VE + WALL), (zd - 0.2, zd + 1.1), "Concrete")
    fr.box(m, (UA0 - WALL, UB1 + WALL), (VE, VE + WALL), (zd - 0.2, zd + 1.1), "Concrete")
    fr.box(m, (UA0, UA1), (-VF, -VF + 0.12), (zd - SLAB, zd + 1.1), "Concrete")
    # 200 concourse: a lined passage under the lower suites to the concourse's back edge
    ub = (spec["edge"] - 0.6, UA0 - WALL)
    fr.box(m, ub, (-VE, -VF), (z2 - SLAB, z2), "Concrete")
    for v in ((-VE - WALL, -VE), (-VF, -VF + WALL)):
        fr.box(m, (spec["edge"] + 0.15, ub[1]), v, (z2 - SLAB, z2 + p2 + 0.05), "Plaster")
    fr.box(m, (spec["edge"] + 0.15, ub[1]), (-VE - WALL, -VF + WALL), (z2 + p2, z2 + p2 + 0.05), "Plaster")
    lamp(fr, m, (ub[0] + ub[1]) / 2 + 0.5, -VE + LAND / 2, z2 + p2, lights)
    # suite levels: a threshold, jambs and a lintel between the well and the corridor's back wall
    doors = []
    for z, lv in ((z4, lv4), (z5, lv5)):
        fr.box(m, (14.02, UA0), dv, (z - 0.2, z + 0.002), "Tile")
        for v in ((dv[0] - 0.08, dv[0]), (dv[1], dv[1] + 0.08)):
            fr.box(m, (14.22, UA0 - WALL + 0.02), v, (z, z + DOOR_H), "BrushedSteel")
        fr.box(m, (14.22, UA0 - WALL + 0.02), (dv[0] - 0.08, dv[1] + 0.08), (z + DOOR_H, z + DOOR_H + 0.12), "BrushedSteel")
        doors.append({"level": lv["level"], "from": fr.p(14.2, dv[0]), "to": fr.p(14.2, dv[1]), "height": DOOR_H})
    # main concourse: a lined passage through the hall and both sheets of the concourse wall, with a lit portal
    uv = (UB1 + WALL, u_out + 0.25)
    fr.box(m, uv, (-VE, -VF), (z6 - 0.03, z6), "Tile")
    for v in ((-VE - WALL, -VE), (-VF, -VF + WALL)):
        fr.box(m, uv, v, (z6 - 0.03, z6 + PASS6_H + 0.2), "Plaster")
    fr.box(m, uv, (-VE - WALL, -VF + WALL), (z6 + PASS6_H, z6 + PASS6_H + 0.2), "Plaster")
    lamp(fr, m, (uv[0] + uv[1]) / 2, -VE + LAND / 2, z6 + PASS6_H, lights)
    for v in ((-VE - WALL - 0.25, -VE - WALL), (-VF + WALL, -VF + WALL + 0.25)):      # portal on the concourse side
        fr.box(m, (u_out + 0.02, u_out + 0.32), v, (z6 - 0.03, z6 + PASS6_H + 0.9), "Fascia")
    fr.box(m, (u_out + 0.02, u_out + 0.32), (-VE - WALL, -VF + WALL), (z6 + PASS6_H + 0.2, z6 + PASS6_H + 0.9), "Fascia")
    fr.box(m, (u_out + 0.32, u_out + 0.34), (-VE - WALL + 0.05, -VF + WALL - 0.05), (z6 + PASS6_H + 0.3, z6 + PASS6_H + 0.8), "CeilingLight")
    mid = fr.p(u_out, -VE + LAND / 2)
    # signs. On the concourse: over the door and on a blade across the flow (the towers that do not reach the lower
    # bowl point along the concourse to the one that does: toward = which way along v it is)
    vm, toward = -VE + LAND / 2, spec.get("toward", 0)
    way = "R" if toward > 0 else "L"                 # facing the wall, +v is on your right
    board(signs, "door_stairs_link" if link else f"door_stairs_{way}", fr.p(u_out + 0.345, vm, z6 + PASS6_H + 0.55), fr.n, 1.8, 0.5)
    if link:
        blade_sign(fr, m, signs, u_out, -VF + WALL + 0.40, z6 + 3.0, "blade_stairs_link", "blade_stairs_link", fr.t)
    else:
        blade_sign(fr, m, signs, u_out, -VF + WALL + 0.40, z6 + 3.0, "blade_ahead", "blade_stairs", -toward * fr.t)
    # on the 200 concourse: a header block over the passage
    fr.box(m, (spec["edge"] - 0.22, spec["edge"] + 0.15), (-VE - WALL, -VF + WALL), (z2 + p2 - 0.45, z2 + p2 + 0.2), "Fascia")
    board(signs, "door_stairs_link" if link else "door_stairs", fr.p(spec["edge"] - 0.245, vm, z2 + p2 - 0.22), -fr.n, 1.44, 0.4)
    # in the well: the level's name by each door, and at the concourse landing where the stair leads
    board(signs, "level_200_concourse", fr.p(UA0 + 0.02, vm, z2 + p2 + 0.22), fr.n, 1.2, 0.3)
    for q, key in ((z4, "level_suite_level_4"), (z5, "level_suite_level_5")):
        board(signs, key, fr.p(UA0 + 0.02, sum(dv) / 2, q + DOOR_H + 0.22), fr.n, 1.2, 0.3)
    board(signs, "level_main_concourse", fr.p(UB1 - 0.02, vm, z6 + PASS6_H + 0.22), -fr.n, 1.2, 0.3)
    board(signs, "well_dir_link" if link else "well_dir", fr.p((UA0 + UB1) / 2, -VE + 0.02, z6 + 1.70), fr.t, 1.4, 0.9)
    if lower:
        board(signs, "well_down", fr.p((UA0 + UB1) / 2, -VE + 0.02, z2 + 1.90), fr.t, 1.4, 0.45)
        e = lower["end"]
        board(signs, "to_bowl", fr.p(sum(END_DOOR) / 2, e * (VE - 0.02), zt + PASS_H + 0.25), -e * fr.t, 1.6, 0.4)
    # the sponsor's, StageVerse's and the tour's boards on the well's bare end walls (one over every landing) and
    # in the concourse passage
    uc = (UA0 + UB1) / 2
    ends = [(z, end) for z, end in landings if z < zd - 1.0]
    for i, (z, end) in enumerate(sorted(ends)):
        if lower and abs(z - zt) < 0.5:
            continue
        art = ("brand_obsidian", "brand_stageverse", "brand_tour", "brand_stageverse", "brand_obsidian", "brand_obsidian_v8")[i % 6]
        zb = z + (3.15 if (end < 0 and (abs(z - z6) < 0.1 or abs(z - z2) < 0.1)) else 2.35)     # over the lists of levels there
        if art in ("brand_tour", "brand_obsidian_v8"):
            brand(fr, m, signs, art, uc - 0.9, end * VE, zb, "v-" if end > 0 else "v+", scale=0.85)
            brand(fr, m, signs, "brand_stageverse_poster", uc + 0.9, end * VE, zb, "v-" if end > 0 else "v+", scale=0.85)
        else:
            brand(fr, m, signs, art, uc, end * VE, zb, "v-" if end > 0 else "v+", scale=1.25)
    run = uv[1] - uv[0] - 0.5
    um = (uv[0] + uv[1]) / 2 - 0.1
    brand(fr, m, signs, "brand_obsidian", um, -VE, z6 + 2.7, "v+", fit=run - 0.3)
    brand(fr, m, signs, "brand_stageverse", um, -VF, z6 + 2.7, "v-", fit=run - 0.3)
    gap = {"from_m": [round(q, 3) for q in fr.p(u_out, -VE - WALL - 0.25)], "to_m": [round(q, 3) for q in fr.p(u_out, -VF + WALL + 0.25)],
           "height_m": round(PASS6_H + 0.9, 2)}
    cuts = [fr.cut((UA0 - WALL - 0.02, UB1 + WALL + 0.02), (-VE - WALL - 0.02, VE + WALL + 0.02), (z2 - 0.35, zd + 0.3),
                   "stair well through the concourse slab and the 300 view deck"),
            fr.cut((UB1 + WALL - 0.05, u_out + 0.6), (-VE - 0.02, -VF + 0.02), (z6 + 0.02, z6 + PASS6_H + 0.02),
                   "door through the main concourse wall"),
            fr.cut((spec["edge"] - 0.3, UA0 - WALL), (-VE - 0.02, -VF + 0.02), (z2 + 0.04, z2 + p2 + 0.02),
                   "passage from the back of the 200 concourse")]
    levels = {}
    el = None
    if lower:
        cuts += lower["cuts"]
        levels["lower bowl"] = round(zt, 3)
        el = lift(fr, m, spec, -lower["end"], (zt, z2, z4, z5, z6, zd), lv4, lv5, lights, signs if signs is not None else [])
        cuts += el.pop("cuts")
        doors += el.pop("suite_doors")
        if lifts is not None:
            lifts.append(el)
    return {"id": spec["id"], "theta_deg": round(math.degrees(math.atan2(mid[1], mid[0])), 2),
            "origin_m": [round(float(q), 3) for q in fr.o], "out": [round(float(q), 4) for q in fr.n],
            "levels_m": {**levels, "200 concourse": round(z2, 3), "suite level 4": round(z4, 3), "suite level 5": round(z5, 3),
                         "main concourse": round(z6, 3), "300 level": round(zd, 3)},
            "steps": [f"{k} x {r * 100:.1f} cm" for k, r in steps],
            "concourse_door_m": [round(mid[0], 3), round(mid[1], 3), round(z6, 3)],
            "deck_landing_m": fr.p((UA0 + UB1) / 2, -VE + LAND / 2, zd),
            "wall_gap": gap, "lift": el,
            "lower_door_m": lower["door"] if lower else None, "portals": lower["portals"] if lower else [],
            "tunnels": lower["volumes"] if lower else [],
            "cuts": cuts, "doors": doors, "lights_m": [[round(q, 3) for q in p] for p in lights]}


def towers():
    seats = json.load(open(VENUE / "seats.json"))
    lv4, lv5 = suites.bays(seats)
    m = Mesh()
    signs, lifts = [], []
    by_side = {}
    for spec in TOWERS:                 # which way along the building the nearest tower with a lower link is
        by_side.setdefault(spec["id"][0], []).append(spec)
    for group in by_side.values():
        link = next((q for q in group if q["id"] in LINKS), None)
        for q in group:
            q["toward"] = 0 if link is None or q is link else (1 if link["s"] > q["s"] else -1)
    info = [tower(m, lv4, lv5, spec, signs, lifts) for spec in TOWERS]
    return m, info, signs, lifts


def sign_soup(signs, regions):
    """The signs as one mesh of lit faces, each showing its art from the atlas."""
    import circ_signs

    class Soup:
        def __init__(self):
            self.v, self.f, self.m, self.uv = [], [], [], []
    so = Soup()
    for b in signs:
        u0, v0, u1, v1 = circ_signs.uv_rect(regions[b["art"]])
        c, f = np.array(b["at_m"], float), np.array(b["facing"], float)
        r = np.array([-f[1], f[0], 0.0]) * b["w_m"] / 2            # the reader's right
        up = np.array([0.0, 0.0, b["h_m"] / 2])
        q = [c - r - up, c + r - up, c + r + up, c - r + up]
        t = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        for i, j, k in ((0, 1, 2), (0, 2, 3)):
            n = len(so.v)
            so.v += [q[i].tolist(), q[j].tolist(), q[k].tolist()]
            so.uv += [t[i], t[j], t[k]]
            so.f.append([n, n + 1, n + 2])
            so.m.append("CircSign")
    return so


PARTS = ("Glass2", "BowlFrame", "InteriorStructure", "InteriorGlass", "FieldSurround", "Ground")


def cut_parts(cuts):
    """Copies of the venue's parts (other than the bowl, which build_suite_assets.py re-cuts) that a cut goes
    through, with the cut made; and the interior glass without the panes that hang through the suites.
    -> [{"replaces", "file", "faces_cut"}]"""
    import bpy  # type: ignore
    import bmesh  # type: ignore
    import mesh_cut
    out = []
    for part in PARTS:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.fbx(filepath=str(VENUE / f"SM_Stadium_Main_{part}.fbx"))
        ob = next(o for o in bpy.data.objects if o.type == "MESH")
        bm = bmesh.new()
        bm.from_mesh(ob.data)
        mw = np.array(ob.matrix_world)
        n = mesh_cut.cut_bmesh(bm, mw, cuts)
        if part == "InteriorGlass":
            # the model's own glazing of the suite levels hangs through our suites at head height (0.7 to 4 m behind
            # their glass fronts): out it goes
            lv4 = suites.bays(json.load(open(VENUE / "seats.json")))[0]
            place = suites.zone(lv4)
            gone = []
            bm.faces.ensure_lookup_table()
            for f in bm.faces:
                W = np.array([list(v.co) for v in f.verts]) @ mw[:3, :3].T + mw[:3, 3]
                behind, ok = place(W)
                if W[:, 2].min() > lv4["floor_z"] - 1.6 and ((behind > 0.7) & (behind < 14.0) & ok).all():
                    gone.append(f)
            bmesh.ops.delete(bm, geom=gone, context="FACES")
            n += len(gone)
        if n:
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0005)
            bm.to_mesh(ob.data)
            ob.name = ob.data.name = f"SM_Stadium_Main_{part}_Circ"
            suites.bfa_export(ob, OUT / f"{ob.name}.fbx")
            out.append({"replaces": f"SM_Stadium_Main_{part}", "file": f"{ob.name}.fbx", "faces_cut": int(n)})
        bm.free()
    return out


def main() -> None:
    import bpy  # type: ignore
    OUT.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(REPO / "pipeline/obsidian"))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import blender_util as bu  # noqa: E402
    import circ_signs  # noqa: E402
    m, info, signs, lifts = towers()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, tris = bfa.to_blender("SM_Circ_Towers", m)
    suites.bfa_export(ob, OUT / "SM_Circ_Towers.fbx")
    slots = [q.name for q in ob.data.materials]
    parts = [{"file": "SM_Circ_Towers.fbx", "tris": int(tris), "slots": slots}]
    lift_files = {}
    for name, mesh in zip(("SM_Circ_LiftCab", "SM_Circ_LiftLeaf"), lift_parts()):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob, n = bfa.to_blender(name, mesh)
        suites.bfa_export(ob, OUT / f"{name}.fbx")
        lift_files[name] = {"file": f"{name}.fbx", "tris": int(n), "slots": [q.name for q in ob.data.materials]}
    import backstage  # noqa: E402
    bs_lights = []
    bs_mesh, bs_info, bs_cuts, bs_portals = backstage.build(bs_lights, signs)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, bs_tris = bfa.to_blender("SM_Circ_Backstage", bs_mesh)
    suites.bfa_export(ob, OUT / "SM_Circ_Backstage.fbx")
    parts.append({"file": "SM_Circ_Backstage.fbx", "tris": int(bs_tris), "slots": [q.name for q in ob.data.materials]})
    atlas, regions = circ_signs.build()
    atlas.save(OUT / "T_Circ_Signs.png", optimize=True)
    circ_signs.lace().save(OUT / "T_Circ_Lace.png", optimize=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = bu.to_object("SM_Circ_Signs", sign_soup(signs, regions), merge=0.0)
    bu.export(ob, OUT / "SM_Circ_Signs.fbx")
    cuts = [c for t in info for c in t["cuts"]] + bs_cuts
    swaps = cut_parts(cuts)
    data = {"venue": "Stadium_Main", "frame": "venue model metres; Unreal: (x, -y, z) * 100 at the venue actor",
            "parts": parts,
            "towers": info,
            "lifts": lifts,
            "backstage": bs_info,
            "lift_parts": {"cab": lift_files["SM_Circ_LiftCab"], "leaf": lift_files["SM_Circ_LiftLeaf"],
                           "cab_m": [CAB_W, CAB_D, CAB_H], "leaf_m": [LEAF_W, LEAF_T, LIFT_DOOR_H]},
            "sign_boards": {"file": "SM_Circ_Signs.fbx", "atlas": "T_Circ_Signs.png", "slot": "CircSign", "count": len(signs),
                            "boards": signs},
            "cuts": cuts,
            "doors": [d for t in info for d in t["doors"]],
            "portals": [p for t in info for p in t["portals"]] + bs_portals,
            "swaps": swaps,
            "signs": [],
            "keep_clear": [{"theta_deg": t["theta_deg"], "half_width_deg": 2.5} for t in info]
                          + [{"theta_deg": q["theta_deg"], "half_width_deg": 2.0} for q in lifts],
            "wall_gaps": [t["wall_gap"] for t in info] + [q["wall_gap"] for q in lifts],
            "lights_m": [p for t in info for p in t["lights_m"]] + bs_lights}
    DATA.write_text(json.dumps(data, indent=1) + "\n")
    print(f"SM_Circ_Towers: {len(info)} towers, {tris:,} triangles; " + ", ".join(f"{t['id']} at {t['theta_deg']:.0f} deg" for t in info))
    print(f"elevators: {', '.join(q['id'] for q in lifts)}; {len(signs)} signs")
    print(f"backstage: {len(bs_info['rooms'])} rooms, {bs_tris:,} triangles, {len(bs_lights)} lamps; the artist walks "
          f"{bs_info['walk_m']} m from the dressing room to the stage's centre mark")
    print("cut copies:", ", ".join(f"{q['replaces']} ({q['faces_cut']} faces)" for q in swaps) or "none")


if __name__ == "__main__":
    main()
