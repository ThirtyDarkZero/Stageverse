"""Backstage for Stadium_Main: the artist's way from the dressing room to the stage.

The stage stands at the -x end. The stand behind it is not sold (its seats are behind the stage line), and the model
has a walkway through the middle of that stand: an open channel at z 1.86 from the front row (x -75) back to a doorway
in its head wall (x -81.1 to -81.3, 2.5 m wide, a beam over it at z 3.65), with nothing behind the doorway or under
the seats. This builds what is missing, all of it under the seats where nothing else stands:

  - a ramp from the channel down through the doorway (its floor is cut out of the channel and the doorway's jambs are
    cut back to the channel's own walls: two entries in "cuts") to a backstage level at z -0.5, in a tunnel 5 m wide
    whose ceiling climbs with the seats over it: 2.6 m clear under the model's beam at the doorway, 15 ft (4.6 m)
    from 4 m in;
  - a corridor 5.3 m wide across the foot of the tunnel and five rooms off it, all 15 ft high: the artist's dressing
    room straight ahead of the tunnel, dancers and catering on one side, wardrobe and the production office on the
    other. They are the venue's locker rooms staged as dressing rooms: open locker stalls round the walls, make-up
    mirrors ringed with lamps, a lounge;
  - the show's wardrobe (wardrobe.py): Arizona's look and her four dancers' on tailor's forms, on rolling rails and
    in open wardrobe trunks, heels under them; the label's merch on slat walls and rails and in cartons; road cases
    along the corridor and in the rooms; a show monitor in every room and at the tunnel mouth (slot Screen: the
    show's camera feed in Unreal); the sponsor's and StageVerse's lit boards and the tour's posters on the walls;
  - from the channel's front end a ramp over the field wall up to stage height, and a walkway behind the middle LED
    column to the gap between it and the next one, where the artist steps onto the stage;
  - a gold line on the floor all the way, and signs.

Everything is in venue metres, axis-aligned (x toward the far end of the field, the stage end is -x). build() adds to
the lights and signs lists of build_circulation_assets.py, which exports the mesh and writes the data.
"""
from __future__ import annotations

import numpy as np

import build_suite_assets as suites
import wardrobe as wd
from build_floor_assets import Mesh

ZB = -0.50                      # backstage floor
ZCH = 1.86                      # the stand's own walkway (channel) floor
STAGE_Z = 2.50                  # the stage deck
DECK_BACK = -72.0               # the deck's upstage edge; the LED columns stand on it from here to x -70
GAP_Y = (4.0, 6.0)              # the gap between the middle LED column (y -4..4) and the next (y 6..12)
RAMP_TOP, RAMP_FOOT = -77.0, -88.2
HEAD_WALL = (-81.36, -81.06)    # the model's wall with the doorway (its two skins at -81.32 and -81.10)
LINTEL = 3.65                   # the underside of the model's beam over the doorway
DOOR_HALF = 1.60                # the doorway once its jambs are cut back to the channel's walls and lined
CUT_HALF = 1.68                 # the channel is 3.4 m wide at its narrowest: the cuts stay inside its walls
TUN_HALF = 2.50                 # the tunnel under the seats
CORR = (-93.5, -88.2)
ROOMS_X = (-104.0, -93.7)
ROOM_H = CORR_H = 4.60          # 15 ft
ROOM_DOOR = (2.0, 2.8)
ROOMS = (("production", -28.0, -19.2), ("wardrobe", -19.0, -7.2), ("artist", -7.0, 7.0), ("dancers", 7.2, 19.0),
         ("catering", 19.2, 28.0))
BRIDGE = (-76.6, -73.2)         # the ramp from the channel up to stage height
WALK = (-73.2, DECK_BACK)       # the walkway behind the LED column


def soffit(x):
    """Just under the seats over the tunnel (measured on the model: 3.87 at x -81.45, 5.90 at -88.2, in steps)."""
    return 3.74 + 0.30 * (-81.4 - x)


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


def prism(m, x, y, z0, zf, mat):
    """A wall or block between x[0] and x[1] across y, flat underneath at z0, its top at zf(x)."""
    x0, x1 = min(x), max(x)
    v = [[x0, y[0], z0], [x1, y[0], z0], [x1, y[1], z0], [x0, y[1], z0],
         [x0, y[0], zf(x0)], [x1, y[0], zf(x1)], [x1, y[1], zf(x1)], [x0, y[1], zf(x0)]]
    f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6],
         [3, 0, 4], [3, 4, 7]]
    m.add(np.array(v, float), f, mat)


