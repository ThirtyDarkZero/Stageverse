"""The Obsidian V8's cabin, modelled by hand (Blender bmesh + numpy): what is seen through the glass.

A two-seat tub that sits inside a generated body: floor, door cards and a bulkhead in jet black, two saddle-tan
bucket seats, a dash with a driver's binnacle, a portrait centre screen, a centre console, armrests, and a
three-spoke wheel on the left. Car frame: metres, nose to +X, Z up, origin on the ground under the middle of the
car; the driver sits at +Y.

It goes into two cars, each with its own fit (where the cabin sits, read off that body's glass):
  PARTS_BODY   the car in parts (build_obsidian_parts.py)
  REVEAL_BODY  the showroom car (build_obsidian_reveal.py --cabin): a lower, narrower glasshouse

    pieces(fit) -> [(vertices (n, 3), triangles (m, 3), finish name)]
    liner(v, t, body, fit) -> the inside of the roof and pillars
    pokes(pieces, v, t) -> how far each piece comes through a body (a check on a fit)
"""
import math
from types import SimpleNamespace

import numpy as np

# where the cabin sits in a body: floor, belt line and dash top (z); bulkhead, dash edge and toe board (x); half
# widths of the tub and of the foot well; the seats' centre line, their width and backrest height against the
# full-size seat; upper: the bulkhead above the belt as (width, height), or None for one cut to the body's own
# section there (needs the body: pieces(fit, body=(v, t)))
PARTS_BODY = dict(floor_z=0.135, belt_z=0.70, dash_z=0.655, bulkhead_x=-0.42, dash_x=0.80, toe_x=1.15,
                  half_w=0.64, toe_half_w=0.50, seat_y=0.33, seat_w=1.0, seat_h=1.0, upper=(1.0, 0.30))
REVEAL_BODY = dict(PARTS_BODY, belt_z=0.67, half_w=0.60, seat_y=0.31, seat_w=0.90, seat_h=0.90, upper=None)


def block(size, at, pitch=0.0, yaw=0.0, round_=0.02, segments=3):
    """A rounded box. pitch: degrees about Y, turning about its own centre: positive lifts its +X end and leans its
    top back. -> vertices, triangles."""
    import bmesh  # type: ignore
    from mathutils import Matrix  # type: ignore
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    r = min(round_, min(size) * 0.45)
    if r > 0:
        bmesh.ops.bevel(bm, geom=bm.edges[:], offset=r, segments=segments, profile=0.5, affect="EDGES")
    rot = Matrix.Rotation(math.radians(yaw), 4, "Z") @ Matrix.Rotation(math.radians(-pitch), 4, "Y")
    bmesh.ops.transform(bm, matrix=Matrix.Translation(at) @ rot, verts=bm.verts)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.index_update()
    v = np.array([p.co[:] for p in bm.verts], np.float64)
    t = np.array([[p.index for p in f.verts] for f in bm.faces], np.int32)
    bm.free()
    return v, t


def torus(centre, axis, major, minor, n=56, m=12):
    """A ring around `axis` (the steering wheel's rim)."""
    a = np.asarray(axis, np.float64)
    a /= np.linalg.norm(a)
    u = np.cross(a, [0.0, 1.0, 0.0])
    u /= np.linalg.norm(u)
    w = np.cross(a, u)
    th = np.linspace(0, 2 * np.pi, n, endpoint=False)[:, None]
    ph = np.linspace(0, 2 * np.pi, m, endpoint=False)[None, :]
    ring = np.cos(th)[..., None] * u + np.sin(th)[..., None] * w                    # (n, 1, 3)
    p = np.asarray(centre) + (major + minor * np.cos(ph))[..., None] * ring + (minor * np.sin(ph))[..., None] * a
    i, j = np.meshgrid(np.arange(n), np.arange(m), indexing="ij")
    a0, a1, a2, a3 = i * m + j, ((i + 1) % n) * m + j, ((i + 1) % n) * m + (j + 1) % m, i * m + (j + 1) % m
    t = np.concatenate([np.stack([a0, a1, a2], -1).reshape(-1, 3), np.stack([a0, a2, a3], -1).reshape(-1, 3)])
    return p.reshape(-1, 3), t.astype(np.int32)


