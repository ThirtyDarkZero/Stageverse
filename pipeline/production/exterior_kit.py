"""Show night outside the building: what a touring production and the house put on the plaza, at real size.

Every piece is built in its own frame (z up from the plaza; +u = away from the building, the way arriving fans come
from; v across) and placed by build_exterior_assets.py.

  gate(lanes, k)   an entry gate: a truss portal with the gate's header (GATE A to F), a walk-through detector, a
                   bag table under a pop-up tent and a ticket scanner per lane, queue rails out to the approach,
                   barricade in StageVerse jackets closing the line either side, a floodlight tower at each end,
                   feather flags along the queue
  merch_booth()    a truss merch stand: back wall, counter, lit header
  food_truck(k)    a catering truck with a serving hatch, awning, counter and menu header
  high_table()     a standing table
  trailer()        a 53 ft tour trailer in StageVerse livery with its tractor
  tour_bus()       a sleeper coach
  crew_fence(n)    barricade with the crew-only sign
Slots: the production's own (Steel, SteelBlack, Aluminium, Console, ChairPlastic, TentFabric, Skirt, Glass, Ballast,
Fixture, PAGrille, Tape, CableRamp, Screen, WorkLight, EdgeLight, BrandBanner, BrandScrim) plus the sign sheet
BrandSigns (T_Prod_BrandSigns, 2 x 8 strips of 8:1) and FloodLight (a white lamp face).
"""
from __future__ import annotations

import math

import numpy as np

import foh_kit

LANE = 3.0          # one entry lane, centre to centre (m)
GATE_H = 6.0        # underside of the gate's header truss
QUEUE = 5           # queue rail sections (2.2 m) out from the detectors
SIGN = {"bag": 6, "tickets": 7, "box": 8, "merch": 9, "food": 10, "touring": 11, "tonight": 12, "crew": 13, "exit": 14,
        "ada": 15}


