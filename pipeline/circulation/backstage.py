"""Backstage for Stadium_Main: the artist's way from the dressing room to the stage.

The stage stands at the -x end. The stand behind it is not sold (its seats are behind the stage line), and the model
has a walkway through the middle of that stand: an open channel at z 1.86 from the front row (x -75) back to a doorway
in its head wall (x -81.1 to -81.4, 2.4 m wide, lintel at z 3.6), with nothing behind the doorway or under the seats.
This builds what is missing, all of it under the seats where nothing else stands:

  - a ramp from the channel down through the doorway (its floor is cut out of the channel: one entry in "cuts") to a
    backstage level at z 0.6, in a tunnel with lit floor edges;
  - a corridor across the foot of the tunnel and five rooms off it: the artist's dressing room straight ahead of the
    tunnel, dancers and catering on one side, wardrobe and the production office on the other. They are the venue's
    locker rooms staged as dressing rooms: open locker stalls round the walls with costumes hanging in them, make-up
    mirrors ringed with lamps, wardrobe rails, a lounge, flight cases;
  - from the channel's front end a ramp over the field wall up to stage height, and a walkway behind the middle LED
    column to the gap between it and the next one, where the artist steps onto the stage;
  - a gold line on the floor all the way, and signs.

Everything is in venue metres, axis-aligned (x toward the far end of the field, the stage end is -x). build() adds to
the lights and signs lists of build_circulation_assets.py, which exports the mesh and writes the data.
"""
from __future__ import annotations

import numpy as np

import build_suite_assets as suites
from build_floor_assets import Mesh

ZB = 0.60                       # backstage floor
ZCH = 1.86                      # the stand's own walkway (channel) floor
STAGE_Z = 2.50                  # the stage deck
DECK_BACK = -72.0               # the deck's upstage edge; the LED columns stand on it from here to x -70
GAP_Y = (4.0, 6.0)              # the gap between the middle LED column (y -4..4) and the next (y 6..12)
RAMP_TOP, RAMP_FOOT = -78.5, -84.5
HEAD_WALL = (-81.4, -81.1)      # the model's wall with the doorway
DOOR_HALF = 1.20
CUT_HALF = 1.68                 # the channel narrows to 3.4 m at its front end: the cut stays inside its walls
CORR = (-87.5, -84.5)
ROOMS_X = (-97.5, -87.7)
ROOM_H, CORR_H = 3.2, 3.0
ROOMS = (("production", -24.0, -16.2), ("wardrobe", -16.0, -6.2), ("artist", -6.0, 6.0), ("dancers", 6.2, 16.0),
         ("catering", 16.2, 24.0))
BRIDGE = (-76.6, -73.2)         # the ramp from the channel up to stage height
WALK = (-73.2, DECK_BACK)       # the walkway behind the LED column


def ramp_z(x):
    return ZCH + (x - RAMP_TOP) * (ZCH - ZB) / (RAMP_TOP - RAMP_FOOT)


def bridge_z(x):
    return ZCH + (BRIDGE[0] - x) * (STAGE_Z - ZCH) / (BRIDGE[0] - BRIDGE[1])


def B(m, x, y, z, mat):
    m.box(((x[0] + x[1]) / 2, (y[0] + y[1]) / 2, (z[0] + z[1]) / 2), (abs(x[1] - x[0]), abs(y[1] - y[0]), abs(z[1] - z[0])), mat)


def slope(m, x, y, zf, thick, mat):
    """A sloping slab between x[0] and x[1] across y, its top at zf(x)."""
    x0, x1 = min(x), max(x)
    v = [[x0, y[0], zf(x0) - thick], [x1, y[0], zf(x1) - thick], [x1, y[1], zf(x1) - thick], [x0, y[1], zf(x0) - thick],
         [x0, y[0], zf(x0)], [x1, y[0], zf(x1)], [x1, y[1], zf(x1)], [x0, y[1], zf(x0)]]
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6],
         [3, 0, 4], [3, 4, 7]]
    m.add(np.array(v, float), f, mat)


def wall_y(m, x, y, z, holes, mat):
    """A wall running along y (x = its two faces) with openings: holes are (y from, y to, top z)."""
    marks = sorted({y[0], y[1], *[q for h in holes for q in h[:2]]})
    for a, b in zip(marks, marks[1:]):
        top = next((h[2] for h in holes if h[0] <= a + 1e-6 and h[1] >= b - 1e-6), None)
        if top is None:
            B(m, x, (a, b), z, mat)
        elif z[1] - top > 1e-3:
            B(m, x, (a, b), (top, z[1]), mat)