def along(base, pitch, d):
    """The point d metres up a part that leans back by `pitch` degrees from upright, from its base (x, y, z)."""
    s, c = math.sin(math.radians(pitch)), math.cos(math.radians(pitch))
    return (base[0] - s * d, base[1], base[2] + c * d)


def seat(y, w=1.0, h=1.0):
    """A one-piece bucket seat: cushion, backrest and headrest in leather, with raised side bolsters. w, h: its
    width and its backrest's height against the full-size seat (a low, narrow glasshouse takes a smaller one)."""
    out, lean = [], 24.0
    out.append((*block((0.50, 0.40 * w, 0.11), (0.24, y, 0.215), pitch=9, round_=0.04), "Leather"))
    for s in (-1, 1):
        out.append((*block((0.46, 0.075 * w, 0.15), (0.23, y + s * 0.215 * w, 0.245), pitch=9, round_=0.035), "Leather"))
    base = (0.015, y, 0.25)
    out.append((*block((0.10, 0.38 * w, 0.58 * h), along(base, lean, 0.29 * h), pitch=lean, round_=0.04), "Leather"))
    for s in (-1, 1):
        b = (base[0] + 0.03, y + s * 0.20 * w, base[2])
        out.append((*block((0.15, 0.07 * w, 0.46 * h), along(b, lean, 0.25 * h), pitch=lean, round_=0.035), "Leather"))
    out.append((*block((0.10, 0.25 * w, 0.20 * h), along(base, lean, 0.66 * h), pitch=lean, round_=0.045), "Leather"))
    shell = (base[0] - 0.055, y, base[2])                               # the carbon shell behind the leather
    out.append((*block((0.03, 0.44 * w, 0.74 * h), along(shell, lean, 0.37 * h), pitch=lean, round_=0.012), "Interior"))
    return out


def wheel(y):
    """Three-spoke steering wheel on its column, tilted towards the driver."""
    tilt = math.radians(22)
    axis = np.array([-math.cos(tilt), 0.0, math.sin(tilt)])            # from the hub towards the driver
    centre = np.array([0.60, y, 0.615])
    out = [(*torus(centre, axis, 0.168, 0.017), "Leather")]
    up = np.array([math.sin(tilt), 0.0, math.cos(tilt)])                # "12 o'clock" in the wheel's plane
    side = np.array([0.0, 1.0, 0.0])
    hub = centre + axis * -0.02
    out.append((*block((0.05, 0.11, 0.09), tuple(hub), pitch=-22, round_=0.02), "Interior"))
    for ang in (90.0, 270.0, 180.0):                                    # spokes to 3, 9 and 6 o'clock
        d = math.cos(math.radians(ang)) * up + math.sin(math.radians(ang)) * side
        mid = hub + d * 0.095
        v, t = block((0.018, 0.035, 0.15), (0, 0, 0), round_=0.007)
        # the spoke's long axis (local z) along d, its thin axis along the wheel's axis
        m = np.stack([axis, np.cross(d, axis), d], 1)
        out.append((v @ m.T + mid, t, "Bronze" if ang == 180.0 else "Interior"))
    col = centre + axis * -0.14
    v, t = block((0.26, 0.07, 0.07), (0, 0, 0), round_=0.02)
    m = np.stack([-axis, side, np.cross(-axis, side)], 1)
    out.append((v @ m.T + col, t, "Interior"))
    return out


