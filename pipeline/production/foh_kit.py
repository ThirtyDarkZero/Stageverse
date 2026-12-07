"""Front of house for a stadium tour, at real size: the mix position the way a touring crew builds it.

Outside: a two-level riser in black skirts under a flat truss roof, a branded banner round the roof truss, the back and
side walls in printed scrim, and a ring of bike-rack barricade in scrim jackets with a gate at the stairs.
Inside, every position a show is run from, facing the stage (-X):
  lower level (0.6 m)   sound in the middle (main console and a second console, outboard racks, nearfield monitors,
                        the system engineer's desk behind), lighting to one side (two consoles, the second a live
                        backup), video to the other (switcher desk under a wall of six monitors, media servers)
  upper level (1.5 m)   the show caller's desk with the comms base station in the middle, lasers and effects with
                        their emergency stops to one side, the network and playback position to the other; power
                        distribution, amplifier and drive racks along the back wall, road cases with the lids off
Screens glow (slot Screen, their own UVs: u = screen number + 0..1, v = 0..1), blue work lights hang under the roof
(WorkLight), branding is printed panels (BrandBanner 4:1, BrandScrim 2:1), and every road case and rack carries a
StageVerse stencil (BrandCase: one of eight labels on T_Prod_BrandCase).
Used by build_floor_assets.py (SM_Prod_FOH).
"""
from __future__ import annotations

import math

import numpy as np

H1, H2 = 0.6, 1.5          # lower and upper deck heights (m)
W, D = 10.0, 14.0          # footprint: W toward the stage (x), D across the field (y)
SPLIT = 0.6                # where the upper deck starts (u, metres behind the riser's centre)
ROOF = 4.75                # centre line of the roof truss
RING = 1.2                 # barricade ring: this far outside the riser


def Ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


