"""The concourse fit-out for Stadium_Main: colour, finishes, food and drink, signs, screens, light (Blender, bpy).

The stadium model's concourses are bare grey slabs. This builds what a real building has on them, sized and placed
from the survey of the model (survey_concourse.py):

  Level 6 main concourse (the 11 m high covered arcade around the whole building, z 33.08)
    - polished concrete floor finish with a wayfinding colour band per quadrant (north blue, east magenta, south
      teal, west amber), painted wall with a colour band and street-art murals, colour wraps on the 72 big columns,
      exposed galvanised duct, light lines and high-bay lights under the slab
    - along the long wall, every ~30 m: concession stands (eight invented brands, lit fascia sign, menu screens,
      mosaic counter with under-glow, pendants, queue rails), cocktail bars (bottle wall, bulb cluster, stools),
      restrooms; bins, ATMs, water stations between them; hanging wayfinding, poster totems, carts, planter benches
  300 level view decks (z 38.7): floor finish, light lines, hanging TV pairs, section numbers, wayfinding, carts, bins
  400 level open-air concourse (z 48.52): pole lights, totems, carts, planters, bins between the pod buildings
  People: where fans stand on the concourses (queues, bar, groups); Unreal fills them from the baked crowd.

Outputs unreal/SourceArt/Concourse/ (FBX kit, ring meshes in the venue frame, T_CC_*.png, concourse_manifest.json)
and content/venues/stadium_main/concourse.json (every vendor unit and ad face, for selling them).

  /tmp/claude-0/bpyenv/bin/python3.11 -I pipeline/concourse/build_concourse_assets.py [--preview out.png]
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "obsidian"))
import blender_util as bu  # noqa: E402
import concourse_art as art  # noqa: E402
from obsidian_car import Soup  # noqa: E402

OUT = REPO / "unreal/SourceArt/Concourse"
DATA = REPO / "content/venues/stadium_main/concourse.json"
SURVEY = HERE / "concourse_survey.json"
SEATS = REPO / "unreal/SourceArt/Venues/Stadium_Main/seats.json"
# what already stands on the Level 6 wall (theta, half width in degrees): merch stores, Obsidian showrooms
TAKEN = [(90.0, 6.0), (270.0, 6.0), (110.0, 7.0), (250.0, 7.0)]
# the stair towers' doors through that wall (pipeline/circulation): nothing stands in front of them, and the wall
# paint stops for them
CIRCULATION = REPO / "content/venues/stadium_main/circulation.json"
DOORS = []          # (theta from, theta to, height above the floor) of each gap in the paint
if CIRCULATION.exists():
    _c = json.load(open(CIRCULATION))
    TAKEN += [(q["theta_deg"] % 360, q["half_width_deg"]) for q in _c.get("keep_clear", [])]
    for _g in _c.get("wall_gaps", []):
        _a, _b = sorted(math.degrees(math.atan2(_g[k][1], _g[k][0])) % 360 for k in ("from_m", "to_m"))
        DOORS.append((_a, _b, _g["height_m"]))
UP = np.array([0.0, 0.0, 1.0])


def quadrant(th):
    th %= 360
    return "E" if 45 <= th < 135 else "N" if 135 <= th < 225 else "W" if 225 <= th < 315 else "S"


class Kit(Soup):
    """Triangle soup with a UV per corner: box projection (1 UV = 1 m) unless given."""

    def __init__(self):
        super().__init__()
        self.uv = []

    def tri(self, a, b, c, mat, uvs=None):
        super().tri(a, b, c, mat)
        if uvs is None:
            n = np.cross(np.subtract(b, a), np.subtract(c, a))
            ax = int(np.argmax(np.abs(n)))
            i, j = {0: (1, 2), 1: (0, 2), 2: (0, 1)}[ax]
            uvs = [(p[i], p[j]) for p in (a, b, c)]
        self.uv += list(uvs)

    def quad(self, a, b, c, d, mat, uvs=None):
        if uvs:
            self.tri(a, b, c, mat, [uvs[0], uvs[1], uvs[2]])
            self.tri(a, c, d, mat, [uvs[0], uvs[2], uvs[3]])
        else:
            self.tri(a, b, c, mat)
            self.tri(a, c, d, mat)

    def abox(self, lo, hi, mat, top=None, bottom=None, px=None, nx=None, py=None, ny=None):
        """Axis-aligned box lo..hi; a face can take its own material (top, bottom, px = +x face ...)."""
        (x0, y0, z0), (x1, y1, z1) = lo, hi
        p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        for q, m in (((0, 3, 2, 1), bottom), ((4, 5, 6, 7), top), ((0, 1, 5, 4), ny), ((1, 2, 6, 5), px),
                     ((2, 3, 7, 6), py), ((3, 0, 4, 7), nx)):
            self.quad(*(p[i] for i in q), m or mat)

    def vcyl(self, x, y, z0, z1, r, mat, seg=10, r1=None, caps=True):
        """Upright cylinder (or cone frustum when r1 is given: radius r at z0, r1 at z1)."""
        r1 = r if r1 is None else r1
        a = np.linspace(0, 2 * math.pi, seg + 1)
        for t0, t1 in zip(a[:-1], a[1:]):
            c0, s0, c1, s1 = math.cos(t0), math.sin(t0), math.cos(t1), math.sin(t1)
            self.quad((x + r * c0, y + r * s0, z0), (x + r * c1, y + r * s1, z0), (x + r1 * c1, y + r1 * s1, z1),
                      (x + r1 * c0, y + r1 * s0, z1), mat)
            if caps:
                if r1 > 1e-4:
                    self.tri((x, y, z1), (x + r1 * c0, y + r1 * s0, z1), (x + r1 * c1, y + r1 * s1, z1), mat)
                if r > 1e-4:
                    self.tri((x, y, z0), (x + r * c1, y + r * s1, z0), (x + r * c0, y + r * s0, z0), mat)

    def disc(self, x, y, z, r, mat, up=True, seg=10):
        a = np.linspace(0, 2 * math.pi, seg + 1)
        for t0, t1 in zip(a[:-1], a[1:]):
            p0, p1 = (x + r * math.cos(t0), y + r * math.sin(t0), z), (x + r * math.cos(t1), y + r * math.sin(t1), z)
            self.tri((x, y, z), p0, p1, mat) if up else self.tri((x, y, z), p1, p0, mat)

    def ball(self, c, r, mat):
        """A small lamp: an octahedron reads as a bulb at this size."""
        cx, cy, cz = c
        t, b = (cx, cy, cz + r), (cx, cy, cz - r)
        e = [(cx + r, cy, cz), (cx, cy + r, cz), (cx - r, cy, cz), (cx, cy - r, cz)]
        for i in range(4):
            self.tri(t, e[i], e[(i + 1) % 4], mat)
            self.tri(b, e[(i + 1) % 4], e[i], mat)

    def panel(self, centre, normal, width, height, region, mat="CCScreen"):
        """A flat upright sign showing an atlas region, facing the horizontal direction `normal` (nx, ny)."""
        u0, v0, u1, v1 = art.uv_rect(region)
        n = np.array([normal[0], normal[1], 0.0])
        n /= np.linalg.norm(n)
        right = np.array([-n[1], n[0], 0.0])
        c = np.asarray(centre, float)
        hw, hh = right * width / 2, UP * height / 2
        self.quad(c - hw - hh, c + hw - hh, c + hw + hh, c - hw + hh, mat, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])

    def add(self, other, R=None, t=(0, 0, 0)):
        """Append another kit, rotated by yaw R (3x3) and moved by t."""
        n = len(self.v)
        V = np.asarray(other.v, float)
        if R is not None:
            V = V @ np.asarray(R).T
        V = V + np.asarray(t, float)
        self.v += [tuple(p) for p in V]
        self.f += [(a + n, b + n, c + n) for a, b, c in other.f]
        self.m += other.m
        self.uv += other.uv


def yaw_matrix(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


# ---------------- the kit: modules that stand against the long wall (x = out into the concourse, y = along) ----------------
def stanchions(k, ys, xs, belt):
    for y in ys:
        for x in xs:
            k.vcyl(x, y, 0.0, 0.03, 0.16, "CCSteelDark", 10)
            k.vcyl(x, y, 0.03, 0.95, 0.028, "CCSteelDark", 8)
        k.abox((xs[0], y - 0.004, 0.86), (xs[-1], y + 0.004, 0.92), belt)


def pendant(k, x, y, z_top, z_bulb, shade, bulb="CCBulb"):
    k.vcyl(x, y, z_bulb + 0.12, z_top, 0.006, "CCBlack", 4, caps=False)
    if shade:
        k.vcyl(x, y, z_bulb - 0.02, z_bulb + 0.2, 0.17, shade, 10, r1=0.04, caps=False)
        k.disc(x, y, z_bulb + 0.2, 0.04, shade)
    else:
        k.vcyl(x, y, z_bulb + 0.05, z_bulb + 0.13, 0.022, "CCSteelDark", 6)
    k.ball((x, y, z_bulb), 0.055 if shade else 0.05, bulb)


def concession(brand):
    """A 12 m food stand: fascia sign, four menu screens, mosaic counter with under-glow, kitchen line, queue rails."""
    b = brand[0]
    acc = f"CCBrand_{b}"
    k = Kit()
    k.abox((0.0, -6.0, 0.0), (0.2, 6.0, 5.4), "CCTileWhite")
    for y0, y1 in ((-6.25, -6.0), (6.0, 6.25)):
        k.abox((0.0, y0, 0.0), (4.2, y1, 5.4), "CCCharcoal")
        k.abox((4.2, y0, 0.0), (4.5, y1, 3.6), acc)                 # end piers in the brand colour
    k.abox((0.2, -6.0, 0.0), (4.2, 6.0, 0.03), "CCRubber")
    k.abox((0.2, -6.0, 3.45), (4.9, 6.0, 3.6), "CCWhite")           # canopy
    k.abox((4.0, -6.25, 3.6), (4.5, 6.25, 4.9), acc)                # fascia
    k.panel((4.51, 0.0, 4.25), (1, 0), 9.6, 1.2, f"sign_{b}")
    k.abox((0.2, -6.25, 4.9), (4.2, 6.25, 5.4), "CCCharcoal")
    k.abox((4.5, -6.25, 3.56), (4.56, 6.25, 3.62), "CCGlowWarm")
    for y in np.linspace(-5.0, 5.0, 6):
        k.disc(4.7, y, 3.445, 0.09, "CCGlowWarm", up=False)
    # counter
    k.abox((3.3, -5.9, 0.0), (4.05, 5.9, 1.02), "CCMosaic", top="CCSteel")
    k.abox((3.2, -5.95, 1.02), (4.2, 5.95, 1.07), "CCSteel")
    k.abox((4.05, -5.9, 0.04), (4.08, 5.9, 0.10), "CCGlowWarm")
    k.abox((4.05, -5.9, 0.95), (4.08, 5.9, 0.99), "CCGlowWarm")
    for y in (-3.0, 0.0, 3.0):
        k.abox((3.95, y - 0.06, 1.07), (4.07, y + 0.06, 3.45), "CCSteelDark")
    for y in (-4.5, -1.5, 1.5, 4.5):                                # point-of-sale screens
        k.abox((3.92, y - 0.06, 1.07), (4.0, y + 0.06, 1.2), "CCSteelDark")
        k.abox((3.94, y - 0.17, 1.2), (3.98, y + 0.17, 1.44), "CCSteelDark", px="CCGlowCool")
    for i, y in enumerate((-4.5, -1.5, 1.5, 4.5)):                  # menu screens
        k.abox((0.2, y - 1.15, 2.1), (0.3, y + 1.15, 3.4), "CCBlack")
        k.panel((0.31, y, 2.75), (1, 0), 2.2, 1.24, f"menu_{b}_{'ab'[i % 2]}")
    # kitchen line
    k.abox((0.2, -4.4, 0.0), (0.95, 4.4, 0.92), "CCSteel")
    for y0, y1 in ((-5.9, -4.5), (4.5, 5.9)):
        k.abox((0.2, y0, 0.0), (1.0, y1, 2.02), "CCSteel", px="CCGlowCool")       # glass-door fridges
    k.abox((0.3, -1.0, 0.92), (0.8, 1.0, 1.5), "CCSteelDark", px=acc)             # drinks tower
    k.abox((1.9, -5.0, 0.0), (2.6, 5.0, 0.95), "CCSteel")                         # pass
    k.abox((1.9, -5.0, 1.42), (2.6, 5.0, 1.47), "CCSteel", bottom="CCGlowHeat")   # heat-lamp shelf
    for y in (-5.0, -2.5, 0.0, 2.5, 5.0):
        k.abox((2.22, y - 0.02, 0.95), (2.28, y + 0.02, 1.42), "CCSteel")
    for y in np.linspace(-5.0, 5.0, 5):
        pendant(k, 3.7, float(y), 3.45, 2.5, acc)
    stanchions(k, (-3.0, 0.0, 3.0), (5.0, 6.2, 7.4), acc)
    return k


def bar():
    """A 16 m cocktail bar: lit bottle wall, mosaic counter, taps, a cloud of bare bulbs, stools, two screens."""
    k = Kit()
    rng = random.Random(11)
    k.abox((0.0, -8.0, 0.0), (0.2, 8.0, 5.4), "CCWood")
    for y0, y1 in ((-8.25, -8.0), (8.0, 8.25)):
        k.abox((0.0, y0, 0.0), (5.0, y1, 5.4), "CCWood")
    k.abox((0.2, -8.0, 0.0), (5.0, 8.0, 0.03), "CCCharcoal")
    k.abox((0.2, -8.25, 3.6), (5.9, 8.25, 3.78), "CCWhite")
    k.abox((5.3, -8.25, 3.78), (5.9, 8.25, 4.95), "CCBrand_bar")
    k.panel((5.91, 0.0, 4.36), (1, 0), 9.2, 1.15, "sign_bar")
    k.abox((0.2, -8.25, 4.95), (5.3, 8.25, 5.4), "CCCharcoal")
    k.abox((5.9, -8.25, 3.60), (5.96, 8.25, 3.66), "CCGlowWarm")
    # counter
    k.abox((4.0, -7.6, 0.0), (4.75, 7.6, 1.07), "CCMosaic", top="CCSteel")
    k.abox((3.9, -7.65, 1.07), (4.95, 7.65, 1.12), "CCWhite")
    k.abox((4.75, -7.6, 0.03), (4.78, 7.6, 0.1), "CCGlowCool")
    k.abox((4.75, -7.6, 0.99), (4.78, 7.6, 1.04), "CCGlowCool")
    k.abox((4.9, -7.4, 0.2), (4.94, 7.4, 0.24), "CCSteel")           # foot rail
    # back bar: cabinet, three lit shelves of bottles
    k.abox((0.2, -7.6, 0.0), (0.9, 7.6, 0.95), "CCWood", top="CCSteel")
    k.abox((0.2, -7.6, 0.95), (0.24, 7.6, 2.3), "CCGlowAmber")
    bottles = ("CCBottleAmber", "CCBottleGreen", "CCBottleClear", "CCBottleAmber")
    for z in (1.2, 1.55, 1.9):
        k.abox((0.24, -7.4, z - 0.025), (0.55, 7.4, z), "CCGlowWarm")
        y = -7.2
        while y < 7.2:
            m = bottles[rng.randrange(4)]
            h = rng.uniform(0.18, 0.24)
            k.vcyl(0.4, y, z, z + h, 0.036, m, 6, caps=False)
            k.vcyl(0.4, y, z + h, z + h + 0.09, 0.036, m, 6, r1=0.013)
            y += rng.uniform(0.2, 0.34)
    for y, reg in ((-2.2, "tv_now"), (2.2, "tv_sponsor"), (-6.0, "menu_bar_a"), (6.0, "menu_bar_b")):
        k.abox((0.2, y - 1.05, 2.3), (0.3, y + 1.05, 3.5), "CCBlack")
        k.panel((0.31, y, 2.9), (1, 0), 2.0, 1.125, reg)
    for y in (-4.5, 0.0, 4.5):                                       # tap towers
        k.vcyl(4.3, y, 1.12, 1.5, 0.045, "CCSteel", 8)
        k.abox((4.26, y - 0.3, 1.46), (4.34, y + 0.3, 1.54), "CCSteel")
        for j, dy in enumerate((-0.22, -0.07, 0.07, 0.22)):
            k.abox((4.34, y + dy - 0.02, 1.5), (4.38, y + dy + 0.02, 1.72), bottles[j])
    for _ in range(26):                                              # bare-bulb cloud over the counter
        pendant(k, rng.uniform(4.0, 5.0), rng.uniform(-7.4, 7.4), 3.6, rng.uniform(2.35, 3.25), None)
    for y in np.linspace(-6.6, 6.6, 9):                              # stools
        k.vcyl(5.45, float(y), 0.0, 0.03, 0.2, "CCSteelDark", 10)
        k.vcyl(5.45, float(y), 0.03, 0.74, 0.03, "CCSteel", 6)
        k.vcyl(5.45, float(y), 0.74, 0.8, 0.19, "CCCharcoal", 10)
    return k


def restroom():
    """A 10 m restroom front: blue tile wall, two doorways, lit signs."""
    k = Kit()
    k.abox((0.0, -5.0, 0.0), (0.6, 5.0, 5.4), "CCBlueTile")
    for y, reg in ((-2.6, "rest_m"), (2.6, "rest_w")):
        k.abox((0.55, y - 1.1, 0.0), (0.62, y + 1.1, 2.5), "CCBlack")                 # the doorway, dark inside
        for yy in (y - 1.16, y + 1.1):
            k.abox((0.6, yy, 0.0), (0.68, yy + 0.06, 2.56), "CCSteel")
        k.abox((0.6, y - 1.16, 2.5), (0.68, y + 1.16, 2.56), "CCSteel")
        k.abox((0.6, y - 1.1, 2.6), (0.66, y + 1.1, 2.66), "CCGlowCool")
        k.abox((0.6, y - 0.5, 2.8), (0.64, y + 0.5, 3.8), "CCBlack")
        k.panel((0.65, y, 3.3), (1, 0), 0.96, 0.96, reg)
    k.abox((0.6, -1.7, 4.15), (0.64, 1.7, 5.05), "CCBlack")
    k.panel((0.65, 0.0, 4.6), (1, 0), 3.3, 0.825, "rest_all")
    k.abox((0.6, -5.0, 0.0), (0.66, 5.0, 0.12), "CCSteel")
    return k


def kiosk(kind):
    """A 2.6 m portable cart with a canopy and a lit sign each side (long axis = y, served from +x and -x)."""
    c = f"CCKiosk_{kind}"
    k = Kit()
    k.abox((-0.62, -1.3, 0.14), (0.62, 1.3, 0.98), c)
    k.abox((-0.7, -1.38, 0.98), (0.7, 1.38, 1.03), "CCSteel")
    for x in (-0.5, 0.5):
        for y in (-1.0, 1.0):
            k.abox((x - 0.05, y - 0.12, 0.0), (x + 0.05, y + 0.12, 0.24), "CCBlack")      # wheels
    for x in (-0.6, 0.6):
        for y in (-1.28, 1.28):
            k.vcyl(x, y, 1.03, 2.3, 0.022, "CCSteel", 6, caps=False)
    k.abox((-0.9, -1.5, 2.3), (0.9, 1.5, 2.4), c)
    k.abox((-0.04, -1.2, 2.4), (0.04, 1.2, 3.3), "CCBlack")
    k.panel((0.045, 0.0, 2.85), (1, 0), 2.3, 0.86, f"kiosk_{kind}")
    k.panel((-0.045, 0.0, 2.85), (-1, 0), 2.3, 0.86, f"kiosk_{kind}")
    k.abox((-0.9, -1.5, 2.27), (0.9, 1.5, 2.3), "CCGlowWarm")
    k.abox((-0.4, -1.0, 1.03), (0.4, 0.1, 1.6), "CCGlass")                                # warmer / display case
    k.abox((-0.3, -0.9, 1.05), (0.3, 0.0, 1.2), "CCGlowHeat")
    k.abox((-0.45, 0.35, 1.03), (0.45, 1.15, 1.35), "CCSteel", top="CCGlowCool")          # ice well
    return k


def bins():
    """Landfill, recycle, compost: three bins with coloured tops and labels front and back (front = +x)."""
    k = Kit()
    for i, kind in enumerate(("trash", "recycle", "compost")):
        y = (i - 1) * 0.66
        k.abox((-0.3, y - 0.3, 0.0), (0.3, y + 0.3, 1.0), "CCSteelDark")
        k.abox((-0.32, y - 0.32, 1.0), (0.32, y + 0.32, 1.1), f"CCLid_{kind}")
        k.abox((-0.15, y - 0.15, 1.1), (0.15, y + 0.15, 1.105), "CCBlack")
        k.panel((0.305, y, 0.56), (1, 0), 0.5, 0.667, f"bin_{kind}", "CCPrint")
        k.panel((-0.305, y, 0.56), (-1, 0), 0.5, 0.667, f"bin_{kind}", "CCPrint")
    return k


def totem(front, back):
    """A 3.1 m double-sided poster totem (faces +x and -x), lit header."""
    k = Kit()
    k.abox((-0.3, -0.75, 0.0), (0.3, 0.75, 0.12), "CCSteelDark")
    k.abox((-0.12, -0.62, 0.12), (0.12, 0.62, 3.1), "CCBlack")
    k.abox((-0.13, -0.62, 2.72), (0.13, 0.62, 2.78), "CCGlowWhite")
    for sx, reg in ((1, front), (-1, back)):
        k.panel((0.125 * sx, 0.0, 1.7), (sx, 0), 1.1, 1.65, f"poster_{reg}")
    return k


def planter():
    """A concrete planter with a clipped hedge and a slat bench on its +x side (long axis = y)."""
    k = Kit()
    k.abox((-0.5, -1.4, 0.0), (0.4, 1.4, 0.55), "CCPlanter", top="CCSoil")
    k.abox((-0.42, -1.3, 0.55), (0.32, 1.3, 1.05), "CCHedge")
    k.abox((-0.36, -1.22, 1.05), (0.26, 1.22, 1.2), "CCHedge")
    for j in range(5):
        k.abox((0.46 + j * 0.1, -1.4, 0.43), (0.54 + j * 0.1, 1.4, 0.47), "CCWood")
    for y in (-1.2, 0.0, 1.2):
        k.abox((0.44, y - 0.03, 0.0), (0.96, y + 0.03, 0.43), "CCSteelDark")
    return k


def way_sign(q, drop):
    """A hanging double-sided wayfinding blade, 4.2 m (faces +x and -x); origin at the sign centre, rods go up."""
    k = Kit()
    k.abox((-0.06, -2.15, -0.42), (0.06, 2.15, 0.42), "CCBlack")
    k.panel((0.065, 0.0, 0.0), (1, 0), 4.2, 0.7875, f"way_{q}_a")
    k.panel((-0.065, 0.0, 0.0), (-1, 0), 4.2, 0.7875, f"way_{q}_b")
    k.abox((-0.07, -2.15, -0.46), (0.07, 2.15, -0.42), f"CCGlow_{q}")
    for y in (-1.7, 1.7):
        k.vcyl(0.0, y, 0.42, drop, 0.018, "CCSteelDark", 6, caps=False)
    return k


def tv_pair(front, back):
    """Two screens back to back on a ceiling pole (faces +x and -x); origin where the pole meets the ceiling."""
    k = Kit()
    k.vcyl(0.0, 0.0, -1.25, 0.0, 0.03, "CCSteelDark", 8, caps=False)
    k.vcyl(0.0, 0.0, -0.03, 0.0, 0.12, "CCSteelDark", 10)
    k.abox((-0.07, -0.8, -2.1), (0.07, 0.8, -1.2), "CCBlack")
    for sx, reg in ((1, front), (-1, back)):
        k.panel((0.075 * sx, 0.0, -1.65), (sx, 0), 1.5, 0.84, f"tv_{reg}")
    return k


def wall_unit(reg, colour):
    """An ATM or a water station against the wall (front = +x)."""
    k = Kit()
    k.abox((0.0, -0.45, 0.0), (0.5, 0.45, 2.1), colour)
    k.panel((0.505, 0.0, 1.45), (1, 0), 0.8, 1.2, reg, "CCPrint")
    k.abox((0.5, -0.3, 0.75), (0.58, 0.3, 0.8), "CCSteel")
    k.abox((0.5, -0.45, 2.1), (0.56, 0.45, 2.16), "CCGlowCool")
    return k


def pole_light():
    """A 5.5 m pole with two LED heads, for the open-air upper concourse."""
    k = Kit()
    k.vcyl(0.0, 0.0, 0.0, 0.25, 0.16, "CCSteelDark", 10)
    k.vcyl(0.0, 0.0, 0.25, 5.5, 0.06, "CCSteelDark", 8, caps=False)
    for s in (-1, 1):
        k.abox((-0.09, min(0.0, s * 0.9), 5.42), (0.09, max(0.0, s * 0.9), 5.5), "CCSteelDark")
        k.abox((-0.16, s * 0.9 - 0.3, 5.36), (0.16, s * 0.9 + 0.3, 5.44), "CCSteelDark", bottom="CCGlowWhite")
    return k


# ---------------- the building: curves from the survey ----------------
class Level6:
    def __init__(self, sv):
        s = sv["level6"]
        self.z, self.ceil = s["z"], s["ceiling_z"]
        self.face = np.array(s["wall_face_r"])            # per 0.5 degree
        self.outer = np.array(s["outer_r"])               # per degree
        self.columns = s["columns"]
        # the wall is a polygon (a corner every ~10 degrees): follow its facets, or the corners poke through the paint
        self.face = self._smooth(self.face, 1)
        self.outer = self._smooth(self.outer, 3)
        th = np.arange(0, 360.0001, 0.25)
        P = np.array([self.wall(t) for t in th])
        self.s_th = th
        self.s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
        self.length = float(self.s[-1])

    @staticmethod
    def _smooth(a, w):
        n = len(a)
        return np.array([np.mean(a[[(i + k) % n for k in range(-w, w + 1)]]) for i in range(n)])

    def face_r(self, th):
        return float(np.interp(th % 360, np.arange(0, 360.5, 0.5), np.r_[self.face, self.face[0]]))

    def outer_r(self, th):
        return float(np.interp(th % 360, np.arange(0, 361, 1.0), np.r_[self.outer, self.outer[0]]))

    def wall(self, th, off=0.0):
        r = self.face_r(th) + off
        return np.array([r * math.cos(math.radians(th)), r * math.sin(math.radians(th))])

    def frame(self, th):
        """Wall point, unit tangent (increasing theta) and outward normal at theta."""
        a, b = self.wall(th - 0.2), self.wall(th + 0.2)
        t = (b - a) / np.linalg.norm(b - a)
        return self.wall(th), t, np.array([t[1], -t[0]])

    def theta_at(self, s):
        return float(np.interp(s % self.length, self.s, self.s_th))

    def s_at(self, th):
        return float(np.interp(th % 360, self.s_th, self.s))


def ring_floor(L, so):
    """Polished concrete over the arcade floor, a dark threshold at its outer edge and two colour bands."""
    z = L.z + 0.012
    ths = np.arange(0, 360, 0.5)
    for th in ths:
        t0, t1 = th, th + 0.5
        q = quadrant(th + 0.25)
        r0a, r0b = L.face_r(t0) + 0.03, L.face_r(t1) + 0.03
        r1a, r1b = L.outer_r(t0) + 0.6, L.outer_r(t1) + 0.6
        n = 5
        for i in range(n):
            fa, fb = i / n, (i + 1) / n
            P = lambda r, t, zz=z: (r * math.cos(math.radians(t)), r * math.sin(math.radians(t)), zz)  # noqa: E731
            so.quad(P(r0a + (r1a - r0a) * fa, t0), P(r0a + (r1a - r0a) * fb, t0), P(r0b + (r1b - r0b) * fb, t1),
                    P(r0b + (r1b - r0b) * fa, t1), "CCConcrete")
        for ra, rb, w, mat in ((r0a + 5.6, r0b + 5.6, 0.3, f"CCBand_{q}"), (r1a - 2.4, r1b - 2.4, 0.5, f"CCBand_{q}"),
                               (r1a - 0.35, r1b - 0.35, 0.35, "CCCharcoal")):
            so.quad(P(ra, t0, z + 0.004), P(ra + w, t0, z + 0.004), P(rb + w, t1, z + 0.004), P(rb, t1, z + 0.004), mat)


def ring_wall(L, so):
    """Paint on the long wall: charcoal base, light field, a colour band per quadrant, charcoal head. It stops for
    the stair towers' doors (up to the top of each portal)."""
    bands = ((0.0, 1.1, "CCCharcoal"), (1.1, 4.5, "CCWallLight"), (4.5, 4.86, None), (4.86, 5.58, "CCCharcoal"))
    marks = sorted(set(np.arange(0, 360.01, 0.5).round(4).tolist()) | {round(q, 4) for d in DOORS for q in d[:2]})
    for t0, t1 in zip(marks, marks[1:]):
        if t1 - t0 < 1e-3:
            continue
        a, b = L.wall(t0, 0.06), L.wall(t1, 0.06)
        q = quadrant((t0 + t1) / 2)
        door = max([d[2] for d in DOORS if d[0] - 1e-6 <= t0 and t1 <= d[1] + 1e-6], default=0.0)
        for z0, z1, mat in bands:
            z0 = max(z0, door)
            if z1 - z0 < 1e-3:
                continue
            so.quad((a[0], a[1], L.z + z0), (b[0], b[1], L.z + z0), (b[0], b[1], L.z + z1), (a[0], a[1], L.z + z1),
                    mat or f"CCBand_{q}")