def lamp(m, lights, x, y, z):
    B(m, (x - 0.3, x + 0.3), (y - 0.3, y + 0.3), (z - 0.03, z), "CeilingLight")
    lights.append([round(x, 2), round(y, 2), round(z - 0.3, 2)])


def board(signs, art, at, facing, w, h):
    signs.append({"art": art, "at_m": [round(float(q), 3) for q in at], "facing": [float(facing[0]), float(facing[1])],
                  "w_m": w, "h_m": h})


def lightbox(m, signs, art, wall, facing, w, h):
    """A lit board in a black box with a gold surround, on a wall. wall: the middle of the board on the wall's face;
    facing: the way the wall looks, (+-1, 0) or (0, +-1)."""
    fx, fy = facing
    c = np.array(wall, float)
    out = np.array([fx, fy, 0.0])
    for depth, grow, mat in ((0.035, 0.14, "Gold"), (0.055, 0.06, "Fascia")):
        size = (depth, w + grow, h + grow) if fx else (w + grow, depth, h + grow)
        m.box(c + out * depth / 2, size, mat)
    board(signs, art, c + out * 0.06, facing, w, h)


# ---------------- what stands in the rooms (own frames: the wall behind at +x, y along it, z up) ----------------
HANGS = (("robe", "fur", "sleeves"), ("fur", "skirt", "robe"), ("sleeves", "robe", "skirt"), ("robe", "sleeves", "fur"))


def locker(k=0):
    """One open locker stall, 1.1 m wide: side fins, a bench with a cushion, a shelf with a lit underside, a rail
    with a robe and pieces of the show's wardrobe on hangers, folded tees, heels on the shelf, a name plate."""
    m = Mesh()
    for y in (-0.53, 0.53):
        m.box((0.35, y, 1.1), (0.7, 0.04, 2.2), "WoodVeneer")
    m.box((0.69, 0, 1.1), (0.02, 1.06, 2.2), "LuxWall")
    m.box((0.35, 0, 0.42), (0.7, 1.02, 0.06), "WoodVeneer")
    m.box((0.33, 0, 0.47), (0.6, 0.96, 0.05), "Leather")
    m.box((0.35, 0, 0.2), (0.66, 1.02, 0.36), "LuxGloss")
    m.box((0.35, 0, 1.85), (0.7, 1.02, 0.04), "WoodVeneer")
    m.box((0.4, 0, 1.82), (0.5, 0.9, 0.012), "CoveLight")
    m.beam((0.35, -0.5, 1.7), (0.35, 0.5, 1.7), 0.025, "BrushedSteel")
    for kind, y in zip(HANGS[k % 4], (-0.3, -0.02, 0.26)):
        m.merge(wd.short(kind), [(0.35, y, 1.69, 0.0)])
    m.merge(wd.folded(3 + k % 3, k), [(0.33, -0.3 if k % 2 else 0.3, 0.495, 0.0)])
    if k % 2 == 0:
        m.merge(wd.heels(), [(0.36, 0.2, 1.87, 0.0)])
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


def desk():
    """A production desk with two screens and a chair (the wall behind at +x)."""
    m = Mesh()
    m.box((0.3, 0, 0.74), (0.75, 1.6, 0.04), "WoodVeneer")
    for y in (-0.75, 0.75):
        m.box((0.3, y, 0.36), (0.7, 0.04, 0.72), "BrushedSteel")
    for y in (-0.35, 0.35):
        m.merge(wd.monitor(0.56, frame=False), [(0.47, y, 1.02, 0.0)])
        m.box((0.5, y, 0.8), (0.12, 0.2, 0.08), "Fixture")
    m.box((-0.3, 0, 0.48), (0.46, 0.46, 0.06), "Upholstery")
    m.box((-0.52, 0, 0.8), (0.04, 0.44, 0.5), "Upholstery")
    m.cyl((-0.3, 0, 0.0), 0.03, 0.46, "BrushedSteel", 8)
    m.cyl((-0.3, 0, 0.0), 0.25, 0.03, "BrushedSteel", 12)
    return m