def lamp(m, lights, x, y, z):
    B(m, (x - 0.3, x + 0.3), (y - 0.3, y + 0.3), (z - 0.03, z), "CeilingLight")
    lights.append([round(x, 2), round(y, 2), round(z - 0.3, 2)])


def board(signs, art, at, facing, w, h):
    signs.append({"art": art, "at_m": [round(float(q), 3) for q in at], "facing": [float(facing[0]), float(facing[1])],
                  "w_m": w, "h_m": h})


# ---------------- what stands in the rooms (own frames: the wall behind at +x, y along it, z up) ----------------
GARMENTS = ("Gold", "Velvet", "Fascia", "Leather", "Upholstery", "Gold", "Fascia", "Velvet")


def locker(k=0):
    """One open locker stall, 1.1 m wide: side fins, a bench with a cushion, a shelf with a lit underside, a rail
    with costumes on hangers, a name plate."""
    m = Mesh()
    for y in (-0.53, 0.53):
        m.box((0.35, y, 1.1), (0.7, 0.04, 2.2), "WoodVeneer")
    m.box((0.69, 0, 1.1), (0.02, 1.06, 2.2), "LuxWall")
    m.box((0.35, 0, 0.42), (0.7, 1.02, 0.06), "WoodVeneer")
    m.box((0.33, 0, 0.47), (0.6, 0.96, 0.05), "Leather")
    m.box((0.35, 0, 0.2), (0.66, 1.02, 0.36), "LuxGloss")
    m.box((0.35, 0, 1.85), (0.7, 1.02, 0.04), "WoodVeneer")
    m.box((0.4, 0, 1.82), (0.5, 0.9, 0.012), "CoveLight")
    m.beam((0.4, -0.5, 1.7), (0.4, 0.5, 1.7), 0.025, "BrushedSteel")
    for i, y in enumerate((-0.3, -0.05, 0.22)):
        m.box((0.4, y, 1.18), (0.42, 0.05, 0.98), GARMENTS[(k + i) % len(GARMENTS)])
    m.box((0.0, 0, 2.08), (0.012, 0.5, 0.1), "Gold")
    return m


def makeup():
    """A make-up station, 1.6 m wide: marble counter, a mirror ringed with lamps, a chair."""
    m = Mesh()
    m.box((0.45, 0, 0.74), (0.5, 1.5, 0.06), "LuxMarble")
    m.box((0.45, 0, 0.36), (0.44, 1.4, 0.7), "LuxGloss")
    m.box((0.685, 0, 1.45), (0.02, 1.2, 0.9), "Mirror")
    for y, w, z, h in ((0, 1.36, 1.94, 0.06), (0, 1.36, 0.96, 0.06), (-0.65, 0.06, 1.45, 0.92), (0.65, 0.06, 1.45, 0.92)):
        m.box((0.68, y, z), (0.03, w, h), "CoveLight")
    for y in (-0.4, -0.15, 0.2, 0.45):
        m.cyl((0.42, y, 0.77), 0.03, 0.12 if y > 0 else 0.07, "Gold" if y > 0 else "Porcelain", 8)
    m.box((-0.25, 0, 0.5), (0.45, 0.46, 0.05), "Leather")                 # the chair, facing the mirror
    m.box((-0.47, 0, 0.8), (0.03, 0.46, 0.35), "Leather")
    for x in (-0.44, -0.06):
        for y in (-0.2, 0.2):
            m.box((x, y, 0.24), (0.03, 0.03, 0.48), "Gold")
    return m


def rack(k=0):
    """A rolling wardrobe rail, 1.8 m, full of costumes."""
    m = Mesh()
    for y in (-0.9, 0.9):
        m.box((0, y, 0.9), (0.03, 0.03, 1.7), "BrushedSteel")
        m.box((0, y, 0.06), (0.5, 0.04, 0.04), "BrushedSteel")
    m.beam((0, -0.9, 1.74), (0, 0.9, 1.74), 0.03, "BrushedSteel")
    for i, y in enumerate(np.linspace(-0.75, 0.75, 11)):
        m.box((0, float(y), 1.2 - 0.1 * (i % 3)), (0.44, 0.06, 1.0 - 0.2 * (i % 3)), GARMENTS[(k + i) % len(GARMENTS)])
    return m