def cell(k):
    """UVs of sign k on the sheet (bottom left, bottom right, top right, top left)."""
    u0, v1 = (k % 2) / 2, 1.0 - (k // 2) / 8
    return ((u0, v1 - 0.125), (u0 + 0.5, v1 - 0.125), (u0 + 0.5, v1), (u0, v1))


def wheel(m, c, r, w, axis="v", mat="Skirt", seg=14):
    """A tyre and its hub: a cylinder lying on its side, its axle along u or v."""
    ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    ring = np.c_[r * np.cos(ang), r * np.sin(ang)]
    for rr, ww, mt in ((1.0, 1.0, mat), (0.55, 1.04, "Aluminium")):
        a = np.c_[ring[:, 0] * rr, np.full(seg, -w * ww / 2), ring[:, 1] * rr]
        b = np.c_[ring[:, 0] * rr, np.full(seg, w * ww / 2), ring[:, 1] * rr]
        v = np.r_[a, b, [[0, -w * ww / 2, 0], [0, w * ww / 2, 0]]]
        if axis == "u":
            v = v[:, [1, 0, 2]] * [1, -1, 1]
        f = []
        for i in range(seg):
            j = (i + 1) % seg
            f += [[i, seg + j, j], [i, seg + i, seg + j], [2 * seg, i, j], [2 * seg + 1, seg + j, seg + i]]
        m.add(v + np.asarray(c, float), f, mt)


def rack(k, a, b):
    """One section of bare bike-rack barricade from a to b (u, v): light enough to run in long queue lines."""
    a, b = np.array(a, float), np.array(b, float)
    t = (b - a) / np.linalg.norm(b - a)
    out = np.array([-t[1], t[0]])
    for z in (0.14, 1.08):
        k.beam((a[0], a[1], z), (b[0], b[1], z), 0.035, "Steel")
    for i in range(5):
        p = a + (b - a) * i / 4
        k.beam((p[0], p[1], 0.14 if 0 < i < 4 else 0.0), (p[0], p[1], 1.08), 0.035 if i in (0, 4) else 0.018, "Steel")
    for p in (a + t * 0.3, b - t * 0.3):
        k.beam((p[0] - out[0] * 0.3, p[1] - out[1] * 0.3, 0.012), (p[0] + out[0] * 0.3, p[1] + out[1] * 0.3, 0.012), 0.024, "Steel")


def tent(k, u, v, size=3.0, eave=2.25, peak=3.25):
    """A pop-up canopy: four legs, a black pyramid roof and a valance."""
    h = size / 2
    for su in (-1, 1):
        for sv in (-1, 1):
            k.beam((u + su * (h - 0.03), v + sv * (h - 0.03), 0.0), (u + su * (h - 0.03), v + sv * (h - 0.03), eave), 0.04, "Aluminium")
    c = [k.P(u - h, v - h, eave), k.P(u + h, v - h, eave), k.P(u + h, v + h, eave), k.P(u - h, v + h, eave)]
    top = k.P(u, v, peak)
    for i in range(4):
        p, q = c[i], c[(i + 1) % 4]
        lo = np.array([0, 0, 0.26])
        for a, b in ((p, q), (q, p)):          # each side its own vertices: seen from outside and from underneath
            k.m.add([a, b, top], [[0, 1, 2]], "TentFabric")
            k.m.add([a - lo, b - lo, b, a], [[0, 1, 2], [0, 2, 3]], "TentFabric")


def detector(k, u, v):
    """A walk-through metal detector: two side panels, a header with a status light, feet."""
    for s in (-1, 1):
        k.box(u, v + s * 0.55, 1.1, (0.58, 0.08, 2.2), "ChairPlastic")
        k.box(u, v + s * 0.55, 0.02, (0.74, 0.20, 0.04), "Console")
        k.box(u + 0.295, v + s * 0.55, 1.45, (0.006, 0.05, 1.3), "WorkLight")      # the zone lights down each panel
    k.box(u, v, 2.26, (0.58, 1.18, 0.12), "ChairPlastic")
    k.box(u + 0.293, v, 2.26, (0.006, 0.5, 0.07), "WorkLight")


def bag_table(k, u, v):
    """A folding table along the lane with search trays."""
    k.box(u, v, 0.74, (1.8, 0.72, 0.04), "ChairPlastic")
    for su in (-1, 1):
        for sv in (-1, 1):
            k.beam((u + su * 0.8, v + sv * 0.30, 0.0), (u + su * 0.8, v + sv * 0.30, 0.72), 0.03, "Steel")
    for du in (-0.5, 0.15):
        k.box(u + du, v, 0.80, (0.5, 0.36, 0.09), "Console")


def scanner(k, u, v):
    """A ticket scanner on a pedestal, its screen to the arriving fan."""
    k.box(u, v, 0.02, (0.4, 0.4, 0.04), "SteelBlack")
    k.beam((u, v, 0.04), (u, v, 1.05), 0.07, "SteelBlack")
    k.box(u, v, 1.17, (0.16, 0.26, 0.30), "Console")
    k.screen((u + 0.082, v, 1.19), (1, 0, 0), 0.20, 0.20)
    k.box(u + 0.082, v, 1.045, (0.006, 0.22, 0.03), "EdgeLight")


def flood_tower(k, u, v, face_u=-1.0, h=7.5):
    """A floodlight tower: ballast, a mast, a head of four LED floods tipped down toward face_u."""
    k.box(u, v, 0.35, (1.3, 1.3, 0.7), "Ballast")
    k.beam((u, v, 0.7), (u, v, h), 0.14, "Steel")
    k.beam((u, v - 1.1, h), (u, v + 1.1, h), 0.08, "Steel")
    t = math.radians(30) * (1 if face_u > 0 else -1)
    R = foh_kit.Ry(t)
    for dv in (-0.85, -0.28, 0.28, 0.85):
        k.box(u + face_u * 0.12, v + dv, h - 0.05, (0.14, 0.46, 0.34), "Fixture", R)
        n = R @ np.array([face_u, 0.0, 0.0])
        c = np.array([u + face_u * 0.12, v + dv, h - 0.05]) + n * 0.075
        k.panel(tuple(c), tuple(n), 0.40, 0.28, "FloodLight")


def flag(k, u, v, h=4.6):
    """A feather flag: a weighted base, a pole, a tall printed sail readable from both sides."""
    k.box(u, v, 0.04, (0.5, 0.5, 0.08), "SteelBlack")
    k.beam((u, v, 0.08), (u, v, h), 0.035, "Aluminium")
    w, z0 = 0.85, 0.9
    p = [k.P(u, v + 0.03, z0), k.P(u, v + 0.03 + w, z0), k.P(u, v + 0.03 + w, h - 0.05), k.P(u, v + 0.03, h - 0.05)]
    uv = ((0.08, 1), (0.08, 0), (0.92, 0), (0.92, 1))                # the wordmark reads up the pole
    k.m.quad(p, "BrandBanner", uv)
    k.m.quad([p[1], p[0], p[3], p[2]], "BrandBanner", ((0.08, 0), (0.08, 1), (0.92, 1), (0.92, 0)))


def gate(Mesh, lanes, letter):
    """An entry gate `lanes` wide, its header reading GATE <letter index 0..5>. -> (Mesh, lamps [(u, v, z)])."""
    from build_steel_assets import T30, base, truss
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    W = lanes * LANE
    hw = W / 2
    # the portal: two towers and a header truss, the gate's name both ways, what each side of the line is for
    for s in (-1, 1):
        truss(m, (0.0, s * (hw + 0.9), 0.06), (0.0, s * (hw + 0.9), GATE_H + T30), T30)
        base(m, (0.0, s * (hw + 0.9)), 0.0, size=1.5)
    truss(m, (0.0, -hw - 0.9, GATE_H + T30 / 2), (0.0, hw + 0.9, GATE_H + T30 / 2), T30)
    bw = min(W - 1.0, 17.6)
    bh = bw / 8
    k.box(0.0, 0.0, GATE_H - bh / 2 - 0.05, (0.06, bw + 0.1, bh + 0.1), "SteelBlack")
    k.panel((0.04, 0, GATE_H - bh / 2 - 0.05), (1, 0, 0), bw, bh, "BrandSigns", cell(letter))
    k.panel((-0.04, 0, GATE_H - bh / 2 - 0.05), (-1, 0, 0), bw, bh, "BrandSigns", cell(SIGN["exit"]))
    k.box(0.0, 0.0, GATE_H - bh - 0.13, (0.05, bw, 0.03), "EdgeLight")
    sw = 4.0
    for s, what in ((-1, "bag"), (1, "tickets")):
        if W > bw + 2 * sw + 1.0:
            k.panel((0.04, s * (bw / 2 + 0.4 + sw / 2), GATE_H - 0.35), (1, 0, 0), sw, sw / 8, "BrandSigns", cell(SIGN[what]))
    # the lanes
    for i in range(lanes):
        v = -hw + LANE * (i + 0.5)
        detector(k, 0.0, v)
        bag_table(k, 1.9, v + 1.25)
        if i % 2 == 0:
            tent(k, 1.9, v + 1.5)
            k.panel((3.42, v + 1.5, 2.12), (1, 0, 0), 2.4, 0.3, "BrandSigns", cell(SIGN["bag"]))
        scanner(k, -3.2, v + 0.85)
        rack(k, (0.0, v + 0.66), (0.0, v + LANE - 0.66))                 # the line between two detectors
        k.box(0.0, v + LANE / 2, 0.62, (0.02, LANE - 1.4, 0.9), "Skirt")
    rack(k, (0.0, -hw - 0.5), (0.0, -hw + 0.84))
    # queue rails: one line between every two lanes, out to the approach; the outer two in StageVerse jackets
    for i in range(lanes + 1):
        v = -hw + LANE * i
        for j in range(QUEUE):
            a, b = (3.6 + 2.25 * j, v), (3.6 + 2.25 * (j + 1) - 0.05, v)
            if i in (0, lanes):
                k.bike_rack(a, b, "BrandScrim") if i == lanes else k.bike_rack(b, a, "BrandScrim")
            else:
                rack(k, a, b)
    # the line closed either side of the gate
    for s in (-1, 1):
        for j in range(6):
            a, b = (0.0, s * (hw + 1.8 + 2.25 * j)), (0.0, s * (hw + 1.8 + 2.25 * (j + 1) - 0.05))
            k.bike_rack(b, a, "BrandScrim") if s > 0 else k.bike_rack(a, b, "BrandScrim")
    # light and colour on the approach
    lamps = []
    for s in (-1, 1):
        flood_tower(k, 6.0, s * (hw + 3.2), face_u=-1.0)
        lamps.append((5.5, s * (hw + 3.2), 7.3))
        for j in range(3):                                   # flags outside the outer queue rail
            flag(k, 4.6 + 4.6 * j, hw + 1.0 if s > 0 else -hw - 1.9)
    return m, lamps


def high_table(Mesh):
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    k.box(0, 0, 0.02, (0.5, 0.5, 0.04), "SteelBlack")
    k.beam((0, 0, 0.04), (0, 0, 1.06), 0.06, "SteelBlack")
    m.cyl((0, 0, 1.06), 0.38, 0.035, "Console", 14)
    return m


def merch_booth(Mesh):
    """A truss merch stand 6 m wide and 3 m deep, open to +u. -> (Mesh, lamps)."""
    from build_steel_assets import T12, truss
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    W, D, H = 6.0, 3.0, 3.2
    for su in (-1, 1):
        for sv in (-1, 1):
            truss(m, (su * D / 2, sv * W / 2, 0.0), (su * D / 2, sv * W / 2, H), T12)
            k.box(su * D / 2, sv * W / 2, 0.02, (0.5, 0.5, 0.04), "SteelBlack")
    for su in (-1, 1):
        truss(m, (su * D / 2, -W / 2, H), (su * D / 2, W / 2, H), T12)
    for sv in (-1, 1):
        truss(m, (-D / 2, sv * W / 2, H), (D / 2, sv * W / 2, H), T12)
        k.panel((0, sv * (W / 2 - 0.16), H / 2), (0, -sv, 0), D - 0.4, H - 0.3, "BrandScrim")          # side walls
        k.panel((0, sv * (W / 2 - 0.15), H / 2), (0, sv, 0), D - 0.4, H - 0.3, "Skirt")
    k.box(0, 0, H + 0.17, (D + 0.3, W + 0.3, 0.04), "TentFabric")                                         # roof
    k.panel((-D / 2 + 0.17, 0, H / 2 + 0.1), (1, 0, 0), W - 0.4, (W - 0.4) / 4, "BrandBanner")             # back wall
    k.panel((-D / 2 + 0.16, 0, H / 2), (1, 0, 0), W - 0.4, H - 0.3, "Skirt")
    k.panel((-D / 2 + 0.15, 0, H / 2), (-1, 0, 0), W - 0.4, H - 0.3, "Skirt")
    k.panel((D / 2 + 0.16, 0, H - 0.2), (1, 0, 0), W - 0.3, (W - 0.3) / 8, "BrandSigns", cell(SIGN["merch"]))  # header
    k.box(D / 2 + 0.13, 0, H - 0.2, (0.04, W - 0.2, (W - 0.3) / 8 + 0.08), "SteelBlack")
    k.box(D / 2 + 0.1, 0, H - 0.66, (0.05, W - 0.6, 0.03), "EdgeLight")
    k.box(D / 2 - 0.35, 0, 0.5, (0.7, W - 0.5, 1.0), "Console")                                           # counter
    k.box(D / 2 - 0.35, 0, 1.02, (0.78, W - 0.42, 0.04), "SteelBlack")
    k.panel((D / 2 + 0.005, 0, 0.5), (1, 0, 0), W - 0.6, 0.9, "BrandScrim", ((0, 0), (6, 0), (6, 1), (0, 1)))
    for j, v in enumerate((-2.0, -0.7, 0.6, 1.9)):                                                        # folded stock
        for z in range(2 + j % 2):
            k.box(D / 2 - 0.4, v, 1.07 + 0.06 * z, (0.34, 0.30, 0.05), ("ChairPlastic", "Skirt", "Tape")[(j + z) % 3])
    for v in (-2.2, 0.0, 2.2):                                                                            # stock cartons behind
        k.box(-D / 2 + 0.7, v, 0.25, (0.6, 0.5, 0.5), "Ballast")
        k.box(-D / 2 + 0.7, v + 0.04, 0.72, (0.55, 0.45, 0.42), "Ballast")
    return m, [(0.3, 0.0, H - 0.3)]


def food_truck(Mesh, k_=0):
    """A catering truck 7 m long, serving from its +u side; the cab toward -v. k_: 0 black, 1 white."""
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    body, trim = (("Console", "Tape"), ("ChairPlastic", "SteelBlack"))[k_ % 2]
    L, W, H, z0 = 4.9, 2.3, 2.5, 0.75
    vb = 0.9                                                              # the box's centre along v
    k.box(0, vb, z0 + H / 2, (W, L, H), body)
    k.box(0, vb, z0 + H + 0.03, (W + 0.06, L + 0.06, 0.06), trim)
    k.box(0, vb, z0 - 0.08, (W - 0.3, L + 1.9, 0.16), "SteelBlack")       # chassis
    # the cab
    cv = vb - L / 2 - 0.95
    k.box(0, cv, z0 + 0.75, (W - 0.15, 1.9, 1.7), body)
    k.box(0, cv - 0.96, z0 + 1.15, (W - 0.4, 0.02, 0.75), "Glass")
    for s in (-1, 1):
        k.box(s * (W / 2 - 0.07), cv - 0.1, z0 + 1.15, (0.02, 1.0, 0.6), "Glass")
        k.box(s * 0.75, cv - 0.97, z0 + 0.25, (0.3, 0.02, 0.16), "EdgeLight")
    k.box(0, cv - 0.98, z0 - 0.02, (W - 0.1, 0.12, 0.26), "SteelBlack")
    for s in (-1, 1):
        wheel(m, (s * (W / 2 - 0.16), cv, 0.42), 0.42, 0.28, axis="u")
        wheel(m, (s * (W / 2 - 0.16), vb + L / 2 - 1.2, 0.42), 0.42, 0.28, axis="u")
    # the serving side: hatch, propped flap, counter, menu header, lights
    hw, hh, hz = 3.0, 1.05, z0 + 1.55
    k.box(W / 2 + 0.006, vb, hz, (0.012, hw, hh), "Glass")
    k.box(W / 2 + 0.01, vb, hz, (0.006, hw - 0.08, hh - 0.08), "Skirt")                     # the dark of the kitchen
    k.box(W / 2 + 0.014, vb, hz + hh / 2 - 0.1, (0.006, hw - 0.3, 0.05), "EdgeLight")       # its work light
    for j, (dv, w_, h_) in enumerate(((-0.95, 0.7, 0.5), (-0.1, 0.8, 0.34), (0.85, 0.75, 0.56))):  # fryer, griddle, fridge
        k.box(W / 2 + 0.014, vb + dv, hz - hh / 2 + 0.04 + h_ / 2, (0.006, w_, h_), "Aluminium")
    for s in (-1, 1):                                                     # arches over the wheels
        for wv in (cv, vb + L / 2 - 1.2):
            k.box(s * (W / 2 + 0.005), wv, 0.86, (0.03, 1.1, 0.16), trim)
    R = foh_kit.Ry(math.radians(-72))
    k.box(W / 2 + 0.52, vb, hz + hh / 2 + 0.2, (0.03, hw + 0.1, 1.1), trim, R)
    for s in (-1, 1):
        k.beam((W / 2 + 0.02, vb + s * (hw / 2 - 0.1), hz + hh / 2 - 0.1), (W / 2 + 0.95, vb + s * (hw / 2 - 0.1), hz + hh / 2 + 0.34), 0.025, "Aluminium")
    k.box(W / 2 + 0.2, vb, hz - hh / 2 - 0.03, (0.4, hw + 0.1, 0.04), "Aluminium")
    k.box(W / 2 - 0.06, vb, z0 + H + 0.3, (0.05, 3.5, 0.5), "SteelBlack")                   # the roof sign, clear of the flap
    k.panel((W / 2 - 0.03, vb, z0 + H + 0.3), (1, 0, 0), 3.4, 3.4 / 8, "BrandSigns", cell(SIGN["food"]))
    k.panel((W / 2 + 0.012, vb, z0 + 0.5), (1, 0, 0), 2.0, 0.5, "BrandBanner")
    k.box(-W / 2 - 0.006, vb + 0.6, z0 + 1.2, (0.012, 0.8, 1.9), trim)   # the door on the far side
    k.box(0, vb + L / 2 + 0.01, z0 + 1.0, (W - 0.5, 0.02, 1.7), trim)    # rear doors
    k.box(0.5, vb, z0 + H + 0.2, (0.7, 0.9, 0.3), "PAGrille")            # roof extractor
    return m, [(W / 2 + 1.0, vb, 3.1)]


def trailer(Mesh):
    """A 53 ft box trailer in StageVerse livery with its tractor, nose toward +u. Length 22 m."""
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    L, W, H, z0 = 16.15, 2.6, 2.85, 1.2
    k.box(0, 0, z0 + H / 2, (L, W, H), "Console")
    for u in (-L / 2 + 0.03, L / 2 - 0.03):
        k.box(u, 0, z0 + H / 2, (0.08, W + 0.04, H + 0.04), "Aluminium")
    for z in (z0 + 0.02, z0 + H - 0.02):
        k.box(0, 0, z, (L, W + 0.04, 0.07), "Aluminium")
    for s in (-1, 1):
        k.panel((0.6, s * (W / 2 + 0.006), z0 + H / 2 + 0.25), (0, s, 0), 9.0, 2.25, "BrandBanner")
        k.panel((-5.6, s * (W / 2 + 0.006), z0 + 0.42), (0, s, 0), 4.4, 0.55, "BrandSigns", cell(SIGN["touring"]))
        k.box(-1.0, s * (W / 2 - 0.25), z0 - 0.35, (5.5, 0.03, 0.7), "Console")       # side skirts
    for s in (-1, 1):                                                                   # rear doors and lock rods
        k.box(-L / 2 - 0.012, s * 0.64, z0 + H / 2, (0.02, 1.24, H - 0.12), "SteelBlack")
        for dv in (0.25, 0.9):
            k.beam((-L / 2 - 0.03, s * dv, z0 + 0.1), (-L / 2 - 0.03, s * dv, z0 + H - 0.1), 0.025, "Aluminium")
    k.box(-L / 2 + 0.1, 0, 0.55, (0.08, W - 0.2, 0.1), "Steel")                        # underride bar
    for s in (-1, 1):
        k.beam((-L / 2 + 0.1, s * 0.9, 0.55), (-L / 2 + 0.1, s * 0.9, z0), 0.06, "Steel")
        k.box(-L / 2 - 0.02, s * 1.1, 1.0, (0.02, 0.3, 0.12), "EdgeLight")
    k.box(-L / 2 + 2.6, 0, z0 - 0.12, (3.6, W - 0.5, 0.24), "SteelBlack")              # bogie
    for u in (-L / 2 + 1.9, -L / 2 + 3.2):
        for s in (-1, 1):
            wheel(m, (u, s * (W / 2 - 0.3), 0.52), 0.52, 0.56, axis="v")
    for s in (-1, 1):                                                                   # landing gear
        k.beam((L / 2 - 3.4, s * 0.8, 0.06), (L / 2 - 3.4, s * 0.8, z0), 0.1, "Steel")
        k.box(L / 2 - 3.4, s * 0.8, 0.03, (0.3, 0.3, 0.06), "Steel")
    # the tractor: frame, sleeper cab, hood, stacks, tanks
    u0 = L / 2 - 1.3                                                                    # the fifth wheel
    k.box(u0 + 2.4, 0, 0.78, (7.4, 1.0, 0.3), "SteelBlack")
    k.box(u0, 0, 1.06, (1.0, 1.1, 0.14), "Steel")
    cu = u0 + 3.2
    k.box(cu, 0, 2.45, (2.9, 2.5, 3.0), "SteelBlack")                                   # sleeper and cab
    k.box(cu - 0.2, 0, 4.05, (2.2, 2.4, 0.25), "SteelBlack")                            # roof fairing
    k.box(cu + 2.35, 0, 1.75, (1.9, 2.3, 1.5), "SteelBlack")                            # hood
    k.box(cu + 3.32, 0, 1.65, (0.04, 1.3, 1.0), "PAGrille")                             # grille
    k.box(cu + 3.34, 0, 0.82, (0.14, 2.5, 0.34), "Aluminium")                           # bumper
    R = foh_kit.Ry(math.radians(18))
    k.box(cu + 1.44, 0, 3.15, (0.03, 2.25, 0.95), "Glass", R)                           # windscreen
    for s in (-1, 1):
        k.box(cu + 0.75, s * 1.256, 3.05, (1.1, 0.012, 0.75), "Glass")
        k.box(cu + 3.3, s * 0.85, 1.45, (0.02, 0.34, 0.2), "EdgeLight")
        k.beam((cu - 1.3, s * 1.1, 1.0), (cu - 1.3, s * 1.1, 4.2), 0.13, "Aluminium")   # stacks
        k.box(cu + 0.2, s * 1.08, 0.86, (1.5, 0.5, 0.56), "Aluminium")                  # fuel tanks
        wheel(m, (cu + 2.5, s * 1.02, 0.52), 0.52, 0.34, axis="v")
        for u in (u0 - 0.65, u0 + 0.65):
            wheel(m, (u, s * 0.98, 0.52), 0.52, 0.58, axis="v")
    return m


def tour_bus(Mesh):
    """A sleeper coach 13.7 m long, nose toward +u."""
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    L, W, H, z0 = 13.7, 2.55, 3.3, 0.42
    k.box(0, 0, z0 + H / 2, (L, W, H), "SteelBlack")
    k.box(0, 0, z0 + H + 0.1, (L - 1.6, W - 0.5, 0.2), "SteelBlack")
    for s in (-1, 1):
        k.box(-0.4, s * (W / 2 + 0.006), z0 + 2.25, (L - 2.4, 0.012, 0.95), "Glass")             # the window band
        k.box(0, s * (W / 2 + 0.008), z0 + 1.55, (L - 0.2, 0.012, 0.06), "Aluminium")
        k.box(0, s * (W / 2 + 0.008), z0 + 0.5, (L - 4.0, 0.012, 0.9), "Console")                # bay doors
        k.panel((-3.0, s * (W / 2 + 0.016), z0 + 1.05), (0, s, 0), 3.6, 0.9, "BrandBanner")
        k.box(L / 2 + 0.006, s * 0.85, z0 + 0.55, (0.012, 0.4, 0.18), "EdgeLight")
        for u in (L / 2 - 2.2, -L / 2 + 2.4, -L / 2 + 3.7):
            wheel(m, (u, s * (W / 2 - 0.18), 0.5), 0.5, 0.32, axis="v")
    k.box(L / 2 + 0.006, 0, z0 + 2.2, (0.012, W - 0.25, 1.5), "Glass")                           # windscreen
    k.box(L / 2 - 1.1, W / 2 + 0.01, z0 + 1.15, (0.9, 0.012, 2.0), "Glass")                      # the door
    k.box(-L / 2 - 0.006, 0, z0 + 1.3, (0.012, W - 0.3, 1.9), "Console")
    return m


def crew_fence(Mesh, n):
    """n sections of jacketed barricade along v with the crew-only sign every fourth section, its outside to +u."""
    m = Mesh()
    k = foh_kit.Kit(m, (0.0, 0.0))
    L = n * 2.25
    for j in range(n):
        a, b = (0.0, -L / 2 + 2.25 * j), (0.0, -L / 2 + 2.25 * (j + 1) - 0.05)
        k.bike_rack(b, a, "BrandScrim" if j % 4 else "Skirt")
        if j % 4 == 0:
            k.panel((0.045, (a[1] + b[1]) / 2, 0.62), (1, 0, 0), 2.1, 2.1 / 8, "BrandSigns", cell(SIGN["crew"]))
    return m