def rays(v, t):
    """A body to measure against. -> cast(origin, direction) -> distance to its surface or None; hits(origin,
    direction) -> how many times a line from there crosses it"""
    from mathutils import Vector  # type: ignore
    from mathutils.bvhtree import BVHTree  # type: ignore
    bvh = BVHTree.FromPolygons(np.asarray(v).tolist(), np.asarray(t).tolist(), all_triangles=True)

    def cast(o, d):
        return bvh.ray_cast(Vector(o), Vector(d).normalized(), 6.0)[3]

    def hits(o, d):
        o, d, n = Vector(o), Vector(d).normalized(), 0
        while n < 64:
            p = bvh.ray_cast(o, d, 6.0)[0]
            if p is None:
                break
            n, o = n + 1, p + d * 1e-5
        return n

    return cast, hits, bvh


def section_wall(cast, x, mid_z=0.55, inset=0.008, n=120):
    """A wall across the car at x, cut to the inside of the body there (so it closes the cabin whatever the body's
    section is): a fan from a point on the centre line out to the body's surface, facing forwards."""
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    rim = []
    for a in ang:
        d = (0.0, math.cos(a), math.sin(a))
        r = cast((x, 0.0, mid_z), d)
        r = 0.02 if r is None else max(r - inset, 0.02)
        rim.append((x, r * d[1], mid_z + r * d[2]))
    v = np.array([(x, 0.0, mid_z)] + rim, np.float64)
    i = np.arange(n)
    return v, np.stack([np.zeros(n, np.int64), 1 + i, 1 + (i + 1) % n], 1).astype(np.int32)


def pieces(fit=None, body=None):
    """fit: PARTS_BODY (the default) or REVEAL_BODY. body: (vertices, triangles) of the car it goes into, needed
    where the fit leaves the bulkhead to be cut to the body."""
    f = SimpleNamespace(**(fit or PARTS_BODY))
    out = []
    # the tub: floor, door cards, bulkhead and toe board, as thin boxes so both of their sides are solid
    span = f.dash_x + 0.10 - f.bulkhead_x
    mid_x = (f.dash_x + 0.10 + f.bulkhead_x) / 2
    wall_h = f.belt_z - f.floor_z
    out.append((*block((span, 2 * f.half_w, 0.02), (mid_x, 0, f.floor_z), round_=0.004), "Interior"))
    for s in (-1, 1):
        out.append((*block((span, 0.025, wall_h), (mid_x, s * f.half_w, f.floor_z + wall_h / 2), round_=0.008), "Interior"))
        out.append((*block((0.62, 0.07, 0.07), (0.25, s * (f.half_w - 0.04), 0.50), round_=0.025), "Leather"))       # armrest
        out.append((*block((0.50, 0.012, 0.16), (0.30, s * (f.half_w - 0.016), 0.34), round_=0.004), "Leather"))     # door insert
    if f.upper is None:
        if body is None:
            raise ValueError("this fit cuts the bulkhead to the body: pass body=(vertices, triangles)")
        out.append((*section_wall(rays(*body)[0], f.bulkhead_x), "Interior"))
    else:
        out.append((*block((0.025, 2 * f.half_w, wall_h), (f.bulkhead_x, 0, f.floor_z + wall_h / 2), round_=0.008), "Interior"))
        out.append((*block((0.025, f.upper[0], f.upper[1]), (f.bulkhead_x, 0, f.belt_z + f.upper[1] / 2 - 0.01),
                           round_=0.008), "Interior"))                                         # narrower above the belt
    out.append((*block((f.toe_x - f.dash_x, 2 * f.toe_half_w, 0.02), ((f.toe_x + f.dash_x) / 2, 0, f.floor_z), round_=0.004), "Interior"))
    out.append((*block((0.025, 2 * f.toe_half_w, f.dash_z - f.floor_z), (f.toe_x, 0, (f.dash_z + f.floor_z) / 2), round_=0.008), "Interior"))
    # dash: a deep shelf under the screen, a leather pad along its edge, the driver's binnacle, and the portrait screen
    out.append((*block((f.toe_x - f.dash_x + 0.08, 2 * f.half_w, 0.20), ((f.toe_x + f.dash_x) / 2, 0, f.dash_z - 0.10), round_=0.05), "Interior"))
    out.append((*block((0.09, 2 * f.half_w - 0.04, 0.09), (f.dash_x - 0.02, 0, f.dash_z - 0.05), round_=0.04), "Leather"))
    out.append((*block((0.20, 0.34, 0.09), (f.dash_x + 0.06, f.seat_y, f.dash_z + 0.03), round_=0.04), "Interior"))
    out.append((*block((0.012, 0.27, 0.085), (f.dash_x - 0.035, f.seat_y, f.dash_z + 0.022), pitch=-12, round_=0.004), "Screen"))
    out.append((*block((0.03, 0.215, 0.33), (f.dash_x - 0.075, 0, 0.535), pitch=-24, round_=0.012), "Interior"))
    out.append((*block((0.012, 0.19, 0.30), (f.dash_x - 0.092, 0, 0.537), pitch=-24, round_=0.004), "Screen"))
    # console between the seats, rising to the dash, with a bronze trim line and a drive selector
    fz = f.floor_z
    out.append((*block((1.02, 0.20, 0.17), (0.20, 0, fz + 0.095), round_=0.04), "Interior"))
    out.append((*block((0.36, 0.20, 0.26), (0.62, 0, fz + 0.17), pitch=22, round_=0.05), "Interior"))
    out.append((*block((0.80, 0.012, 0.012), (0.18, 0.098, fz + 0.172), round_=0.004), "Bronze"))
    out.append((*block((0.80, 0.012, 0.012), (0.18, -0.098, fz + 0.172), round_=0.004), "Bronze"))
    out.append((*block((0.11, 0.06, 0.035), (0.34, 0, fz + 0.195), round_=0.014), "Bronze"))
    out.append((*block((0.34, 0.15, 0.05), (0.02, 0, fz + 0.20), round_=0.022), "Leather"))                    # elbow pad
    for y in (f.seat_y, -f.seat_y):
        out += seat(y, f.seat_w, f.seat_h)
    out += wheel(f.seat_y)
    return out