def flight_case(w=1.2, d=0.6, h=0.8):
    m = Mesh()
    m.box((0, 0, h / 2 + 0.1), (d, w, h), "Fascia")
    for z in (0.11, h + 0.09):
        m.box((0, 0, z), (d + 0.02, w + 0.02, 0.03), "BrushedSteel")
    for y in (-w / 2, w / 2):
        m.box((0, y, h / 2 + 0.1), (d + 0.02, 0.03, h), "BrushedSteel")
    for x in (-d / 2 + 0.08, d / 2 - 0.08):
        for y in (-w / 2 + 0.1, w / 2 - 0.1):
            m.cyl((x, y, 0.0), 0.05, 0.1, "Fixture", 8)
    return m


def desk():
    """A production desk with two screens and a chair (the wall behind at +x)."""
    m = Mesh()
    m.box((0.3, 0, 0.74), (0.75, 1.6, 0.04), "WoodVeneer")
    for y in (-0.75, 0.75):
        m.box((0.3, y, 0.36), (0.7, 0.04, 0.72), "BrushedSteel")
    for y in (-0.35, 0.35):
        m.box((0.5, y, 1.02), (0.03, 0.6, 0.36), "Fixture")
        m.box((0.482, y, 1.02), (0.01, 0.56, 0.32), "Screen")
        m.box((0.5, y, 0.8), (0.12, 0.2, 0.08), "Fixture")
    m.box((-0.3, 0, 0.48), (0.46, 0.46, 0.06), "Upholstery")
    m.box((-0.52, 0, 0.8), (0.04, 0.44, 0.5), "Upholstery")
    m.cyl((-0.3, 0, 0.0), 0.03, 0.46, "BrushedSteel", 8)
    m.cyl((-0.3, 0, 0.0), 0.25, 0.03, "BrushedSteel", 12)
    return m