def work_table():
    """The wardrobe's work table (the wall behind at +x): a sewing machine, an iron, folded pieces."""
    m = Mesh()
    m.box((0.45, 0, 0.88), (0.8, 2.0, 0.04), "WoodVeneer")
    for x in (0.1, 0.8):
        for y in (-0.95, 0.95):
            m.box((x, y, 0.43), (0.04, 0.04, 0.86), "BrushedSteel")
    m.box((0.45, 0, 0.3), (0.74, 1.9, 0.03), "WoodVeneer")
    m.box((0.5, -0.5, 0.94), (0.2, 0.42, 0.08), "Porcelain")                # the sewing machine
    m.box((0.5, -0.68, 1.08), (0.16, 0.08, 0.2), "Porcelain")
    m.box((0.5, -0.47, 1.2), (0.16, 0.5, 0.1), "Porcelain")
    m.box((0.5, -0.28, 1.08), (0.1, 0.07, 0.16), "Porcelain")
    m.cyl((0.5, -0.74, 1.25), 0.03, 0.06, "Gold", 8)                        # a spool
    m.box((0.35, 0.25, 0.96), (0.12, 0.24, 0.1), "BrushedSteel")            # the iron
    m.box((0.35, 0.25, 1.03), (0.03, 0.16, 0.03), "Fixture")
    m.merge(wd.folded(5, 1), [(0.5, 0.7, 0.9, 0.0)])
    m.merge(wd.folded(4, 3), [(0.45, 0.4, 0.315, 0.0), (0.45, -0.4, 0.315, 0.0)])
    return m


def shoe_rack():
    """Three shelves of the show's heels (the wall behind at +x), 1.4 m wide."""
    m = Mesh()
    for z in (0.18, 0.5, 0.82):
        m.box((0.2, 0, z), (0.36, 1.4, 0.025), "WoodVeneer")
        for i, y in enumerate((-0.5, -0.17, 0.17, 0.5)):
            m.merge(wd.heels(clear=(i + int(z * 10)) % 2 == 0), [(0.2, y, z + 0.013, 0.0)])
    for y in (-0.7, 0.7):
        m.box((0.2, y, 0.5), (0.36, 0.025, 1.0), "BrushedSteel")
    return m