class Kit:
    """Builds into a Mesh; keeps a running screen number so every screen shows something different."""

    def __init__(self, mesh, origin):
        self.m = mesh
        self.o = np.array([origin[0], origin[1], 0.0])
        self.screens = 0
        self.labels = 0

    def P(self, u, v, z):
        return self.o + [u, v, z]

    def box(self, u, v, z, s, mat, rot=None):
        self.m.box(self.P(u, v, z), s, mat, rot)

    def beam(self, a, b, t, mat):
        self.m.beam(self.P(*a), self.P(*b), t, mat)

    def panel(self, c, n, w, h, mat, uv=((0, 0), (1, 0), (1, 1), (0, 1)), up=(0, 0, 1), both=False):
        """A flat panel centred at c (u, v, z) facing n, w wide and h high."""
        n = np.asarray(n, float) / np.linalg.norm(n)
        up = np.asarray(up, float)
        up = up - n * (up @ n)
        up /= np.linalg.norm(up)
        r = np.cross(-n, up)
        c = self.P(*c)
        p = [c - r * w / 2 - up * h / 2, c + r * w / 2 - up * h / 2, c + r * w / 2 + up * h / 2, c - r * w / 2 + up * h / 2]
        self.m.quad(p, mat, uv, both)

    def screen(self, c, n, w, h, up=(0, 0, 1)):
        k = self.screens
        self.screens += 1
        self.panel(c, n, w, h, "Screen", ((k, 0), (k + 1, 0), (k + 1, 1), (k, 1)), up)

    # ---- furniture ----
    def edged(self, u, v, z0, s, mat="Console"):
        """A flight case: black box with aluminium edge extrusions, standing on z0."""
        sx, sy, sz = s
        self.box(u, v, z0 + sz / 2, s, mat)
        e = 0.025
        for a in (-1, 1):
            for b in (-1, 1):
                self.box(u + a * sx / 2, v + b * sy / 2, z0 + sz / 2, (e, e, sz + e), "Aluminium")
                self.box(u, v + a * sy / 2, z0 + sz / 2 + b * sz / 2, (sx + e, e, e), "Aluminium")
                self.box(u + a * sx / 2, v, z0 + sz / 2 + b * sz / 2, (e, sy + e, e), "Aluminium")

    def label(self, c, n, face_w, face_h):
        """A StageVerse stencil on a case face centred at c (u, v, z), facing n: one of the eight labels on
        T_Prod_BrandCase (2 columns x 4 rows), a different one on each face in turn."""
        w = min(0.62, face_w - 0.10)
        h = w / 2
        if h > face_h - 0.08:
            h = face_h - 0.08
            w = h * 2
        if w < 0.24:
            return
        k = self.labels % 8
        self.labels += 1
        u0, v1 = (k % 2) / 2, 1.0 - (k // 2) / 4
        self.panel(c, n, w, h, "BrandCase", ((u0, v1 - 0.25), (u0 + 0.5, v1 - 0.25), (u0 + 0.5, v1), (u0, v1)))

    def case(self, u, v, z0, s, lid_off=False, front=None):
        """A road case on castors; lid_off: open, the lid leaning beside it. StageVerse is stencilled on every side
        wide enough to take it; front (+1 or -1): that u side is an open rack front and stays clear."""
        sx, sy, sz = s
        zc = z0 + 0.10 + (sz - 0.10) * 0.5
        hgt = sz - 0.10
        for sgn in (-1, 1):
            self.label((u, v + sgn * (sy / 2 + 0.004), zc), (0, sgn, 0), sx, hgt)
            if front != sgn and not (lid_off and sgn == 1):
                self.label((u + sgn * (sx / 2 + 0.004), v, zc - (0.06 if sgn == -1 else 0.0)), (sgn, 0, 0), sy, hgt * (0.62 if sgn == -1 else 1.0))
        for a in (-1, 1):
            for b in (-1, 1):
                self.box(u + a * (sx / 2 - 0.08), v + b * (sy / 2 - 0.08), z0 + 0.05, (0.06, 0.04, 0.10), "SteelBlack")
        self.edged(u, v, z0 + 0.10, (sx, sy, sz - 0.10))
        for b in (-0.3, 0.3):                                       # butterfly latches on the stage side
            self.box(u - sx / 2 - 0.006, v + b * sy, z0 + 0.10 + (sz - 0.10) * 0.72, (0.012, 0.09, 0.09), "Aluminium")
        if lid_off:
            self.box(u + sx / 2 + 0.07, v, z0 + sy / 2 * 0 + 0.36, (0.10, sy, 0.72), "Console", Ry(math.radians(-8)))

    def rack(self, u, v, z0, h=1.25, w=0.56, face=1):
        """An equipment rack in a shock case, doors off; face: +1 the gear faces +u (the operator), -1 faces -u."""
        self.case(u, v, z0, (0.75, w + 0.06, h), front=face)
        n = int((h - 0.2) / 0.089)                                  # 2U panels
        for k in range(n):
            z = z0 + 0.16 + 0.089 * (k + 0.5)
            self.box(u + face * 0.378, v, z, (0.008, w - 0.06, 0.080), "PAGrille")
            if k % 3 != 1:                                          # status lights on most units
                self.box(u + face * 0.384, v - w / 2 + 0.07 + 0.05 * (k % 4), z, (0.004, 0.012, 0.012), "WorkLight")
            if k % 4 == 2:                                          # a small display
                self.screen((u + face * 0.3835, v + 0.08, z), (face, 0, 0), 0.16, 0.05)

    def stool(self, u, v, z0):
        self.m.cyl(self.P(u, v, z0 + 0.70), 0.19, 0.07, "Skirt", 10)
        self.m.cyl(self.P(u, v, z0 + 0.03), 0.03, 0.67, "Steel", 6)
        self.m.cyl(self.P(u, v, z0), 0.24, 0.03, "SteelBlack", 10)
        self.m.cyl(self.P(u, v, z0 + 0.28), 0.17, 0.02, "Steel", 10)   # foot ring

    def monitor(self, u, v, z, w=0.55, n=(1, 0, 0), tilt=0.0, stand=True):
        """A flat monitor facing n, centre at z; on a foot unless stand is False (arm mounted)."""
        h = w * 9 / 16
        n = np.asarray(n, float)
        n = n / np.linalg.norm(n) + np.array([0, 0, math.sin(tilt)])
        n /= np.linalg.norm(n)
        back = -n * 0.02
        yaw = math.atan2(n[1], n[0])
        c, s = math.cos(yaw), math.sin(yaw)
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]) @ Ry(-math.asin(n[2]))
        self.box(u + back[0], v + back[1], z + back[2], (0.03, w + 0.03, h + 0.03), "Console", R)
        self.screen((u, v, z), n, w, h)
        if stand:
            self.beam((u + back[0] * 2, v + back[1] * 2, z - h / 2 - 0.14), (u + back[0] * 2, v + back[1] * 2, z), 0.035, "SteelBlack")
            self.box(u + back[0] * 2, v + back[1] * 2, z - h / 2 - 0.15, (0.18, 0.26, 0.015), "SteelBlack")

    def laptop(self, u, v, z):
        self.box(u, v, z + 0.009, (0.24, 0.34, 0.018), "Aluminium")
        self.box(u - 0.13, v, z + 0.115, (0.012, 0.34, 0.22), "Aluminium", Ry(math.radians(-14)))
        self.screen((u - 0.122, v, z + 0.115), (1, 0, 0.25), 0.31, 0.19)

    def lamp(self, u, v, z):
        """A gooseneck desk lamp, its head a point of warm light."""
        self.beam((u, v, z), (u - 0.05, v, z + 0.30), 0.012, "SteelBlack")
        self.beam((u - 0.05, v, z + 0.30), (u + 0.10, v, z + 0.36), 0.012, "SteelBlack")
        self.box(u + 0.12, v, z + 0.355, (0.07, 0.025, 0.012), "EdgeLight")

    def table(self, u, v, z0, w, d=0.75, h=0.76):
        """A production table: a case lid on folding legs."""
        self.edged(u, v, z0 + h - 0.06, (d, w, 0.06))
        for a in (-1, 1):
            for b in (-1, 1):
                self.beam((u + a * (d / 2 - 0.06), v + b * (w / 2 - 0.08), z0), (u + a * (d / 2 - 0.06), v + b * (w / 2 - 0.08), z0 + h - 0.06), 0.03, "Steel")
        return z0 + h

    def console(self, u, v, z0, w=1.9, kind="sound"):
        """A large-format console on its case stand, the operator at +u. Returns the operator's u."""
        d, h = 0.95, 0.80
        self.edged(u, v, z0, (d - 0.15, w - 0.1, h))                           # stand
        a = math.radians(11)
        R = Ry(a)
        zc = z0 + h + 0.13
        self.box(u, v, zc, (d + 0.1, w, 0.16), "Console", R)                   # the surface, tipped to the operator
        nrm = R @ np.array([0, 0, 1.0])
        upv = R @ np.array([-1.0, 0, 0])                                        # "up" on the surface runs away from the operator
        top = np.array([u, v, zc]) + nrm * 0.083
        self.box(*(np.array([u, v, zc]) + R @ np.array([d / 2 + 0.03, 0, 0.05])), (0.09, w, 0.05), "Skirt", R)   # arm rest
        bays = max(2, int(round(w / 0.62)))
        bw = (w - 0.08) / bays
        for b in range(bays):
            vb = v - w / 2 + 0.04 + bw * (b + 0.5)
            self.screen(tuple(top + upv * 0.23 + [0, vb - v, 0]), nrm, bw - 0.05, 0.26, up=upv)      # touch screen per bay
            if kind == "sound":
                for k in range(8):                                                                    # eight faders per bay
                    vf = vb - bw / 2 + 0.05 + (bw - 0.1) * (k + 0.5) / 8
                    t = 0.05 + 0.13 * ((k * 7 + b * 3) % 5) / 4
                    self.box(*(top - upv * (0.30 - t) + [0, vf - v, 0] + nrm * 0.008), (0.035, 0.018, 0.016), "Tape", R)
                    self.box(*(top - upv * 0.21 + [0, vf - v, 0] + nrm * 0.001), (0.20, 0.006, 0.002), "SteelBlack", R)
            else:
                for k in range(5):                                                                    # playback faders
                    vf = vb - bw / 2 + 0.06 + (bw - 0.12) * (k + 0.5) / 5
                    t = 0.03 + 0.09 * ((k * 3 + b) % 4) / 3
                    self.box(*(top - upv * (0.32 - t) + [0, vf - v, 0] + nrm * 0.008), (0.03, 0.02, 0.016), "Tape", R)
                for k in range(4):                                                                    # rows of lit buttons
                    self.box(*(top - upv * (0.04 + 0.045 * k) + [0, vb - v, 0] + nrm * 0.004), (0.03, bw - 0.12, 0.008),
                             "WorkLight" if k == 1 else "PAGrille", R)
        # meter bridge: a row of screens standing along the far edge
        back = np.array([u, v, zc]) + R @ np.array([-d / 2 - 0.02, 0, 0.0])
        self.box(back[0], back[1], back[2] + 0.22, (0.05, w, 0.34), "Console")
        for b in range(bays):
            vb = v - w / 2 + 0.04 + bw * (b + 0.5)
            self.screen((back[0] + 0.027, vb, back[2] + 0.23), (1, 0, 0), bw - 0.06, 0.26)
        self.lamp(u - 0.2, v - w / 2 + 0.05, zc + 0.1)
        self.lamp(u - 0.2, v + w / 2 - 0.05, zc + 0.1)
        return u + d / 2 + 0.55

    def speaker(self, u, v, z):
        """A nearfield monitor on a stand, aimed at the engineer."""
        self.beam((u, v, z - 1.05), (u, v, z - 0.17), 0.04, "SteelBlack")
        self.box(u, v, z - 1.06, (0.4, 0.4, 0.02), "SteelBlack")
        self.box(u, v, z, (0.28, 0.24, 0.36), "PABox")
        self.box(u + 0.142, v, z, (0.006, 0.20, 0.32), "PAGrille")

    def bike_rack(self, a, b, jacket):
        """One 2.2 m section of bike-rack barricade from a to b (u, v), its outside to the left of travel, in a scrim
        jacket: jacket = "BrandScrim" (printed), "Skirt" (plain black) or None (bare steel)."""
        a, b = np.array(a, float), np.array(b, float)
        t = (b - a) / np.linalg.norm(b - a)
        out = np.array([-t[1], t[0]])
        L = float(np.linalg.norm(b - a))
        for z in (0.12, 1.08):
            self.beam((a[0], a[1], z), (b[0], b[1], z), 0.035, "Steel")
        n = 9 if jacket is None else 3
        for k in range(n + 1):
            p = a + t * L * k / n
            self.beam((p[0], p[1], 0.12 if 0 < k < n else 0.0), (p[0], p[1], 1.08), 0.035 if k in (0, n) else 0.016, "Steel")
        for p in (a + t * 0.3, b - t * 0.3):                                      # flat feet across the line
            self.beam((p[0] - out[0] * 0.3, p[1] - out[1] * 0.3, 0.012), (p[0] + out[0] * 0.3, p[1] + out[1] * 0.3, 0.012), 0.024, "Steel")
        if jacket:
            c = (a + b) / 2 + out * 0.03
            self.panel((c[0], c[1], 0.60), (out[0], out[1], 0), L - 0.06, 1.02, jacket, both=jacket != "BrandScrim")
            if jacket == "BrandScrim":
                self.panel((c[0] - out[0] * 0.06, c[1] - out[1] * 0.06, 0.60), (-out[0], -out[1], 0), L - 0.06, 1.02, "Skirt")

    def rail(self, pts, z0, h=1.05):
        for p, q in zip(pts, pts[1:]):
            self.beam((p[0], p[1], z0 + h), (q[0], q[1], z0 + h), 0.042, "Steel")
            self.beam((p[0], p[1], z0 + h / 2), (q[0], q[1], z0 + h / 2), 0.03, "Steel")
            self.beam((p[0], p[1], z0 + 0.08), (q[0], q[1], z0 + 0.08), 0.03, "Steel")       # toe board line
            L = math.hypot(q[0] - p[0], q[1] - p[1])
            n = max(1, int(round(L / 1.4)))
            for k in range(n + 1):
                x_, y_ = p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n
                self.beam((x_, y_, z0), (x_, y_, z0 + h), 0.042, "Steel")