def mural_panel(L, so, s_mid, q, width=12.0, height=3.0, base=1.25):
    """A street-art mural 12 m x 3 m on the curved wall, centred at arc position s_mid."""
    u0, v0, u1, v1 = art.uv_rect(f"mural_{q}")
    n = 96                                            # short steps: it must follow the painted wall, never dip behind it
    for i in range(n):
        f0, f1 = i / n, (i + 1) / n
        a = L.wall(L.theta_at(s_mid - width / 2 + width * f0), 0.12)
        b = L.wall(L.theta_at(s_mid - width / 2 + width * f1), 0.12)
        ua, ub = u0 + (u1 - u0) * f0, u0 + (u1 - u0) * f1
        z0, z1 = L.z + base, L.z + base + height
        so.quad((a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1), "CCMural",
                [(ua, v0), (ub, v0), (ub, v1), (ua, v1)])
    # a thin lit frame line over it
    for i in range(n):
        a = L.wall(L.theta_at(s_mid - width / 2 + width * i / n), 0.135)
        b = L.wall(L.theta_at(s_mid - width / 2 + width * (i + 1) / n), 0.135)
        z0, z1 = L.z + base + height + 0.06, L.z + base + height + 0.11
        so.quad((a[0], a[1], z0), (b[0], b[1], z0), (b[0], b[1], z1), (a[0], a[1], z1), f"CCGlow_{q}")