def pokes(parts, v, t, step=4):
    """How far each piece comes through a body (0 where it is wholly inside): a check on a fit. A point is inside
    when a line straight up from it crosses the body an odd number of times. -> [(piece number, finish, share of its
    points outside, how far the worst one is from the surface in metres, that point)]"""
    from mathutils import Vector  # type: ignore
    _, hits, bvh = rays(v, t)
    out = []
    for i, (pv, _, finish) in enumerate(parts):
        pts = pv[::step]
        outside = np.array([hits(p, (0.0, 0.0, 1.0)) % 2 == 0 for p in pts])
        if outside.any():
            far = [(bvh.find_nearest(Vector(p))[3], tuple(np.round(p, 3))) for p in pts[outside]]
            out.append((i, finish, float(outside.mean()), *max(far)))
    return out


def liner(v, t, body, fit=None, inset=0.006):
    """The inside of the roof and pillars: the body's own triangles around the cabin, turned to face inwards and set
    in a few millimetres, so nothing is see-through from inside. body: mask of the body's opaque triangles."""
    f = SimpleNamespace(**(fit or PARTS_BODY))
    c = v[t].mean(1)
    m = body & (c[:, 0] > f.bulkhead_x - 0.02) & (c[:, 0] < f.toe_x + 0.07) & (c[:, 2] > f.belt_z - 0.08) & (np.abs(c[:, 1]) < 0.86)
    tri = t[m]
    used, inv = np.unique(tri, return_inverse=True)
    p = v[used].copy()
    fn = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
    n = np.zeros_like(p)
    for k in range(3):
        np.add.at(n, inv.reshape(-1, 3)[:, k], fn)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return p - n * inset, inv.reshape(-1, 3)[:, ::-1].astype(np.int32)