def build(Mesh, c):
    """The whole front of house at c = (x, y) on the floor."""
    from build_steel_assets import T20, pleated, truss      # late: that module builds on this one's Mesh
    m = Mesh()
    k = Kit(m, c)
    x, y = c
    hw, hd = W / 2, D / 2

    # ---- the riser: two levels in black skirts, deck panels with their seams ----
    for (u0, u1, hgt) in ((-hw, SPLIT, H1), (SPLIT, hw, H2)):
        k.box((u0 + u1) / 2, 0, hgt - 0.03, (u1 - u0, D, 0.06), "DeckBlack")
        k.box((u0 + u1) / 2, 0, (hgt - 0.06) / 2, (u1 - u0 - 0.08, D - 0.08, hgt - 0.06), "Skirt")
        uu = u0 + 1.22
        while uu < u1 - 0.1:                                                   # 4 x 8 ft deck seams
            k.box(uu, 0, hgt + 0.001, (0.012, D, 0.002), "PAGrille")
            uu += 1.22
        vv = -hd + 2.44
        while vv < hd - 0.1:
            k.box((u0 + u1) / 2, vv, hgt + 0.001, (u1 - u0, 0.012, 0.002), "PAGrille")
            vv += 2.44
        k.box((u0 + u1) / 2, 0, hgt + 0.002, (u1 - u0 + 0.02, D + 0.02, 0.003), "DeckBlack")
    pleated(m, [(x + a, y + b) for a, b in ((-hw, hd), (-hw, -hd), (hw, -hd), (hw, hd))][::-1], 0.0, H1 - 0.06, pleat=0.2, closed=True)
    pleated(m, [(x + SPLIT, y + hd + 0.02), (x + hw + 0.02, y + hd + 0.02), (x + hw + 0.02, y - hd - 0.02),
                (x + SPLIT, y - hd - 0.02)], H1 - 0.06, H2 - 0.06, pleat=0.2)                  # clockwise from above
    for sgn in (-1, 1):                                                        # white tape on the step between the levels
        k.box(SPLIT - 0.03, sgn * (hd - 0.75), H2 + 0.003, (0.05, 1.2, 0.004), "Tape")
    # steps between the levels at both ends, steps down to the floor at the front corners, the back stairs with a rail
    for sgn in (-1, 1):
        for s_ in range(4):
            k.box(SPLIT - 0.14 - 0.28 * s_, sgn * (hd - 0.75), H2 - 0.18 * (s_ + 1) + 0.02, (0.28, 1.2, 0.04), "DeckBlack")
            k.box(SPLIT - 0.14 - 0.28 * s_, sgn * (hd - 0.75), (H1 + H2 - 0.18 * (s_ + 1)) / 2, (0.26, 1.16, H2 - 0.18 * (s_ + 1) - H1), "Skirt")
        for s_ in range(2):
            k.box(-2.4, sgn * (hd + 0.15 + 0.3 * s_), H1 - 0.2 * (s_ + 1) + 0.02, (1.2, 0.3, 0.04), "DeckBlack")
            k.box(-2.4, sgn * (hd + 0.15 + 0.3 * s_), (H1 - 0.2 * (s_ + 1)) / 2, (1.16, 0.28, H1 - 0.2 * (s_ + 1)), "Skirt")
    n_st = 7                                                                   # back stairs: floor to the upper level
    for s_ in range(n_st):
        z = H2 - (H2 / (n_st + 1)) * (s_ + 1)
        vv = -hd + 0.5 + 0.28 * (n_st - 1 - s_) + 0.14
        k.box(hw + 0.55, -vv - 0.0, z + 0.02, (1.0, 0.28, 0.04), "DeckBlack")
        k.beam((hw + 0.07, -vv, 0), (hw + 0.07, -vv, z), 0.03, "Steel")
        k.beam((hw + 1.03, -vv, 0), (hw + 1.03, -vv, z), 0.03, "Steel")
    v_top, v_bot = hd - 0.5 - 0.28 * (n_st - 1) - 0.28, hd - 0.5 + 0.1
    k.beam((hw + 1.05, v_top, H2 + 0.95), (hw + 1.05, v_bot, H2 / (n_st + 1) + 0.95), 0.04, "Steel")
    k.beam((hw + 1.05, v_top, H2), (hw + 1.05, v_top, H2 + 0.95), 0.04, "Steel")
    k.beam((hw + 1.05, v_bot, 0), (hw + 1.05, v_bot, H2 / (n_st + 1) + 0.95), 0.04, "Steel")

    # ---- the roof: four truss towers, a truss ring, a black skin; blue work lights under it ----
    legs = [(sx * (hw - 0.26), sy * (hd - 0.26)) for sx in (-1, 1) for sy in (-1, 1)]
    for (lu, lv) in legs:
        z0 = H1 if lu < 0 else H2
        truss(m, (x + lu, y + lv, z0), (x + lu, y + lv, ROOF + 0.26), T20, "SteelBlack")
        k.box(lu, lv, z0 + 0.015, (0.7, 0.7, 0.03), "SteelBlack")
    for sy in (-1, 1):
        truss(m, (x - hw, y + sy * (hd - 0.26), ROOF), (x + hw, y + sy * (hd - 0.26), ROOF), T20, "SteelBlack")
    for sx in (-1, 1):
        truss(m, (x + sx * (hw - 0.26), y - hd + 0.52, ROOF), (x + sx * (hw - 0.26), y + hd - 0.52, ROOF), T20, "SteelBlack")
    for uu in (-1.6, 1.6):                                                      # two spreaders under the skin
        k.beam((uu, -hd + 0.5, ROOF + 0.2), (uu, hd - 0.5, ROOF + 0.2), 0.08, "SteelBlack")
    k.box(0, 0, ROOF + 0.30, (W + 0.5, D + 0.5, 0.03), "TentFabric", Ry(math.radians(-2.0)))   # the skin, falling to the back
    for vv in (-4.5, -1.5, 1.5, 4.5):
        for uu in (-1.6, 1.6):
            k.box(uu, vv, ROOF + 0.13, (0.08, 1.2, 0.05), "SteelBlack")
            k.box(uu, vv, ROOF + 0.10, (0.05, 1.1, 0.012), "WorkLight")

    # ---- the outer shell: StageVerse round the roof, on the walls and on the barricade ----
    zb = ROOF                                                                   # banner: 0.62 m high over the truss faces
    for (ctr, n, length) in (((hw + 0.01, 0), (1, 0, 0), D), ((-hw - 0.01, 0), (-1, 0, 0), D),
                             ((0, hd + 0.01), (0, 1, 0), W), ((0, -hd - 0.01), (0, -1, 0), W)):
        reps = max(1, int(round(length / 2.48)))
        k.panel((ctr[0], ctr[1], zb), n, length, 0.62, "BrandBanner", ((0, 0), (reps, 0), (reps, 1), (0, 1)))
        k.panel((ctr[0] - n[0] * 0.02, ctr[1] - n[1] * 0.02, zb), (-n[0], -n[1], 0), length, 0.62, "Skirt")
    wall_h = ROOF - 0.31 - H2
    wz = H2 + wall_h / 2
    k.panel((hw + 0.03, 0, wz), (1, 0, 0), D - 1.1, wall_h, "TentFabric", both=True)         # back wall
    k.panel((hw + 0.045, 0, wz), (1, 0, 0), wall_h * 2.0 * 0.92, wall_h * 0.92, "BrandScrim")  # and the mark on it
    for sgn in (-1, 1):                                                        # side walls beside the upper level
        k.panel(((SPLIT + hw) / 2, sgn * (hd + 0.03), wz), (0, sgn, 0), hw - SPLIT - 0.6, wall_h, "TentFabric", both=True)
        k.panel(((SPLIT + hw) / 2, sgn * (hd + 0.045), wz), (0, sgn, 0), 3.6, 1.8, "BrandScrim")
    # barricade ring: both sides and the back, a gate at the back stairs, open to the camera riser in front
    r_u0, r_u1, r_v = -hw - 0.2, hw + RING + 0.4, hd + RING
    runs = [((r_u0, r_v), (r_u1, r_v)), ((r_u1, r_v), (r_u1, -r_v)), ((r_u1, -r_v), (r_u0, -r_v))]
    j = 0
    for a, b in runs:
        a, b = np.array(a), np.array(b)
        L = float(np.linalg.norm(b - a))
        n = int(round(L / 2.2))
        for i in range(n):
            p, q = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
            gate = abs(p[0] - r_u1) < 0.01 and abs(q[0] - r_u1) < 0.01 and min(p[1], q[1]) > hd - 2.6
            if not gate:
                k.bike_rack(p, q, "BrandScrim" if j % 2 == 0 else "Skirt")
            j += 1

    # ---- rails: the lower level's sides, the edge of the upper level, the upper level's open ends ----
    for sgn in (-1, 1):
        k.rail([(-hw + 0.05, sgn * (hd - 0.05)), (-3.1, sgn * (hd - 0.05))], H1)
        k.rail([(-1.7, sgn * (hd - 0.05)), (SPLIT - 1.3, sgn * (hd - 0.05))], H1)
    k.rail([(SPLIT + 0.04, -hd + 1.4), (SPLIT + 0.04, hd - 1.4)], H2, h=0.95)

    # ---- sound: the middle of the lower level ----
    op = k.console(-2.9, -0.35, H1, w=2.5, kind="sound")                       # the main console
    k.console(-2.9, 2.1, H1, w=1.3, kind="sound")                              # the support act's console
    k.stool(op, -0.35, H1)
    k.stool(op, 2.1, H1)
    for vv in (-1.95, 1.25):                                                   # nearfields either side of the main console
        k.speaker(-3.6, vv, H1 + 1.45)
    k.rack(-1.5, -2.35, H1, h=1.05)                                            # outboard and playback rack beside the engineer
    k.laptop(-1.5, -2.35, H1 + 1.06)
    t = k.table(-0.55, -0.6, H1, 2.2)                                          # the system engineer, behind the mixer
    k.laptop(-0.6, -1.2, t)
    k.monitor(-0.75, -0.2, t + 0.34, 0.6)
    k.box(-0.5, 0.25, t + 0.045, (0.3, 0.45, 0.09), "Console")                 # drive processors
    k.screen((-0.349, 0.25, t + 0.045), (1, 0, 0), 0.2, 0.05)
    k.beam((-0.9, -1.75, H1), (-0.9, -1.75, H1 + 1.5), 0.02, "Steel")          # measurement mic on a stand
    k.box(-0.9, -1.75, H1 + 1.53, (0.02, 0.02, 0.08), "Aluminium")
    k.stool(0.15, -0.6, H1)
    k.lamp(-0.8, 0.45, t)

    # ---- lighting: stage left of sound (+v) ----
    opl = k.console(-2.9, 4.45, H1, w=1.5, kind="light")                       # main lighting console
    k.console(-2.9, 6.0, H1, w=1.1, kind="light")                              # tracking backup
    k.stool(opl, 4.45, H1)
    k.stool(opl, 6.0, H1)
    for vv in (3.95, 4.95):                                                    # visualiser and plot screens over the desk
        k.monitor(-3.55, vv, H1 + 1.72, 0.6, tilt=-0.18)
    k.rack(-1.3, 5.3, H1, h=0.9)                                               # network nodes
    k.box(-1.3, 5.3, H1 + 0.95, (0.34, 0.3, 0.09), "Console")                  # followspot caller's comms panel
    k.box(-1.14, 5.22, H1 + 1.0, (0.01, 0.012, 0.012), "WorkLight")

    # ---- video: stage right of sound (-v): the director's switcher under a wall of six monitors ----
    t = k.table(-2.9, -5.0, H1, 2.6, d=0.9)
    k.box(-2.9, -5.0, t + 0.05, (0.5, 1.5, 0.1), "Console", Ry(math.radians(8)))      # switcher panel
    for kk in range(4):                                                        # rows of lit keys
        k.box(-3.05 + 0.10 * kk, -5.0, t + 0.118 - 0.014 * kk, (0.03, 1.4, 0.008), "WorkLight" if kk == 2 else "PAGrille",
              Ry(math.radians(8)))
    k.laptop(-2.85, -6.0, t)
    k.beam((-3.5, -6.2, H1), (-3.5, -6.2, H1 + 2.25), 0.05, "SteelBlack")              # the monitor wall's goalpost
    k.beam((-3.5, -3.8, H1), (-3.5, -3.8, H1 + 2.25), 0.05, "SteelBlack")
    for row in range(2):
        k.beam((-3.5, -6.2, H1 + 1.45 + 0.45 * row), (-3.5, -3.8, H1 + 1.45 + 0.45 * row), 0.04, "SteelBlack")
        for col in range(3):
            k.monitor(-3.44, -5.75 + 0.75 * col, H1 + 1.42 + 0.45 * row, 0.7, stand=False)
    k.stool(-2.1, -4.6, H1)
    k.stool(-2.1, -5.5, H1)
    for vv in (-4.3, -5.0):                                                    # media servers and video routing
        k.rack(-0.9, vv - 1.0, H1, h=1.25)

    # ---- upper level: show caller, effects, network; power and racks along the back wall ----
    t = k.table(1.25, 0.0, H2, 2.4)                                            # show caller
    k.monitor(1.0, -0.5, t + 0.3, 0.55)
    k.monitor(1.0, 0.25, t + 0.3, 0.55)
    k.box(1.3, 0.85, t + 0.07, (0.34, 0.42, 0.14), "Console")                  # comms base station, keys lit
    for kk in range(6):
        k.box(1.472, 0.69 + 0.065 * kk, t + 0.09, (0.006, 0.03, 0.03), "WorkLight" if kk % 2 == 0 else "PAGrille")
    k.box(1.35, -0.95, t + 0.006, (0.3, 0.22, 0.012), "Tape")                  # the running order
    k.lamp(1.0, -1.05, t)
    k.stool(1.95, 0.0, H2)
    t = k.table(1.25, -4.4, H2, 2.2)                                           # lasers and effects
    k.laptop(1.2, -5.0, t)
    k.laptop(1.2, -4.3, t)
    for vv in (-3.75, -3.5):                                                   # emergency stops: yellow boxes, red buttons
        k.box(1.35, vv, t + 0.04, (0.12, 0.12, 0.08), "CableRamp")
        k.m.cyl(k.P(1.35, vv, t + 0.08), 0.035, 0.03, "EdgeLight", 8)
    k.stool(1.95, -4.4, H2)
    t = k.table(1.25, 4.4, H2, 2.2)                                            # network, timecode and playback
    k.laptop(1.2, 3.9, t)
    k.monitor(1.0, 4.7, t + 0.3, 0.55)
    k.box(1.3, 5.2, t + 0.045, (0.3, 0.45, 0.09), "Console")
    k.screen((1.451, 5.2, t + 0.045), (1, 0, 0), 0.2, 0.05)
    k.stool(1.95, 4.4, H2)
    for i, vv in enumerate((-5.6, -4.9, -4.2, -2.6, -1.9, 2.0, 2.7, 4.3, 5.0)):     # amp, drive and dimmer racks, faces to the crew
        k.rack(4.35, vv, H2, h=1.45 if i % 3 else 1.2, face=-1)
    k.edged(4.45, 0.0, H2, (0.6, 1.4, 1.1))                                     # mains distribution
    for kk in range(5):                                                        # five colour-coded feeder tails
        k.m.cyl(k.P(4.13, -0.5 + 0.25 * kk, H2 + 0.75), 0.035, 0.05, ("CableRamp", "EdgeLight", "Tape", "PAGrille", "Skirt")[kk], 8)
        k.beam((4.1, -0.5 + 0.25 * kk, H2 + 0.75), (3.95, -0.5 + 0.25 * kk, H2 + 0.03), 0.03, "Skirt")
    k.screen((4.148, 0.45, H2 + 0.95), (-1, 0, 0), 0.16, 0.1)
    k.case(3.0, 6.2, H2, (1.2, 0.6, 0.75), lid_off=True)                        # cases, lids off, at the ends
    k.case(3.0, -6.25, H2, (1.2, 0.6, 0.75))
    k.case(3.0, -6.25, H2 + 0.75, (1.2, 0.6, 0.6))
    k.case(2.0, 6.3, H2, (0.6, 0.6, 0.6))
    # cable looms: from the racks down the back of the riser to the floor
    for vv in (-3.4, -3.2, 1.0, 1.2, 1.4):
        k.beam((4.9, vv, H2 + 0.05), (hw + 0.1, vv, H2 + 0.05), 0.05, "Skirt")
        k.beam((hw + 0.1, vv, H2 + 0.05), (hw + 0.1, vv, 0.03), 0.05, "Skirt")
        k.beam((hw + 0.1, vv, 0.03), (hw + RING + 0.4, vv, 0.03), 0.05, "Skirt")
    return m