def tube(so, pts, r, mat, seg=12):
    """A round duct along a closed list of 3D points."""
    n = len(pts)
    rings = []
    for i in range(n):
        p, a, b = np.array(pts[i]), np.array(pts[i - 1]), np.array(pts[(i + 1) % n])
        t = (b - a) / np.linalg.norm(b - a)
        side = np.cross(UP, t)
        side /= np.linalg.norm(side)
        rings.append([p + r * (math.cos(w) * side + math.sin(w) * UP) for w in np.linspace(0, 2 * math.pi, seg + 1)[:-1]])
    for i in range(n):
        A, B = rings[i], rings[(i + 1) % n]
        for j in range(seg):
            so.quad(A[j], B[j], B[(j + 1) % seg], A[(j + 1) % seg], mat)


def ring_ceiling(L, so, lights):
    """Under the Level 6 slab: a galvanised supply duct, two LED light lines, high-bay lights (+ their light list)."""
    zc = L.ceil
    mid = lambda th: (L.face_r(th) + L.outer_r(th)) / 2  # noqa: E731
    P = lambda r, th, z: (r * math.cos(math.radians(th)), r * math.sin(math.radians(th)), z)  # noqa: E731
    for th in np.arange(0, 360, 1.0):                                  # sprayed dark soffit, right under the slab
        a0, a1 = P(L.face_r(th) + 0.03, th, zc - 0.03), P(L.outer_r(th) + 0.6, th, zc - 0.03)
        b0, b1 = P(L.face_r(th + 1) + 0.03, th + 1, zc - 0.03), P(L.outer_r(th + 1) + 0.6, th + 1, zc - 0.03)
        so.quad(a0, b0, b1, a1, "CCCeiling")                           # faces down
    tube(so, [P(mid(th) + 1.5, th, zc - 1.25) for th in np.arange(0, 360, 1.0)], 0.6, "CCDuct")
    for th in np.arange(0, 360, 4.0):                                  # duct straps and hangers
        r = mid(th) + 1.5
        for dr in (-0.62, 0.62):
            so.vcyl(*P(r + dr, th, 0)[:2], zc - 1.25, zc, 0.012, "CCSteelDark", 4, caps=False)
    tile = L.length / round(L.length / art.CHASE_M)                    # a whole number of runs: no seam
    for frac in (0.26, 0.80):                                          # light lines
        for th in np.arange(0, 360, 0.5):
            ra = L.face_r(th) + (L.outer_r(th) - L.face_r(th)) * frac
            rb = L.face_r(th + 0.5) + (L.outer_r(th + 0.5) - L.face_r(th + 0.5)) * frac
            z0, z1 = zc - 1.05, zc - 0.95
            a0, a1, b0, b1 = P(ra - 0.08, th, z0), P(ra + 0.08, th, z0), P(rb - 0.08, th + 0.5, z0), P(rb + 0.08, th + 0.5, z0)
            u0 = L.s_at(th) / tile                                     # the chase runs along the line
            u1 = (L.length if th + 0.5 >= 360 else L.s_at(th + 0.5)) / tile
            so.quad(a0, b0, b1, a1, "CCLedLine", [(u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)])   # faces down
            c0, c1, d0, d1 = P(ra - 0.09, th, z1), P(ra + 0.09, th, z1), P(rb - 0.09, th + 0.5, z1), P(rb + 0.09, th + 0.5, z1)
            so.quad(c0, c1, d1, d0, "CCBlack")
            so.quad(a0, c0, d0, b0, "CCBlack")
            so.quad(a1, b1, d1, c1, "CCBlack")
        for th in np.arange(0, 360, 6.0):
            r = L.face_r(th) + (L.outer_r(th) - L.face_r(th)) * frac
            so.vcyl(*P(r, th, 0)[:2], zc - 0.95, zc, 0.01, "CCSteelDark", 4, caps=False)
    s = 0.0
    while s < L.length - 6:                                            # high bays down the middle, every 13 m
        th = L.theta_at(s)
        x, y, _ = P(mid(th) - 2.5, th, 0)
        so.vcyl(x, y, zc - 2.2, zc, 0.012, "CCSteelDark", 4, caps=False)
        so.vcyl(x, y, zc - 2.55, zc - 2.2, 0.36, "CCSteelDark", 12, r1=0.1)
        so.disc(x, y, zc - 2.556, 0.33, "CCGlowWhite", up=False, seg=12)
        lights.append({"pos_m": [round(x, 2), round(y, 2), round(zc - 3.0, 2)], "cd": 2600, "radius_m": 20.0,
                       "color": [255, 238, 214]})
        s += 13.0