def build(lights, signs):
    """-> (the backstage as one mesh, what the other steps need to know about it, the cuts in the venue)"""
    m = Mesh()
    x_room0, x_room1 = ROOMS_X
    cx0, cx1 = CORR
    y_lo, y_hi = ROOMS[0][1] - 0.2, ROOMS[-1][2] + 0.2
    zc = ZB + CORR_H                                                      # the ceilings

    def put(mesh, x, y, yaw, z=0.0):
        m.merge(mesh, [(x, y, ZB + z, yaw)])

    # ---- the ramp down through the model's doorway, and the tunnel under the seats ----
    xt0, xt1 = RAMP_FOOT, HEAD_WALL[0]
    slope(m, (HEAD_WALL[1], RAMP_TOP), (-CUT_HALF, CUT_HALF), ramp_z, 0.2, "Concrete")
    slope(m, HEAD_WALL, (-DOOR_HALF - 0.1, DOOR_HALF + 0.1), ramp_z, 0.2, "Concrete")
    slope(m, (xt0, xt1), (-TUN_HALF, TUN_HALF), ramp_z, 0.2, "Concrete")
    top = lambda x: soffit(x) - 0.02  # noqa: E731
    for s in (-1, 1):
        ys = lambda a, b: tuple(sorted((s * a, s * b)))  # noqa: E731
        B(m, (HEAD_WALL[1], RAMP_TOP), ys(CUT_HALF, CUT_HALF + 0.08), (0.6, ZCH + 0.05), "Concrete")          # kerbs
        B(m, HEAD_WALL, ys(DOOR_HALF, DOOR_HALF + 0.1), (0.55, LINTEL + 0.01), "Fascia")                    # the doorway's lining
        B(m, (HEAD_WALL[0] + 0.02, HEAD_WALL[1] - 0.02), ys(DOOR_HALF + 0.1, 2.35), (0.55, ZCH + 0.10), "Concrete")   # the model's wall, carried down
        B(m, (xt1 - 0.2, xt1), ys(DOOR_HALF, TUN_HALF + 0.2), (ZB - 0.2, top(xt1)), "Fascia")               # the tunnel's front wall
        prism(m, (xt0, xt1), ys(TUN_HALF, TUN_HALF + 0.2), ZB - 0.2, top, "Fascia")                         # its sides
        slope(m, (xt0, xt1), ys(TUN_HALF - 0.04, TUN_HALF), lambda x: ramp_z(x) + 0.09, 0.05, "CoveLight")
        slope(m, (xt0, xt1), ys(TUN_HALF - 0.015, TUN_HALF), lambda x: ramp_z(x) + 1.1, 0.03, "Gold")
        slope(m, HEAD_WALL, ys(DOOR_HALF - 0.012, DOOR_HALF), lambda x: ramp_z(x) + 1.1, 0.03, "Gold")
    B(m, HEAD_WALL, (-DOOR_HALF - 0.1, DOOR_HALF + 0.1), (LINTEL - 0.10, LINTEL + 0.01), "Fascia")
    B(m, (xt1 - 0.2, xt1), (-DOOR_HALF, DOOR_HALF), (LINTEL - 0.10, top(xt1)), "Fascia")
    slope(m, (xt0, xt1), (-TUN_HALF - 0.2, TUN_HALF + 0.2), top, 0.08, "LuxCeiling")
    for x in (-83.2, -86.0):
        lamp(m, lights, x, 0.0, top(x) - 0.2)
    xb = -85.0
    lightbox(m, signs, "brand_obsidian", (xb, -TUN_HALF, ramp_z(xb) + 2.45), (0, 1), 2.4, 0.8)
    lightbox(m, signs, "brand_stageverse", (xb, TUN_HALF, ramp_z(xb) + 2.45), (0, -1), 2.4, 0.8)

    # ---- the corridor ----
    B(m, (cx0, cx1), (y_lo, y_hi), (ZB - 0.15, ZB), "Concrete")
    B(m, (cx0, cx1), (y_lo, y_hi), (zc, zc + 0.1), "LuxCeiling")
    wall_y(m, (cx1, cx1 + 0.2), (y_lo, y_hi), (ZB - 0.15, zc + 0.1), [(-TUN_HALF, TUN_HALF, zc)], "Plaster")
    B(m, (cx1, cx1 + 0.2), (-TUN_HALF - 0.2, TUN_HALF + 0.2), (zc, top(cx1)), "Fascia")       # over the tunnel's mouth
    for y in (y_lo - 0.2, y_hi):
        B(m, (x_room0 - 0.2, cx1 + 0.2), (y, y + 0.2), (ZB - 0.15, zc + 0.1), "Plaster")
    for ya, yb in ((y_lo, -TUN_HALF - 0.01), (TUN_HALF + 0.01, y_hi)):  # black skirting and a gold line, tunnel side
        B(m, (cx1 - 0.02, cx1), (ya, yb), (ZB, ZB + 0.3), "Fascia")
        B(m, (cx1 - 0.015, cx1), (ya, yb), (ZB + 1.1, ZB + 1.13), "Gold")
    for y in np.arange(y_lo + 3.2, y_hi - 1.0, 7.4):
        lamp(m, lights, (cx0 + cx1) / 2, float(y), zc)
    for x in (cx0 + 1.2, cx1 - 1.2):
        B(m, (x - 0.04, x + 0.04), (y_lo + 0.3, y_hi - 0.3), (zc - 0.012, zc - 0.002), "CoveLight")
    board(signs, "bs_stage_R", (cx1 - 0.03, TUN_HALF + 1.0, ZB + 3.0), (-1, 0), 1.6, 0.45)
    board(signs, "bs_stage_L", (cx1 - 0.03, -TUN_HALF - 1.0, ZB + 3.0), (-1, 0), 1.6, 0.45)

    # ---- the rooms ----
    doors, rooms = [], []
    dw, dh = ROOM_DOOR
    for k, (name, y0, y1) in enumerate(ROOMS):
        yd = 0.0 if name == "artist" else (y0 + y1) / 2
        doors.append((yd - dw / 2, yd + dw / 2, ZB + dh))
        floor = "Carpet" if name in ("artist", "dancers") else "Tile"
        B(m, (x_room0, x_room1), (y0, y1), (ZB - 0.15, ZB), floor)
        B(m, (x_room0, cx0), (y0 - 0.2, y1 + 0.2), (zc, zc + 0.1), "LuxCeiling")
        if k:
            B(m, (x_room0, x_room1), (y0 - 0.2, y0), (ZB - 0.15, zc), "LuxWall" if name in ("artist", "dancers") else "Plaster")
        # a cove of warm light round the ceiling, lamps
        for a, b in (((x_room0 + 0.15, x_room1 - 0.15), (y0 + 0.1, y0 + 0.16)), ((x_room0 + 0.15, x_room1 - 0.15), (y1 - 0.16, y1 - 0.1)),
                     ((x_room0 + 0.1, x_room0 + 0.16), (y0 + 0.15, y1 - 0.15)), ((x_room1 - 0.16, x_room1 - 0.1), (y0 + 0.15, y1 - 0.15))):
            B(m, a, b, (zc - 0.1, zc - 0.04), "CoveLight")
        for lx in (x_room0 + 2.6, x_room1 - 2.6):
            for ly in ((y0 + y1) / 2,) if y1 - y0 < 9 else (y0 + (y1 - y0) * 0.27, y0 + (y1 - y0) * 0.73):
                lamp(m, lights, lx, ly, zc)
        board(signs, f"bs_{name}", (cx0 + 0.03, yd, ZB + dh + 0.32), (1, 0), 1.6 if name == "artist" else 1.2, 0.4 if name == "artist" else 0.3)
        rooms.append({"id": name, "from_m": [x_room0, y0], "to_m": [x_room1, y1], "floor_z_m": ZB, "door_m": [x_room1 + 0.1, yd, ZB]})
    B(m, (x_room0 - 0.2, x_room0), (y_lo, y_hi), (ZB - 0.15, zc + 0.1), "Plaster")
    wall_y(m, (x_room1, cx0), (y_lo, y_hi), (ZB, zc), doors, "Plaster")
    B(m, (x_room1, cx0), (y_lo, y_hi), (ZB - 0.15, ZB), "Concrete")        # the floor carries through the doorways
    for a, b, _ in doors:                                                  # gold door frames
        for y in (a - 0.04, b):
            B(m, (x_room1 - 0.02, cx0 + 0.02), (y, y + 0.04), (ZB, ZB + dh), "Gold")
        B(m, (x_room1 - 0.02, cx0 + 0.02), (a - 0.04, b + 0.04), (ZB + dh, ZB + dh + 0.04), "Gold")
    # boards between the doors, corridor side
    for y, art, w, h in ((-18.3, "brand_crest", 0.9, 1.8), (-6.5, "brand_stageverse", 2.4, 0.8), (6.5, "brand_obsidian", 2.4, 0.8),
                         (18.3, "brand_tour", 1.0, 1.5)):
        lightbox(m, signs, art, (cx0, y, ZB + 2.3), (1, 0), w, h)
    # and along the tunnel side, over the road cases
    for y, art, w, h in ((-25.0, "brand_stageverse_poster", 1.0, 1.5), (-20.6, "brand_tour", 1.0, 1.5), (-14.8, "brand_obsidian", 2.4, 0.8),
                         (9.0, "bs_daysheet", 1.2, 1.6), (13.6, "brand_stageverse", 2.4, 0.8), (21.4, "brand_obsidian_v8", 1.0, 1.5),
                         (25.4, "brand_tour", 1.0, 1.5)):
        lightbox(m, signs, art, (cx1, y, ZB + 2.6), (-1, 0), w, h)

    stalls = [locker(k) for k in range(4)]
    arizona = ["arizona", "fur", "arizona", "robe", "arizona", "skirt", "arizona", "fur", "arizona"]
    troupe = ["velvet", "sweetheart", "crochet", "wrap", "velvet", "sweetheart", "crochet", "wrap", "sleeves"]

    # the artist's room: lockers along the back wall, make-up along one side, a lounge on the other, her look on a
    # form and a rail of it by the door, a show monitor over the buffet
    ya0, ya1 = ROOMS[2][1], ROOMS[2][2]
    for i, y in enumerate(np.arange(-3.85, 3.9, 1.1)):
        put(stalls[i % 4], x_room0 + 0.72, float(y), 180.0)               # yaw 180: the stall's back to the -x wall
    for x in (-102.0, -100.0, -98.0, -96.0):
        put(makeup(), x, ya1 - 0.72, 90.0)                                # back to the +y wall
    put(suites.sofa(), -99.0, ya0 + 0.75, -90.0)                          # the sofa's back to the -y wall
    put(suites.coffee_table(), -99.0, ya0 + 2.0, -90.0)
    put(suites.lounge_chair(), -101.1, ya0 + 2.0, 180.0)
    put(suites.lounge_chair(), -96.9, ya0 + 2.0, 0.0)
    B(m, (-101.8, -96.2), (ya0 + 0.35, ya0 + 3.4), (ZB + 0.004, ZB + 0.014), "Gold")
    B(m, (-101.7, -96.3), (ya0 + 0.45, ya0 + 3.3), (ZB + 0.008, ZB + 0.02), "Velvet")
    B(m, (x_room0, x_room0 + 0.02), (ya0, ya1), (ZB, zc), "LuxWall")                      # walnut on the other two walls
    for ya, yb in ((ya0, -dw / 2 - 0.04), (dw / 2 + 0.04, ya1)):
        B(m, (x_room1 - 0.02, x_room1), (ya, yb), (ZB, zc), "LuxWall")
    put(wd.dress_form("arizona"), x_room0 + 0.85, -5.7, 180.0)
    put(wd.dress_form("arizona"), x_room0 + 0.85, 5.6, 180.0)
    put(wd.rail(arizona), -95.3, -3.1, 90.0)
    m.merge(wd.monitor(1.9), [(x_room1 - 0.1, 3.9, ZB + 2.35, 0.0)])       # the show monitor, by the door
    put(suites.buffet(), x_room1 - 0.38, 3.9, -90.0)                       # its back to the +x wall
    put(wd.road_case(), x_room1 - 0.5, -4.9, 0.0)
    put(wd.road_case(1.2, 0.6, 0.75), x_room1 - 0.5, -6.3, 0.0)
    lightbox(m, signs, "brand_tour", (-99.0, ya0, ZB + 2.7), (0, 1), 1.0, 1.5)
    lightbox(m, signs, "brand_obsidian", (-99.0, ya1, ZB + 3.1), (0, -1), 2.4, 0.8)
    # dancers: lockers on two walls, a row of make-up mirrors, two rails of their four looks, a monitor
    yd0, yd1 = ROOMS[3][1], ROOMS[3][2]
    for i, y in enumerate(np.arange(yd0 + 0.75, yd1 - 0.6, 1.1)):
        put(stalls[(i + 1) % 4], x_room0 + 0.72, float(y), 180.0)
    for x in np.arange(-101.8, -95.5, 1.8):
        put(makeup(), float(x), yd1 - 0.72, 90.0)
    for i, x in enumerate(np.arange(-101.9, -95.4, 1.1)):
        put(stalls[(i + 2) % 4], float(x), yd0 + 0.72, -90.0)
    put(wd.rail(troupe), -99.6, 11.6, 90.0)
    put(wd.rail(troupe[4:] + troupe[:4]), -99.6, 14.6, 90.0)
    m.merge(wd.monitor(1.6), [(x_room1 - 0.1, 16.6, ZB + 2.35, 0.0)])
    put(suites.lounge_chair(), x_room1 - 0.9, 9.4, 0.0)
    put(suites.lounge_chair(), x_room1 - 0.9, 10.6, 0.0)
    lightbox(m, signs, "brand_stageverse_poster", (x_room1, 10.0, ZB + 2.6), (-1, 0), 1.0, 1.5)
    # wardrobe: the five looks on forms along the back wall, four rails of them, two open trunks, a work table, a
    # mirror, the heels, and the label's merch on the door wall
    yw0, yw1 = ROOMS[1][1], ROOMS[1][2]
    for look, y in zip(("velvet", "sweetheart", "arizona", "crochet", "wrap"), (-17.4, -15.25, -13.1, -10.95, -8.8)):
        put(wd.dress_form(look), x_room0 + 0.85, y, 180.0)
        B(m, (x_room0 + 0.02, x_room0 + 0.04), (y - 0.7, y + 0.7), (ZB + 0.2, ZB + 2.5), "LuxWall")
        B(m, (x_room0 + 0.04, x_room0 + 0.06), (y - 0.6, y + 0.6), (ZB + 2.52, ZB + 2.56), "CoveLight")
    everything = ["arizona", "velvet", "sweetheart", "crochet", "wrap"]
    for i, (x, y) in enumerate(((-100.2, -16.0), (-100.2, -10.2), (-97.6, -16.0), (-97.6, -10.2))):
        put(wd.rail([everything[(i + j) % 5] for j in range(9)]), x, y, 0.0)
    put(wd.wardrobe_case(["arizona", "fur", "robe", "arizona"]), -100.6, yw0 + 0.42, -90.0)   # open to the room
    put(wd.wardrobe_case(["velvet", "wrap", "crochet", "sweetheart"]), -98.9, yw0 + 0.42, -90.0)
    put(work_table(), -101.0, yw1 - 0.02, 90.0)
    B(m, (-98.9, -96.3), (yw1 - 0.03, yw1 - 0.01), (ZB + 0.3, ZB + 2.5), "Mirror")
    B(m, (-98.96, -96.24), (yw1 - 0.012, yw1 - 0.002), (ZB + 0.24, ZB + 2.56), "Gold")
    put(shoe_rack(), -95.0, yw1 - 0.02, 90.0)
    put(wd.merch_wall(0, 4), x_room1 - 0.04, -16.55, 0.0)
    put(wd.merch_wall(8, 3), x_room1 - 0.04, -9.6, 0.0)
    m.merge(wd.monitor(1.42), [(-95.6, yw0 + 0.1, ZB + 2.35, -90.0)])
    # catering: two buffets, high tables, a fridge wall, a monitor
    yc0, yc1 = ROOMS[4][1], ROOMS[4][2]
    for x in (-101.5, -98.5):
        put(suites.buffet(), x, yc1 - 0.38, 0.0)
    for x, y in ((-100.5, yc0 + 2.6), (-97.5, yc0 + 3.6), (-95.6, yc0 + 2.2)):
        put(suites.high_top(), x, y, 0.0)
    B(m, (x_room0 + 0.02, x_room0 + 0.7), (yc0 + 0.6, yc0 + 3.0), (ZB, ZB + 2.0), "BrushedSteel")
    B(m, (x_room0 + 0.7, x_room0 + 0.72), (yc0 + 0.7, yc0 + 2.9), (ZB + 0.1, ZB + 1.9), "GlassClear")
    m.merge(wd.monitor(1.6), [(-98.0, yc0 + 0.1, ZB + 2.35, -90.0)])
    lightbox(m, signs, "brand_obsidian_v8", (x_room1, 26.4, ZB + 2.6), (-1, 0), 1.0, 1.5)
    # production: desks along the back wall, a wall of show screens, cases, the day sheet
    yp0, yp1 = ROOMS[0][1], ROOMS[0][2]
    for y in np.arange(yp0 + 1.3, yp1 - 0.9, 2.0):
        put(desk(), x_room0 + 0.75, float(y), 180.0)
    for x in (-100.7, -98.4):
        m.merge(wd.monitor(1.9), [(x, yp0 + 0.1, ZB + 2.35, -90.0)])
    for x in (-97.6, -96.2):
        put(wd.road_case(1.0, 0.6, 1.0), x, yp1 - 0.5, 90.0)
    lightbox(m, signs, "bs_daysheet", (-100.0, yp1, ZB + 2.0), (0, -1), 1.2, 1.6)

    # ---- the corridor: road cases along the tunnel side, the label's merch on its way out, a show monitor ----
    def case(w, d, h, y, on=0.0, lid=0.25):
        m.merge(wd.road_case(w, d, h, lid, wheels=not on), [(cx1 - 0.12 - d / 2, y, ZB + on, 0.0)])
    for w, d, h, y in ((1.2, 0.6, 0.75, 5.0), (1.2, 0.6, 0.75, 6.4), (0.6, 0.6, 1.1, 7.5), (1.6, 0.7, 0.9, 11.2), (1.2, 0.6, 0.75, 16.4),
                       (0.6, 0.6, 1.1, 17.5), (0.6, 0.6, 1.1, 18.25), (1.6, 0.7, 0.9, 19.6), (1.2, 0.6, 0.75, 23.2),
                       (1.2, 0.6, 0.75, -12.4), (1.2, 0.6, 0.75, -13.8), (1.6, 0.7, 0.9, -16.4), (0.6, 0.6, 1.1, -17.7),
                       (1.2, 0.6, 0.75, -22.6), (1.6, 0.7, 0.9, -24.2), (0.6, 0.6, 1.1, -26.2)):
        case(w, d, h, y)
    for y in (5.0, 16.4, -13.8, -22.6):                                    # a second case on some
        case(1.2, 0.6, 0.5, y, on=0.92, lid=0.16)
    put(wd.cartons(3), cx1 - 0.7, -5.6, 0.0)
    put(wd.cartons(2), cx1 - 0.7, -7.0, 0.0)
    put(wd.merch_rail(3), cx1 - 0.7, -9.4, 0.0)
    m.merge(wd.monitor(1.6), [(cx1 - 0.08, -6.2, ZB + 2.7, 0.0)])

    # ---- up to the stage: a ramp over the field wall, a walkway behind the middle LED column ----
    slope(m, (BRIDGE[1], BRIDGE[0]), (-CUT_HALF, CUT_HALF), bridge_z, 0.12, "Concrete")
    B(m, WALK, (-CUT_HALF, GAP_Y[1]), (STAGE_Z - 0.12, STAGE_Z), "Concrete")
    for x in (WALK[0] + 0.1, WALK[1] - 0.1):                              # scaffold legs
        for y in (-CUT_HALF + 0.1, 2.0, GAP_Y[1] - 0.1):
            B(m, (x - 0.03, x + 0.03), (y - 0.03, y + 0.03), (-0.02, STAGE_Z - 0.12), "BrushedSteel")
    rails = [((-75.0, BRIDGE[1]), (-CUT_HALF, -CUT_HALF), bridge_z), ((-75.0, BRIDGE[1]), (CUT_HALF, CUT_HALF), bridge_z)]
    for (xa, xb_), (ya, _), zf in rails:                                  # rails where the ramp leaves the channel's walls
        m.beam((xa, ya, zf(xa) + 1.05), (xb_, ya, zf(xb_) + 1.05), 0.04, "BrushedSteel")
        for x in np.linspace(xa, xb_, 3):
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
        slope(m, (HEAD_WALL[1], RAMP_TOP), ye, lambda x: ramp_z(x) + 0.03, 0.026, "CoveLight")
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
    x_start = -98.5
    path = [[x_start, 0.0, ZB], [x_room1 + 0.1, 0.0, ZB], [RAMP_FOOT, 0.0, ZB], [RAMP_TOP, 0.0, ZCH], [BRIDGE[0], 0.0, ZCH],
            [BRIDGE[1], 0.0, STAGE_Z], [xw, 0.0, STAGE_Z], [xw, gy, STAGE_Z], [DECK_BACK + 2.5, gy, STAGE_Z], centre]
    B(m, (x_start, RAMP_FOOT), (-0.06, 0.06), (ZB + 0.002, ZB + 0.008), "Gold")
    slope(m, (RAMP_FOOT, RAMP_TOP), (-0.06, 0.06), lambda x: ramp_z(x) + 0.008, 0.006, "Gold")
    B(m, (RAMP_TOP, BRIDGE[0]), (-0.06, 0.06), (ZCH + 0.004, ZCH + 0.012), "Gold")
    slope(m, (BRIDGE[1], BRIDGE[0]), (-0.06, 0.06), lambda x: bridge_z(x) + 0.008, 0.006, "Gold")
    B(m, (WALK[0], xw + 0.06), (-0.06, 0.06), (STAGE_Z + 0.002, STAGE_Z + 0.008), "Gold")
    B(m, (xw - 0.06, xw + 0.06), (0.06, gy + 0.06), (STAGE_Z + 0.002, STAGE_Z + 0.008), "Gold")
    B(m, (xw + 0.06, WALK[1]), (gy - 0.06, gy + 0.06), (STAGE_Z + 0.002, STAGE_Z + 0.008), "Gold")
    board(signs, "bs_stage_ahead", (x_room1 - 0.03, 0.0, ZB + dh + 0.32), (-1, 0), 1.6, 0.4)     # in the artist's room, over the door
    board(signs, "bs_backstage", (HEAD_WALL[1] + 0.03, 0.0, 3.87), (1, 0), 1.6, 0.4)             # on the beam, seen from the channel
    board(signs, "bs_stage_L", (DECK_BACK - 0.03, 0.0, STAGE_Z + 2.2), (-1, 0), 1.6, 0.45)       # on the back of the LED column: left

    cuts = [{"why": "the ramp from the end stand's walkway down to backstage", "origin": [0.0, 0.0], "out": [1.0, 0.0],
             "u": [HEAD_WALL[0] - 0.05, RAMP_TOP], "v": [-CUT_HALF, CUT_HALF], "z": [ZCH - 0.08, ZCH + 0.09]},      # the walkway is two skins, at 1.86 and 1.90
            {"why": "the backstage doorway's jambs, back to the walkway's own walls", "origin": [0.0, 0.0], "out": [1.0, 0.0],
             "u": [HEAD_WALL[0] - 0.02, HEAD_WALL[1] + 0.02], "v": [-CUT_HALF + 0.001, CUT_HALF - 0.001],
             "z": [ZCH - 0.08, LINTEL - 0.002]}]
    portals = [{"at_m": [x, 0.0, ZCH], "radius_m": 2.6} for x in (-80.0, -77.5, -75.0)]
    info = {"note": "Backstage under the stand behind the stage (venue metres). The artist starts in the dressing room "
                    "and walks path_m to the stage kit's centre mark.",
            "floor_z_m": ZB, "ceiling_m": CORR_H, "rooms": rooms,
            "artist_start": {"at_m": path[0], "yaw_deg": 0.0, "room": "artist"},
            "path_m": path, "stage_entrance_m": [DECK_BACK, gy, STAGE_Z], "stage_mark": {"id": "center", "at_m": centre},
            "walk_m": round(sum(float(np.linalg.norm(np.subtract(a, b))) for a, b in zip(path, path[1:])), 1)}
    return m, info, cuts, portals