def build(lights, signs):
    """-> (the backstage as one mesh, what the other steps need to know about it, the cuts in the venue)"""
    m = Mesh()
    x_room0, x_room1 = ROOMS_X
    cx0, cx1 = CORR
    y_lo, y_hi = ROOMS[0][1] - 0.2, ROOMS[-1][2] + 0.2

    # ---- the ramp down through the model's doorway, and the tunnel ----
    slope(m, (HEAD_WALL[0], RAMP_TOP), (-CUT_HALF, CUT_HALF), ramp_z, 0.2, "Concrete")
    slope(m, (RAMP_FOOT, HEAD_WALL[0]), (-DOOR_HALF, DOOR_HALF), ramp_z, 0.2, "Concrete")
    for s in (-1, 1):
        B(m, (HEAD_WALL[1], RAMP_TOP), sorted((s * CUT_HALF, s * (CUT_HALF + 0.08))), (0.9, ZCH + 0.05), "Concrete")   # kerbs
        B(m, HEAD_WALL, sorted((s * DOOR_HALF, s * 2.1)), (0.7, ZCH + 0.10), "Concrete")          # the jambs, carried down
        B(m, (RAMP_FOOT, HEAD_WALL[0]), sorted((s * DOOR_HALF, s * (DOOR_HALF + 0.2))), (ZB - 0.2, 3.6), "Fascia")
        slope(m, (RAMP_FOOT, HEAD_WALL[0]), sorted((s * (DOOR_HALF - 0.03), s * DOOR_HALF)), lambda x: ramp_z(x) + 0.09, 0.05, "CoveLight")
        slope(m, (RAMP_FOOT, HEAD_WALL[0]), sorted((s * (DOOR_HALF - 0.015), s * DOOR_HALF)), lambda x: ramp_z(x) + 1.1, 0.03, "Gold")
    B(m, (RAMP_FOOT, HEAD_WALL[0]), (-DOOR_HALF - 0.2, DOOR_HALF + 0.2), (3.5, 3.6), "LuxCeiling")
    lamp(m, lights, -83.0, 0.0, 3.5)

    # ---- the corridor ----
    B(m, (cx0, cx1), (y_lo, y_hi), (ZB - 0.15, ZB), "Concrete")
    B(m, (cx0, cx1), (y_lo, y_hi), (ZB + CORR_H, ZB + CORR_H + 0.1), "LuxCeiling")
    wall_y(m, (cx1, cx1 + 0.2), (y_lo, y_hi), (ZB - 0.15, ZB + CORR_H), [(-DOOR_HALF, DOOR_HALF, ZB + 2.5)], "Plaster")
    for y in (y_lo - 0.2, y_hi):
        B(m, (x_room0 - 0.2, cx1 + 0.2), (y, y + 0.2), (ZB - 0.15, ZB + ROOM_H), "Plaster")
    for ya, yb in ((y_lo, -DOOR_HALF - 0.01), (DOOR_HALF + 0.01, y_hi)):  # black skirting and a gold line, tunnel side
        B(m, (cx1 - 0.02, cx1), (ya, yb), (ZB, ZB + 0.3), "Fascia")
        B(m, (cx1 - 0.015, cx1), (ya, yb), (ZB + 1.1, ZB + 1.13), "Gold")
    for y in np.arange(y_lo + 3.0, y_hi - 1.0, 6.0):
        lamp(m, lights, (cx0 + cx1) / 2, float(y), ZB + CORR_H)
    B(m, ((cx0 + cx1) / 2 - 0.04, (cx0 + cx1) / 2 + 0.04), (y_lo + 0.3, y_hi - 0.3), (ZB + CORR_H - 0.012, ZB + CORR_H - 0.002), "CoveLight")
    board(signs, "bs_stage_ahead", (cx1 - 0.03, 0.0, ZB + 2.75), (-1, 0), 1.6, 0.4)

    # ---- the rooms ----
    doors, rooms = [], []
    for k, (name, y0, y1) in enumerate(ROOMS):
        yd = 0.0 if name == "artist" else (y0 + y1) / 2
        doors.append((yd - 0.7, yd + 0.7, ZB + 2.3))
        floor = "Carpet" if name in ("artist", "dancers") else "Tile"
        B(m, (x_room0, x_room1), (y0, y1), (ZB - 0.15, ZB), floor)
        B(m, (x_room0, x_room1), (y0 - 0.2, y1 + 0.2), (ZB + ROOM_H, ZB + ROOM_H + 0.1), "LuxCeiling")
        if k:
            B(m, (x_room0, x_room1), (y0 - 0.2, y0), (ZB - 0.15, ZB + ROOM_H), "LuxWall" if name in ("artist", "dancers") else "Plaster")
        # a cove of warm light round the ceiling, lamps
        for a, b in (((x_room0 + 0.15, x_room1 - 0.15), (y0 + 0.1, y0 + 0.16)), ((x_room0 + 0.15, x_room1 - 0.15), (y1 - 0.16, y1 - 0.1)),
                     ((x_room0 + 0.1, x_room0 + 0.16), (y0 + 0.15, y1 - 0.15)), ((x_room1 - 0.16, x_room1 - 0.1), (y0 + 0.15, y1 - 0.15))):
            B(m, a, b, (ZB + ROOM_H - 0.1, ZB + ROOM_H - 0.04), "CoveLight")
        for lx in (x_room0 + 2.6, x_room1 - 2.6):
            for ly in ((y0 + y1) / 2,) if y1 - y0 < 9 else (y0 + (y1 - y0) * 0.27, y0 + (y1 - y0) * 0.73):
                lamp(m, lights, lx, ly, ZB + ROOM_H)
        board(signs, f"bs_{name}", (cx0 + 0.03, yd, ZB + 2.62), (1, 0), 1.6 if name == "artist" else 1.2, 0.4 if name == "artist" else 0.3)
        rooms.append({"id": name, "from_m": [x_room0, y0], "to_m": [x_room1, y1], "floor_z_m": ZB, "door_m": [x_room1 + 0.1, yd, ZB]})
    B(m, (x_room0 - 0.2, x_room0), (y_lo, y_hi), (ZB - 0.15, ZB + ROOM_H), "Plaster")
    wall_y(m, (x_room1, cx0), (y_lo, y_hi), (ZB, ZB + ROOM_H), doors, "Plaster")
    B(m, (x_room1, cx0), (y_lo, y_hi), (ZB - 0.15, ZB), "Concrete")        # the floor carries through the doorways
    for a, b, _ in doors:                                                  # gold door frames
        for y in (a - 0.04, b):
            B(m, (x_room1 - 0.02, cx0 + 0.02), (y, y + 0.04), (ZB, ZB + 2.3), "Gold")
        B(m, (x_room1 - 0.02, cx0 + 0.02), (a - 0.04, b + 0.04), (ZB + 2.3, ZB + 2.34), "Gold")

    def put(mesh, x, y, yaw):
        m.merge(mesh, [(x, y, ZB, yaw)])

    stalls = [locker(k) for k in range(4)]
    # the artist's room: lockers along the back wall, make-up along one side, a lounge on the other
    ya0, ya1 = ROOMS[2][1], ROOMS[2][2]
    for i, y in enumerate(np.arange(ya0 + 0.65, ya1 - 0.6, 1.1)):
        put(stalls[i % 4], x_room0 + 0.72, float(y), 180.0)               # yaw 180: the stall's back to the -x wall
    for x in (-95.6, -93.6, -91.6):
        put(makeup(), x, ya1 - 0.72, 90.0)                                # back to the +y wall
    put(suites.sofa(), -93.2, ya0 + 0.75, -90.0)                          # the sofa's back to the -y wall
    put(suites.coffee_table(), -93.2, ya0 + 2.0, -90.0)
    put(suites.lounge_chair(), -95.3, ya0 + 2.0, 180.0)
    put(suites.lounge_chair(), -91.1, ya0 + 2.0, 0.0)
    B(m, (-95.9, -90.5), (ya0 + 0.35, ya0 + 3.4), (ZB + 0.004, ZB + 0.014), "Gold")
    B(m, (-95.8, -90.6), (ya0 + 0.45, ya0 + 3.3), (ZB + 0.008, ZB + 0.02), "Velvet")
    B(m, (x_room0, x_room0 + 0.02), (ya0, ya1), (ZB, ZB + ROOM_H), "LuxWall")                  # walnut on the other two walls
    for ya, yb in ((ya0, -0.74), (0.74, ya1)):
        B(m, (x_room1 - 0.02, x_room1), (ya, yb), (ZB, ZB + ROOM_H), "LuxWall")
    m.merge(suites.tv(), [(x_room1 - 0.1, 2.2, ZB + 1.9, 0.0)])            # a show monitor by the door
    put(rack(0), -90.3, 2.6, 90.0)
    put(rack(3), -90.3, -2.4, 90.0)
    put(suites.buffet(), x_room1 - 0.38, 4.4, -90.0)                       # its back to the +x wall
    for j, y in enumerate((-3.6, -4.7)):
        put(flight_case(), x_room1 - 0.5, y, 0.0)
    # dancers: lockers on two walls, a row of make-up mirrors, rails
    yd0, yd1 = ROOMS[3][1], ROOMS[3][2]
    for i, y in enumerate(np.arange(yd0 + 0.65, yd1 - 0.6, 1.1)):
        put(stalls[(i + 1) % 4], x_room0 + 0.72, float(y), 180.0)
    for x in np.arange(-96.0, -89.5, 1.7):
        put(makeup(), float(x), yd1 - 0.72, 90.0)
    for i, x in enumerate(np.arange(-95.9, -89.6, 1.1)):
        put(stalls[(i + 2) % 4], float(x), yd0 + 0.72, -90.0)
    put(rack(1), -92.6, (yd0 + yd1) / 2, 0.0)
    # wardrobe: rails, a work table, a mirror, cases
    yw0, yw1 = ROOMS[1][1], ROOMS[1][2]
    for i, y in enumerate(np.arange(yw0 + 1.6, yw1 - 1.0, 1.9)):
        put(rack(i), -95.6, float(y), 0.0)
        put(rack(i + 4), -92.6, float(y), 0.0)
    B(m, (-90.6, -88.8), (yw0 + 3.0, yw0 + 6.0), (ZB + 0.86, ZB + 0.9), "WoodVeneer")
    for x in (-90.5, -88.9):
        for y in (yw0 + 3.1, yw0 + 5.9):
            B(m, (x - 0.03, x + 0.03), (y - 0.03, y + 0.03), (ZB, ZB + 0.86), "BrushedSteel")
    B(m, (-96.0, -92.0), (yw1 - 0.03, yw1 - 0.01), (ZB + 0.3, ZB + 2.3), "Mirror")
    for y in (yw0 + 0.9, yw0 + 2.2):
        put(flight_case(), x_room1 - 0.5, y, 0.0)
    # catering: two buffets, high tables, a fridge wall
    yc0, yc1 = ROOMS[4][1], ROOMS[4][2]
    for x in (-95.5, -92.5):
        put(suites.buffet(), x, yc1 - 0.38, 0.0)
    for x, y in ((-95.0, yc0 + 2.6), (-92.0, yc0 + 3.4), (-89.6, yc0 + 2.4)):
        put(suites.high_top(), x, y, 0.0)
    B(m, (x_room0 + 0.02, x_room0 + 0.7), (yc0 + 0.6, yc0 + 3.0), (ZB, ZB + 2.0), "BrushedSteel")
    B(m, (x_room0 + 0.7, x_room0 + 0.72), (yc0 + 0.7, yc0 + 2.9), (ZB + 0.1, ZB + 1.9), "GlassClear")
    # production: desks along the back wall, a show screen, cases
    yp0, yp1 = ROOMS[0][1], ROOMS[0][2]
    for y in np.arange(yp0 + 1.3, yp1 - 0.9, 2.0):
        put(desk(), x_room0 + 0.75, float(y), 180.0)
    m.merge(suites.tv(), [(-92.5, yp0 + 0.1, ZB + 1.9, -90.0)])
    for x in (-91.0, -89.6):
        put(flight_case(1.0, 0.6, 1.0), x, yp1 - 0.6, 90.0)

    # ---- up to the stage: a ramp over the field wall, a walkway behind the middle LED column ----
    slope(m, (BRIDGE[1], BRIDGE[0]), (-CUT_HALF, CUT_HALF), bridge_z, 0.12, "Concrete")
    B(m, WALK, (-CUT_HALF, GAP_Y[1]), (STAGE_Z - 0.12, STAGE_Z), "Concrete")
    for x in (WALK[0] + 0.1, WALK[1] - 0.1):                              # scaffold legs
        for y in (-CUT_HALF + 0.1, 2.0, GAP_Y[1] - 0.1):
            B(m, (x - 0.03, x + 0.03), (y - 0.03, y + 0.03), (-0.02, STAGE_Z - 0.12), "BrushedSteel")
    rails = [((-75.0, BRIDGE[1]), (-CUT_HALF, -CUT_HALF), bridge_z), ((-75.0, BRIDGE[1]), (CUT_HALF, CUT_HALF), bridge_z)]
    for (xa, xb), (ya, _), zf in rails:                                   # rails where the ramp leaves the channel's walls
        m.beam((xa, ya, zf(xa) + 1.05), (xb, ya, zf(xb) + 1.05), 0.04, "BrushedSteel")
        for x in np.linspace(xa, xb, 3):
            m.beam((float(x), ya, zf(float(x))), (float(x), ya, zf(float(x)) + 1.05), 0.04, "BrushedSteel")
    for a, b in (((WALK[0], -CUT_HALF), (WALK[1], -CUT_HALF)), ((WALK[0], CUT_HALF), (WALK[0], GAP_Y[1])),
                 ((WALK[0], GAP_Y[1]), (WALK[1], GAP_Y[1]))):
        m.beam((a[0], a[1], STAGE_Z + 1.05), (b[0], b[1], STAGE_Z + 1.05), 0.04, "BrushedSteel")
        for t in np.linspace(0, 1, 4):
            p = (a[0] + (b[0] - a[0]) * float(t), a[1] + (b[1] - a[1]) * float(t))
            m.beam((p[0], p[1], STAGE_Z), (p[0], p[1], STAGE_Z + 1.05), 0.04, "BrushedSteel")

    # the open-air part is dark at show time: lit edges all the way, and a work light on three rail posts
    for s in (-1, 1):
        ye = sorted((s * (CUT_HALF - 0.1), s * (CUT_HALF - 0.05)))
        B(m, (RAMP_TOP, BRIDGE[0]), ye, (ZCH + 0.004, ZCH + 0.03), "CoveLight")
        slope(m, (BRIDGE[1], BRIDGE[0]), ye, lambda x: bridge_z(x) + 0.03, 0.026, "CoveLight")
    B(m, WALK, (-CUT_HALF + 0.05, -CUT_HALF + 0.1), (STAGE_Z + 0.002, STAGE_Z + 0.03), "CoveLight")
    B(m, WALK, (GAP_Y[1] - 0.1, GAP_Y[1] - 0.05), (STAGE_Z + 0.002, STAGE_Z + 0.03), "CoveLight")
    B(m, (WALK[0] + 0.05, WALK[0] + 0.1), (CUT_HALF, GAP_Y[1] - 0.1), (STAGE_Z + 0.002, STAGE_Z + 0.03), "CoveLight")
    for x, y, z in ((-75.0, -CUT_HALF, bridge_z(-75.0)), (-75.0, CUT_HALF, bridge_z(-75.0)), (WALK[0], GAP_Y[1], STAGE_Z)):
        B(m, (x - 0.07, x + 0.07), (y - 0.07, y + 0.07), (z + 1.07, z + 1.19), "CoveLight")
        lights.append([round(x + 0.3, 2), round(y - 0.3 * np.sign(y), 2), round(z + 1.5, 2)])

    # ---- the way to the stage: a gold line on the floor, signs ----
    centre = [-60.0, 0.0, STAGE_Z]
    gy = sum(GAP_Y) / 2
    xw = (WALK[0] + WALK[1]) / 2
    path = [[-93.0, 0.0, ZB], [x_room1 + 0.1, 0.0, ZB], [RAMP_FOOT, 0.0, ZB], [RAMP_TOP, 0.0, ZCH], [BRIDGE[0], 0.0, ZCH],
            [BRIDGE[1], 0.0, STAGE_Z], [xw, 0.0, STAGE_Z], [xw, gy, STAGE_Z], [DECK_BACK + 2.5, gy, STAGE_Z], centre]
    B(m, (-93.0, RAMP_FOOT), (-0.06, 0.06), (ZB + 0.002, ZB + 0.008), "Gold")
    slope(m, (RAMP_FOOT, RAMP_TOP), (-0.06, 0.06), lambda x: ramp_z(x) + 0.008, 0.006, "Gold")
    B(m, (RAMP_TOP, BRIDGE[0]), (-0.06, 0.06), (ZCH + 0.004, ZCH + 0.012), "Gold")
    slope(m, (BRIDGE[1], BRIDGE[0]), (-0.06, 0.06), lambda x: bridge_z(x) + 0.008, 0.006, "Gold")
    B(m, (WALK[0], xw + 0.06), (-0.06, 0.06), (STAGE_Z + 0.002, STAGE_Z + 0.008), "Gold")
    B(m, (xw - 0.06, xw + 0.06), (0.06, gy + 0.06), (STAGE_Z + 0.002, STAGE_Z + 0.008), "Gold")
    B(m, (xw + 0.06, WALK[1]), (gy - 0.06, gy + 0.06), (STAGE_Z + 0.002, STAGE_Z + 0.008), "Gold")
    board(signs, "bs_stage_ahead", (x_room1 - 0.03, 0.0, ZB + 2.62), (-1, 0), 1.6, 0.4)          # in the artist's room, over the door
    board(signs, "bs_backstage", (HEAD_WALL[1] + 0.03, 0.0, 3.85), (1, 0), 1.6, 0.4)             # on the lintel, seen from the channel
    board(signs, "bs_stage_L", (DECK_BACK - 0.03, 0.0, STAGE_Z + 2.2), (-1, 0), 1.6, 0.45)       # on the back of the LED column: left

    cuts = [{"why": "the ramp from the end stand's walkway down to backstage", "origin": [0.0, 0.0], "out": [1.0, 0.0],
             "u": [HEAD_WALL[0] - 0.05, RAMP_TOP], "v": [-CUT_HALF, CUT_HALF], "z": [ZCH - 0.08, ZCH + 0.09]}]      # the walkway is two skins, at 1.86 and 1.90
    portals = [{"at_m": [x, 0.0, ZCH], "radius_m": 2.6} for x in (-80.0, -77.5, -75.0)]
    info = {"note": "Backstage under the stand behind the stage (venue metres). The artist starts in the dressing room "
                    "and walks path_m to the stage kit's centre mark.",
            "floor_z_m": ZB, "rooms": rooms,
            "artist_start": {"at_m": path[0], "yaw_deg": 0.0, "room": "artist"},
            "path_m": path, "stage_entrance_m": [DECK_BACK, gy, STAGE_Z], "stage_mark": {"id": "center", "at_m": centre},
            "walk_m": round(sum(float(np.linalg.norm(np.subtract(a, b))) for a, b in zip(path, path[1:])), 1)}
    return m, info, cuts, portals