def column_wraps(L, so):
    """Colour wraps on the big perimeter columns: charcoal base, quadrant colour, white line."""
    for x, y, r in L.columns:
        q = quadrant(math.degrees(math.atan2(y, x)))
        for z0, z1, mat in ((0.0, 0.35, "CCCharcoal"), (0.35, 3.0, f"CCBand_{q}"), (3.0, 3.15, "CCWhite")):
            so.vcyl(x, y, L.z + z0, L.z + z1, r + 0.035, mat, 24, caps=False)


def led_fitout(L, so, slots):
    """The concourse's LED: a 1 m ribbon board along the head of the long wall wherever no stand or store covers it,
    and a ribbon band round every big column. Both show T_CC_Ribbon, scrolling. -> metres of ribbon, columns"""
    tile = L.length / round(L.length / art.RIBBON_M)
    covered = [(s0 - 0.6, s0 + w + 0.6) for s0, w, _ in slots] + [(L.s_at(t - w) - 0.6, L.s_at(t + w) + 0.6) for t, w in TAKEN]

    def free(a, b):
        for c0, c1 in covered:
            if c0 <= c1:
                if b > c0 and a < c1:
                    return False
            elif b > c0 or a < c1:
                return False
        return True

    z0, z1 = L.z + 4.5, L.z + 5.5
    step, run = 0.5, 0.0
    n = int(L.length / step)
    for i in range(n):
        a, b = i * L.length / n, (i + 1) * L.length / n
        if not free(a, b):
            continue
        run += b - a
        ta, tb = L.theta_at(a), L.theta_at(b) if i + 1 < n else L.theta_at(0.0)
        for off, lo, hi, mat in ((0.13, z0 - 0.07, z1 + 0.07, "CCBlack"), (0.16, z0, z1, "CCLedRibbon")):
            p, q = L.wall(ta, off), L.wall(tb, off)
            uv = [(a / tile, 0.0), (b / tile, 0.0), (b / tile, 1.0), (a / tile, 1.0)] if mat == "CCLedRibbon" else None
            so.quad((p[0], p[1], lo), (q[0], q[1], lo), (q[0], q[1], hi), (p[0], p[1], hi), mat, uv)
        p0, p1 = L.wall(ta, 0.13), L.wall(ta, 0.16)                      # the cabinet's top and bottom edges
        q0, q1 = L.wall(tb, 0.13), L.wall(tb, 0.16)
        so.quad((p0[0], p0[1], z1 + 0.07), (q0[0], q0[1], z1 + 0.07), (q1[0], q1[1], z1 + 0.07), (p1[0], p1[1], z1 + 0.07), "CCBlack")
        so.quad((p1[0], p1[1], z0 - 0.07), (q1[0], q1[1], z0 - 0.07), (q0[0], q0[1], z0 - 0.07), (p0[0], p0[1], z0 - 0.07), "CCBlack")
    seg = 24
    for k, (x, y, r) in enumerate(L.columns):
        rr, u_at = r + 0.06, (k * 0.37) % 1.0                            # each column shows a different part of the run
        for z_lo, z_hi, mat in ((3.22, 3.28, "CCBlack"), (3.28, 4.48, "CCLedColumn"), (4.48, 4.54, "CCBlack")):
            rad = rr if mat == "CCLedColumn" else rr + 0.02
            for j in range(seg):
                w0, w1 = 2 * math.pi * j / seg, 2 * math.pi * (j + 1) / seg
                a = (x + rad * math.cos(w0), y + rad * math.sin(w0))
                b = (x + rad * math.cos(w1), y + rad * math.sin(w1))
                u0, u1 = u_at + rr * w0 / tile * 1.2, u_at + rr * w1 / tile * 1.2   # the band is 1.2 m high: keep letters square
                uv = [(u0, 0.0), (u1, 0.0), (u1, 1.0), (u0, 1.0)] if mat == "CCLedColumn" else None
                so.quad((a[0], a[1], L.z + z_lo), (b[0], b[1], L.z + z_lo), (b[0], b[1], L.z + z_hi), (a[0], a[1], L.z + z_hi), mat, uv)
    return run, len(L.columns)


def digits_sign(so, c, normal, number, height=0.55):
    """A hung section-number sign, both faces, built from the digit strip (and SECTION over it)."""
    n = np.array([normal[0], normal[1], 0.0])
    n /= np.linalg.norm(n)
    c = np.asarray(c, float)
    txt = str(number)
    cw = height * 128 / 192
    w = cw * len(txt) + 0.2
    right = np.array([-n[1], n[0], 0.0])
    d0, d1 = c - right * w / 2 - UP * (height / 2 + 0.3), c + right * w / 2 + UP * (height / 2 + 0.08)
    for sgn in (1, -1):
        nn, rr = n * sgn, right * sgn
        o = c + nn * 0.045
        a, b = o - rr * w / 2 - UP * (height / 2 + 0.3), o + rr * w / 2 + UP * (height / 2 + 0.08)
        so.quad(a, a + rr * w, b, b - rr * w, "CCBlack")
        x0, y0, x1, y1 = art.REGIONS["digits"]
        for i, ch in enumerate(txt):
            k = int(ch)
            u0, u1 = (x0 + 128 * k + 6) / art.SIZE, (x0 + 128 * (k + 1) - 6) / art.SIZE
            v0, v1 = 1 - (y1 - 2) / art.SIZE, 1 - (y0 + 2) / art.SIZE
            p = o + nn * 0.004 + rr * (-w / 2 + 0.1 + cw * i) - UP * (height / 2)
            so.quad(p, p + rr * cw, p + rr * cw + UP * height, p + UP * height, "CCScreen",
                    [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        u0, v0, u1, v1 = art.uv_rect("sec_label")
        lw = min(w - 0.1, 0.24 * 512 / 96)
        p = o + nn * 0.004 - rr * lw / 2 - UP * (height / 2 + 0.27)
        so.quad(p, p + rr * lw, p + rr * lw + UP * 0.2, p + UP * 0.2, "CCScreen", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
    del d0, d1
    so.vcyl(c[0], c[1], c[2] + height / 2 + 0.08, c[2] + height / 2 + 0.9, 0.015, "CCSteelDark", 4, caps=False)


# ---------------- layout ----------------
def layout_level6(L, place, lights, people, units, ads, wall, rng):
    """Walk the long wall and set a unit every ~30 m (skipping what already stands there); dress the gaps."""
    blocked = [(L.s_at(t - w), L.s_at(t + w)) for t, w in TAKEN]

    def free(s0, s1):
        for a, b in blocked:
            if a <= b:
                if s1 > a and s0 < b:
                    return False
            elif s1 > a or s0 < b:
                return False
        return True

    order = ["grill", "tacos", "rest", "brews", "bar", "pizza", "sweet", "rest", "dogs", "coffee", "bar"]
    widths = {"bar": 16.0, "rest": 10.0}
    brands = {b[0]: b for b in art.BRANDS}
    s, i, n_unit = 4.0, 0, 0
    slots = []
    while s < L.length - 26.0:
        kind = order[i % len(order)]
        w = widths.get(kind, 12.0)
        if not free(s - 1.0, s + w + 1.0):
            s += 4.0
            continue
        slots.append((s, w, kind))
        s += w + 18.0
        i += 1
    for j, (s0, w, kind) in enumerate(slots):
        sc = s0 + w / 2
        th = L.theta_at(sc)
        p, t, n = L.frame(th)
        # stand off so the flat back clears the curved wall across the unit's width
        sag = max(float(np.dot(L.wall(L.theta_at(sc + d)) - p, n)) for d in (-w / 2, -w / 4, 0, w / 4, w / 2))
        o = p + n * (sag + 0.06)
        yaw = math.degrees(math.atan2(n[1], n[0]))
        q = quadrant(th)
        n_unit += 1
        uid = f"L6-{q}-{n_unit:02d}"
        mesh = {"rest": "SM_CC_Restroom", "bar": "SM_CC_Bar"}.get(kind, f"SM_CC_Concession_{kind}")
        place.append({"id": uid, "mesh": mesh, "pos_m": [round(o[0], 3), round(o[1], 3), L.z], "yaw_deg": round(yaw, 2),
                      "solid": True})
        G = lambda lx, ly, lz=0.0: [round(float(o[0] + n[0] * lx + t[0] * ly), 2),  # noqa: E731
                                    round(float(o[1] + n[1] * lx + t[1] * ly), 2), round(L.z + lz, 2)]
        if kind != "rest":
            name = brands[kind][1]
            units.append({"id": uid, "level": 6, "quadrant": q, "type": "bar" if kind == "bar" else "concession",
                          "brand": name, "width_m": w, "theta_deg": round(th, 1), "pos_m": G(0, 0), "for_sale": True})
            depth = 5.0 if kind == "bar" else 4.2
            lights.append({"pos_m": G(depth - 1.8, 0.0, 3.0), "cd": 900, "radius_m": 11.0, "color": [255, 226, 190]})
            lights.append({"pos_m": G(depth + 2.2, 0.0, 3.3), "cd": 700, "radius_m": 10.0, "color": [255, 232, 204]})
            for ly in np.linspace(-w / 2 + 2.2, w / 2 - 2.2, 3):                  # staff behind the counter
                people.append(G(depth - 1.4 if kind == "bar" else depth - 1.5, float(ly) + rng.uniform(-0.5, 0.5)) + [yaw])
            if kind == "bar":
                for ly in np.linspace(-6.6, 6.6, 9):
                    if rng.random() < 0.75:
                        people.append(G(5.75 + rng.uniform(0, 0.25), float(ly) + 0.45) + [yaw + 180 + rng.uniform(-25, 25)])
            else:
                for lane in (-4.5, -1.5, 1.5, 4.5):                               # queues between the rails
                    for kq in range(rng.randrange(1, 6)):
                        people.append(G(4.75 + kq * 0.75 + rng.uniform(-0.1, 0.1), lane + rng.uniform(-0.25, 0.25))
                                      + [yaw + 180 + rng.uniform(-18, 18)])
        else:
            lights.append({"pos_m": G(2.5, 0.0, 3.2), "cd": 700, "radius_m": 10.0, "color": [214, 232, 255]})
        # the gap after this unit: bins, an ATM or water, a mural, a totem, a hanging blade, a cart, loose groups
        gap_s0 = s0 + w
        gap_len = (slots[j + 1][0] if j + 1 < len(slots) else L.length + slots[0][0]) - gap_s0
        if gap_len < 8.0 or not free(gap_s0, gap_s0 + min(gap_len, 18.0)):
            continue
        gap_len = min(gap_len, 18.0)

        def at(sg, off, face_in=False):
            thg = L.theta_at(sg)
            pg, tg, ng = L.frame(thg)
            pp = pg + ng * off
            return pp, tg, ng, math.degrees(math.atan2(ng[1], ng[0]))

        pp, _tg, _ng, yw = at(gap_s0 + 1.6, 0.42)
        place.append({"mesh": "SM_CC_Bins", "pos_m": [round(pp[0], 3), round(pp[1], 3), L.z], "yaw_deg": round(yw, 2), "solid": True})
        pp, _tg, _ng, yw = at(gap_s0 + gap_len - 1.3, 0.1)
        place.append({"mesh": "SM_CC_ATM" if j % 2 else "SM_CC_Water", "pos_m": [round(pp[0], 3), round(pp[1], 3), L.z],
                      "yaw_deg": round(yw, 2), "solid": True})
        if gap_len >= 16.0:
            sm = gap_s0 + gap_len / 2
            mural_panel(L, wall, sm, quadrant(L.theta_at(sm)))
            ads.append({"id": f"L6-MURAL-{j + 1:02d}", "type": "mural 12 x 3 m", "level": 6, "theta_deg": round(L.theta_at(sm), 1),
                        "for_sale": True})
        sm = gap_s0 + gap_len / 2
        pp, tg, ng, yw = at(sm, 8.5)
        tyaw = math.degrees(math.atan2(tg[1], tg[0]))
        place.append({"mesh": f"SM_CC_Totem_{j % 3}", "pos_m": [round(pp[0], 3), round(pp[1], 3), L.z], "yaw_deg": round(tyaw, 2),
                      "solid": True})
        ads.append({"id": f"L6-TOTEM-{j + 1:02d}", "type": "totem, 2 faces 1.1 x 1.65 m", "level": 6,
                    "theta_deg": round(L.theta_at(sm), 1), "for_sale": True})
        place.append({"mesh": f"SM_CC_Way_{quadrant(L.theta_at(sm))}", "pos_m": [round(pp[0] + ng[0] * 1.5, 3), round(pp[1] + ng[1] * 1.5, 3),
                                                                                  round(L.ceil - 5.6, 3)],
                      "yaw_deg": round(tyaw, 2), "solid": False})
        if j % 2 == 0:
            band = L.outer_r(L.theta_at(sc)) - L.face_r(L.theta_at(sc))
            pk, tk, nk, _ = at(sc, min(13.5, band - 5.0))
            kk = art.KIOSKS[(j // 2) % 3][0]
            kyaw = math.degrees(math.atan2(nk[1], nk[0]))
            place.append({"id": f"L6-CART-{j // 2 + 1:02d}", "mesh": f"SM_CC_Kiosk_{kk}", "pos_m": [round(pk[0], 3), round(pk[1], 3), L.z],
                          "yaw_deg": round(kyaw, 2), "solid": True})
            units.append({"id": f"L6-CART-{j // 2 + 1:02d}", "level": 6, "quadrant": quadrant(L.theta_at(sc)), "type": "cart",
                          "brand": art.KIOSKS[(j // 2) % 3][1].title(), "width_m": 2.6, "theta_deg": round(L.theta_at(sc), 1),
                          "pos_m": [round(pk[0], 2), round(pk[1], 2), L.z], "for_sale": True})
            lights.append({"pos_m": [round(pk[0], 2), round(pk[1], 2), L.z + 2.1], "cd": 250, "radius_m": 6.0, "color": [255, 220, 170]})
            for sx in (-1, 1):
                people.append([round(pk[0] + nk[0] * 1.3 * sx + tk[0] * rng.uniform(-0.6, 0.6), 2),
                               round(pk[1] + nk[1] * 1.3 * sx + tk[1] * rng.uniform(-0.6, 0.6), 2), L.z,
                               kyaw + (180 if sx > 0 else 0)])
        for _ in range(3):                                                        # groups standing and talking
            sg = gap_s0 + rng.uniform(0, gap_len)
            pg, tg2, ng2, _ = at(sg, rng.uniform(4.0, 14.0))
            m = rng.randrange(2, 5)
            for a in range(m):
                ang = 2 * math.pi * a / m + rng.uniform(-0.3, 0.3)
                rad = rng.uniform(0.55, 0.8)
                people.append([round(pg[0] + rad * math.cos(ang), 2), round(pg[1] + rad * math.sin(ang), 2), L.z,
                               math.degrees(ang) + 180 + rng.uniform(-20, 20)])
    # planter benches between the big columns, facing in
    cols = L.columns
    for i in range(0, len(cols), 2):
        a, b = np.array(cols[i][:2]), np.array(cols[(i + 1) % len(cols)][:2])
        m = (a + b) / 2
        if np.linalg.norm(a - b) > 20:
            continue
        rad = m / np.linalg.norm(m)
        p = m - rad * 3.4
        place.append({"mesh": "SM_CC_Planter", "pos_m": [round(p[0], 3), round(p[1], 3), L.z],
                      "yaw_deg": round(math.degrees(math.atan2(-rad[1], -rad[0])), 2), "solid": True})
    return slots


def arcs(runs, least_width=8.0):
    """Group the degrees that have a walkable run at least `least_width` wide into arcs -> [[(theta, r0, r1)]]."""
    best = {}
    for k, rr in runs.items():
        wide = [r for r in rr if r[1] - r[0] >= least_width]
        if wide:
            r = max(wide, key=lambda x: x[1] - x[0])
            best[int(k)] = (r[0], r[1])
    out, cur = [], []
    start = next((i for i in range(360) if i not in best), 0)
    for d in range(360):
        i = (start + d) % 360
        if i in best:
            cur.append((i, *best[i]))
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return [a for a in out if len(a) >= 8]


def level300(sv, so, place, lights, people, units, rng):
    """The four view decks on the 300 level: finish, light line, TV pairs, section numbers, blades, carts, bins."""
    z = sv["level300"]["z"]
    ceil = sv["level6"]["ceiling_z"]
    seats = json.load(open(SEATS))
    secs = [(s["id"], math.degrees(math.atan2(s["centre_m"][1], s["centre_m"][0])) % 360) for s in seats["sections"]
            if s["tier"] == "300 level"]
    P = lambda r, th, zz: (r * math.cos(math.radians(th)), r * math.sin(math.radians(th)), zz)  # noqa: E731
    n_cart = 0
    for arc in arcs(sv["level300"]["runs"]):
        th0 = arc[0][0]
        ths = [th0 + i for i in range(len(arc))]
        r0 = np.array([a[1] for a in arc]) + 0.4
        r1 = np.array([a[2] for a in arc]) - 0.4
        for i in range(len(arc) - 1):
            q = quadrant(ths[i])
            for f0, f1 in ((0.0, 0.5), (0.5, 1.0)):
                so.quad(P(r0[i] + (r1[i] - r0[i]) * f0, ths[i], z + 0.012), P(r0[i] + (r1[i] - r0[i]) * f1, ths[i], z + 0.012),
                        P(r0[i + 1] + (r1[i + 1] - r0[i + 1]) * f1, ths[i + 1], z + 0.012),
                        P(r0[i + 1] + (r1[i + 1] - r0[i + 1]) * f0, ths[i + 1], z + 0.012), "CCConcrete")
            so.quad(P(r1[i] - 1.4, ths[i], z + 0.016), P(r1[i] - 1.0, ths[i], z + 0.016), P(r1[i + 1] - 1.0, ths[i + 1], z + 0.016),
                    P(r1[i + 1] - 1.4, ths[i + 1], z + 0.016), f"CCBand_{q}")
            rm, rn = (r0[i] + r1[i]) / 2, (r0[i + 1] + r1[i + 1]) / 2          # light line under the slab
            zl = ceil - 0.5
            so.quad(P(rm - 0.07, ths[i], zl), P(rn - 0.07, ths[i + 1], zl), P(rn + 0.07, ths[i + 1], zl), P(rm + 0.07, ths[i], zl),
                    "CCGlowWhite")
        mid_r = lambda th: float(np.interp(th, ths, (r0 + r1) / 2))  # noqa: E731
        length = math.radians(len(arc)) * float(np.mean((r0 + r1) / 2))
        step = math.degrees(1.0 / float(np.mean((r0 + r1) / 2)))               # degrees per metre
        s, j = 4.0, 0
        while s < length - 4.0:
            th = ths[0] + s * step
            rm = mid_r(th)
            x, y, _ = P(rm - 3.0, th, 0)
            tyaw = th + 90.0
            if j % 5 == 2:
                place.append({"mesh": f"SM_CC_WayLow_{quadrant(th)}", "pos_m": [round(x, 3), round(y, 3), round(z + 3.75, 3)],
                              "yaw_deg": round(tyaw, 2), "solid": False})
            else:
                place.append({"mesh": f"SM_CC_TVPair_{j % 2}", "pos_m": [round(x, 3), round(y, 3), round(ceil - 0.02, 3)],
                              "yaw_deg": round(tyaw, 2), "solid": False})
            lights.append({"pos_m": [round(P(rm, th, 0)[0], 2), round(P(rm, th, 0)[1], 2), round(ceil - 1.0, 2)], "cd": 900,
                           "radius_m": 12.0, "color": [255, 240, 220]})
            if j % 4 == 1:
                ro = float(np.interp(th, ths, r1))
                xb, yb, _ = P(ro - 0.7, th, 0)
                place.append({"mesh": "SM_CC_Bins", "pos_m": [round(xb, 3), round(yb, 3), z], "yaw_deg": round(th + 180.0, 2), "solid": True})
            if j % 6 == 3:
                ro = float(np.interp(th, ths, r1))
                xk, yk, _ = P(ro - 2.6, th, 0)
                n_cart += 1
                kk = art.KIOSKS[n_cart % 3]
                place.append({"id": f"L300-CART-{n_cart:02d}", "mesh": f"SM_CC_Kiosk_{kk[0]}", "pos_m": [round(xk, 3), round(yk, 3), z],
                              "yaw_deg": round(th, 2), "solid": True})
                units.append({"id": f"L300-CART-{n_cart:02d}", "level": "300", "quadrant": quadrant(th), "type": "cart",
                              "brand": kk[1].title(), "width_m": 2.6, "theta_deg": round(th, 1), "pos_m": [round(xk, 2), round(yk, 2), z],
                              "for_sale": True})
                people.append([round(P(ro - 4.0, th, 0)[0], 2), round(P(ro - 4.0, th, 0)[1], 2), z, th])
            if rng.random() < 0.6:                                             # people watching the show from the deck
                ri = float(np.interp(th, ths, r0))
                for _ in range(rng.randrange(1, 4)):
                    tt = th + rng.uniform(-2.0, 2.0) * step
                    xp, yp, _ = P(ri + rng.uniform(0.8, 2.2), tt, 0)
                    people.append([round(xp, 2), round(yp, 2), z, tt + 180 + rng.uniform(-15, 15)])
            s += 9.0
            j += 1
        for sid, th in secs:                                                    # a number over the way into each section
            d = (th - ths[0]) % 360
            if d < len(arc) - 1 and sid.isdigit():
                ri = float(np.interp(ths[0] + d, ths, r0))
                digits_sign(so, P(ri + 1.2, ths[0] + d, ceil - 1.75), (math.cos(math.radians(th)), math.sin(math.radians(th))), sid)


def level400(sv, place, lights, people, units, ads, rng):
    """The open-air upper concourse: pole lights, totems, carts, planters and bins in the open between the pods."""
    z = sv["level400"]["z"]
    runs = sv["level400"]["runs"]

    def open_run(th):
        rr = [r for r in runs.get(str(int(th) % 360), []) if not r[2] and r[1] - r[0] >= 9.0]
        return max(rr, key=lambda r: r[1] - r[0]) if rr else None

    def spot(th, frac):
        ok = [open_run(th + d) for d in (-1, 0, 1)]
        if any(o is None for o in ok):
            return None
        lo, hi = max(o[0] for o in ok) + 2.0, min(o[1] for o in ok) - 2.0
        if hi - lo < 3.0:
            return None
        r = lo + (hi - lo) * frac
        return r * math.cos(math.radians(th)), r * math.sin(math.radians(th))

    n_pole = n_cart = 0
    for th in range(0, 360, 6):
        p = spot(th, 0.5)
        if p is None:
            continue
        n_pole += 1
        place.append({"mesh": "SM_CC_PoleLight", "pos_m": [round(p[0], 3), round(p[1], 3), z], "yaw_deg": float(th), "solid": True})
        for sgn in (-1, 1):                               # one light under each head (the heads sit 0.9 m along the ring)
            lx = p[0] - sgn * 0.9 * math.sin(math.radians(th))
            ly = p[1] + sgn * 0.9 * math.cos(math.radians(th))
            lights.append({"pos_m": [round(lx, 2), round(ly, 2), z + 5.1], "cd": 1800, "radius_m": 20.0, "color": [236, 240, 255]})
        k = th // 6
        p2 = spot(th + 3, 0.3)
        if p2 is None:
            continue
        if k % 4 == 0:
            place.append({"mesh": f"SM_CC_Totem_{k % 3}", "pos_m": [round(p2[0], 3), round(p2[1], 3), z], "yaw_deg": float(th + 93), "solid": True})
            ads.append({"id": f"L400-TOTEM-{k:02d}", "type": "totem, 2 faces 1.1 x 1.65 m", "level": "400", "theta_deg": th + 3, "for_sale": True})
        elif k % 4 == 1:
            n_cart += 1
            kk = art.KIOSKS[n_cart % 3]
            place.append({"id": f"L400-CART-{n_cart:02d}", "mesh": f"SM_CC_Kiosk_{kk[0]}", "pos_m": [round(p2[0], 3), round(p2[1], 3), z],
                          "yaw_deg": float(th + 3), "solid": True})
            units.append({"id": f"L400-CART-{n_cart:02d}", "level": "400", "quadrant": quadrant(th), "type": "cart", "brand": kk[1].title(),
                          "width_m": 2.6, "theta_deg": th + 3, "pos_m": [round(p2[0], 2), round(p2[1], 2), z], "for_sale": True})
            lights.append({"pos_m": [round(p2[0], 2), round(p2[1], 2), z + 2.1], "cd": 250, "radius_m": 6.0, "color": [255, 220, 170]})
            c, s = math.cos(math.radians(th + 3)), math.sin(math.radians(th + 3))
            for sx in (-1, 1):
                people.append([round(p2[0] + c * 1.4 * sx, 2), round(p2[1] + s * 1.4 * sx, 2), z, th + 3 + (180 if sx > 0 else 0)])
        elif k % 4 == 2:
            place.append({"mesh": "SM_CC_Planter", "pos_m": [round(p2[0], 3), round(p2[1], 3), z], "yaw_deg": float(th + 183), "solid": True})
        else:
            place.append({"mesh": "SM_CC_Bins", "pos_m": [round(p2[0], 3), round(p2[1], 3), z], "yaw_deg": float(th + 183), "solid": True})
        p3 = spot(th + 2, rng.uniform(0.55, 0.9))
        if p3 is not None and rng.random() < 0.8:
            m = rng.randrange(2, 5)
            for a in range(m):
                ang = 2 * math.pi * a / m + rng.uniform(-0.3, 0.3)
                people.append([round(p3[0] + 0.7 * math.cos(ang), 2), round(p3[1] + 0.7 * math.sin(ang), 2), z,
                               math.degrees(ang) + 180 + rng.uniform(-20, 20)])
    return n_pole


# ---------------- build ----------------
def kit_parts():
    parts = {}
    for b in art.BRANDS:
        if b[0] != "bar":
            parts[f"SM_CC_Concession_{b[0]}"] = concession(b)
    parts["SM_CC_Bar"] = bar()
    parts["SM_CC_Restroom"] = restroom()
    for k in art.KIOSKS:
        parts[f"SM_CC_Kiosk_{k[0]}"] = kiosk(k[0])
    parts["SM_CC_Bins"] = bins()
    for i, (a, b) in enumerate((("tour", "obsidian"), ("merch", "single"), ("stageverse", "golden"))):
        parts[f"SM_CC_Totem_{i}"] = totem(a, b)
    parts["SM_CC_Planter"] = planter()
    for q in art.QUADS:
        parts[f"SM_CC_Way_{q}"] = way_sign(q, 5.6)
        parts[f"SM_CC_WayLow_{q}"] = way_sign(q, 1.8)
    parts["SM_CC_TVPair_0"] = tv_pair("now", "times")
    parts["SM_CC_TVPair_1"] = tv_pair("sponsor", "merch")
    parts["SM_CC_ATM"] = wall_unit("atm", "CCSteelDark")
    parts["SM_CC_Water"] = wall_unit("water", "CCSteel")
    parts["SM_CC_PoleLight"] = pole_light()
    return parts


def materials():
    """Every material slot the kit uses -> how it looks (sRGB 0-255). The Unreal script and the preview both read this."""
    m = {}

    def flat(n, c, rough=0.6, metal=0.0):
        m[n] = {"kind": "flat", "color": list(c), "rough": rough, "metal": metal}

    def glow(n, c, strength):
        m[n] = {"kind": "glow", "color": list(c), "strength": strength}

    def glass(n, c, opacity):
        m[n] = {"kind": "glass", "color": list(c), "opacity": opacity}

    def tex(n, t, tile, rough, metal=0.0, tint=(255, 255, 255)):
        m[n] = {"kind": "tex", "tex": t, "tile_m": tile, "rough": rough, "metal": metal, "color": list(tint)}

    tex("CCConcrete", "T_CC_Concrete", 6.0, 0.24)
    tex("CCMosaic", "T_CC_Mosaic", 0.8, 0.22, 0.7)
    tex("CCWood", "T_CC_Wood", 1.0, 0.5)
    tex("CCCeiling", "T_CC_Ceiling", 4.0, 0.95)
    flat("CCCharcoal", (38, 38, 42), 0.7)
    flat("CCWallLight", (228, 224, 216), 0.78)
    flat("CCWhite", (242, 242, 240), 0.4)
    flat("CCSteel", (196, 198, 202), 0.3, 1.0)
    flat("CCSteelDark", (64, 66, 70), 0.42, 0.9)
    flat("CCBlack", (14, 14, 16), 0.5)
    flat("CCRubber", (24, 24, 26), 0.9)
    flat("CCTileWhite", (236, 238, 236), 0.15)
    flat("CCBlueTile", (40, 92, 152), 0.2)
    flat("CCDuct", (178, 182, 186), 0.36, 1.0)
    flat("CCPlanter", (58, 58, 62), 0.6)
    flat("CCSoil", (50, 36, 26), 0.95)
    flat("CCHedge", (40, 98, 46), 0.9)
    for b in art.BRANDS:
        flat(f"CCBrand_{b[0]}", b[3][0], 0.45)
    for k in art.KIOSKS:
        flat(f"CCKiosk_{k[0]}", k[2], 0.45)
    for q, (_, c) in art.QUADS.items():
        flat(f"CCBand_{q}", c, 0.4)
        glow(f"CCGlow_{q}", c, 6.0)
    for kind, c in (("trash", (52, 52, 56)), ("recycle", (30, 110, 204)), ("compost", (50, 150, 62))):
        flat(f"CCLid_{kind}", c, 0.5)
    glow("CCGlowWarm", (255, 214, 160), 6.0)
    glow("CCGlowCool", (200, 226, 255), 6.0)
    glow("CCGlowWhite", (255, 248, 236), 9.0)
    glow("CCGlowHeat", (255, 120, 40), 4.0)
    glow("CCGlowAmber", (255, 170, 60), 5.0)
    glow("CCBulb", (255, 190, 110), 14.0)
    glass("CCGlass", (200, 222, 232), 0.14)
    glass("CCBottleAmber", (150, 80, 20), 0.6)
    glass("CCBottleGreen", (30, 110, 50), 0.6)
    glass("CCBottleClear", (220, 230, 236), 0.3)
    # LED that moves: the texture scrolls along its length (pan = runs of the texture per second)
    m["CCLedRibbon"] = {"kind": "led", "tex": "T_CC_Ribbon", "strength": 3.4, "pan": 0.02}
    m["CCLedColumn"] = {"kind": "led", "tex": "T_CC_Ribbon", "strength": 3.0, "pan": 0.03}
    m["CCLedLine"] = {"kind": "led", "tex": "T_CC_Chase", "strength": 9.0, "pan": 0.05}
    m["CCScreen"] = {"kind": "screen", "tex": "T_CC_Signs", "strength": 1.6}
    m["CCPrint"] = {"kind": "print", "tex": "T_CC_Signs", "strength": 0.12, "rough": 0.6}
    m["CCMural"] = {"kind": "print", "tex": "T_CC_Murals", "strength": 0.05, "rough": 0.8}
    return m


def main():
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default="")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    sv = json.load(open(SURVEY))
    OUT.mkdir(parents=True, exist_ok=True)
    art.atlas().save(OUT / "T_CC_Signs.png", optimize=True)
    art.murals().save(OUT / "T_CC_Murals.png", optimize=True)
    art.ribbon().save(OUT / "T_CC_Ribbon.png", optimize=True)
    art.chase().save(OUT / "T_CC_Chase.png", optimize=True)
    for name, fn in art.TILES.items():
        fn().save(OUT / f"{name}.png", optimize=True)
    rng = random.Random(606)
    L = Level6(sv)
    place, lights, people, units, ads = [], [], [], [], []
    floor6, wall6, ceil6, cols6, deck300, led6 = Kit(), Kit(), Kit(), Kit(), Kit(), Kit()
    ring_floor(L, floor6)
    ring_wall(L, wall6)
    ring_ceiling(L, ceil6, lights)
    column_wraps(L, cols6)
    slots = layout_level6(L, place, lights, people, units, ads, wall6, rng)
    n6 = (len(lights), len(people))
    led_m, led_cols = led_fitout(L, led6, slots)
    level300(sv, deck300, place, lights, people, units, rng)
    n3 = (len(lights), len(people))
    poles = level400(sv, place, lights, people, units, ads, rng)
    parts = kit_parts()
    venue = {"SM_CC_L6_Floor": floor6, "SM_CC_L6_Wall": wall6, "SM_CC_L6_Ceiling": ceil6, "SM_CC_L6_Columns": cols6,
             "SM_CC_L6_LED": led6, "SM_CC_L300_Decks": deck300}
    mats = materials()
    man = {"parts": [], "placements": place, "lights": lights, "people": people, "materials": mats,
           "regions": art.REGIONS}
    # the stair wells and elevator shafts come up through the concourse and the 300 decks: no finish over them (a
    # floor finish there would show a floor where the stairs are)
    wells = [c for c in (json.load(open(CIRCULATION)).get("cuts", []) if CIRCULATION.exists() else [])
             if c["z"][1] - c["z"][0] > 5.0]
    for name, so in {**parts, **venue}.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob = bu.to_object(name, so, merge=0.0)
        if wells and name in ("SM_CC_L6_Floor", "SM_CC_L6_Ceiling", "SM_CC_L300_Decks"):
            import bmesh  # type: ignore
            sys.path.insert(0, str(REPO / "pipeline/production"))
            import mesh_cut
            bm = bmesh.new()
            bm.from_mesh(ob.data)
            n_cut = mesh_cut.cut_bmesh(bm, np.eye(4), wells)
            bm.to_mesh(ob.data)
            bm.free()
            print(f"{name}: opened over {len(wells)} stair wells and elevator shafts ({n_cut} faces cut)")
        bu.export(ob, OUT / f"{name}.fbx")
        man["parts"].append({"file": f"{name}.fbx", "frame": "venue" if name in venue else "local", "tris": bu.tris(ob),
                             "slots": [m.name for m in ob.data.materials]})
        missing = [m.name for m in ob.data.materials if m.name not in mats]
        assert not missing, f"{name}: no look for {missing}"
        print(f"{name}: {bu.tris(ob):,} triangles")
    json.dump(man, open(OUT / "concourse_manifest.json", "w"), separators=(",", ":"))
    DATA.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"venue": "Stadium_Main", "note": "Concourse vendor units and ad faces (venue frame, metres). Brands are "
               "StageVerse's own placeholders: sell a unit and swap its sign and menu.",
               "quadrants": {q: {"name": v[0].title(), "colour_rgb": list(v[1])} for q, v in art.QUADS.items()},
               "brands": [{"id": b[0], "name": b[1].title(), "tagline": b[2], "menu": [{"item": i, "price_usd": int(p)} for i, p in b[4]]}
                          for b in art.BRANDS],
               "units": units, "ad_faces": ads}, open(DATA, "w"), indent=1)
    kinds = {}
    for p in place:
        kinds[p["mesh"]] = kinds.get(p["mesh"], 0) + 1
    print(f"level 6: {len(slots)} units on the wall ({L.length:.0f} m), lights {n6[0]}, people {n6[1]}")
    print(f"LED: {led_m:.0f} m of ribbon board on the wall, a band round {led_cols} columns, 2 ceiling light chases")
    print(f"300 decks: lights {n3[0] - n6[0]}, people {n3[1] - n6[1]}; 400 level: {poles} pole lights, people {len(people) - n3[1]}")
    print(f"placements {len(place)}: " + ", ".join(f"{k[6:]} {v}" for k, v in sorted(kinds.items())))
    print(f"vendor units {len(units)}, ad faces {len(ads)}, lights {len(lights)}, people {len(people)}")
    if a.preview:
        import preview_concourse
        preview_concourse.render(a.preview)


if __name__ == "__main__":
    main()
