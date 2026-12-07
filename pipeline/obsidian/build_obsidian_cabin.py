"""The Obsidian V8's cabin, modelled by hand (Blender bmesh + numpy): what is seen through the glass.

A two-seat tub that sits inside the generated body (build_obsidian_parts.py): floor, door cards and a bulkhead in jet
black, two saddle-tan bucket seats, a dash with a driver's binnacle, a portrait centre screen, a centre console,
armrests, and a three-spoke wheel on the left. Car frame: metres, nose to +X, Z up, origin on the ground under the
middle of the car; the driver sits at +Y.

    pieces() -> [(vertices (n, 3), triangles (m, 3), finish name)]
"""
import math

import numpy as np

# where the cabin sits in the body (read off the generated car's glass: the screen base, the belt line, the bulkhead)
FLOOR_Z, BELT_Z, DASH_Z = 0.135, 0.70, 0.655
BULKHEAD_X, DASH_X, TOE_X = -0.42, 0.80, 1.15
HALF_W, TOE_HALF_W = 0.64, 0.50
SEAT_Y = 0.33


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


def seat(y):
    """A one-piece bucket seat: cushion, backrest and headrest in leather, with raised side bolsters."""
    out, lean = [], 24.0
    out.append((*block((0.50, 0.40, 0.11), (0.24, y, 0.215), pitch=9, round_=0.04), "Leather"))
    for s in (-1, 1):
        out.append((*block((0.46, 0.075, 0.15), (0.23, y + s * 0.215, 0.245), pitch=9, round_=0.035), "Leather"))
    base = (0.015, y, 0.25)
    out.append((*block((0.10, 0.38, 0.58), along(base, lean, 0.29), pitch=lean, round_=0.04), "Leather"))
    for s in (-1, 1):
        b = (base[0] + 0.03, y + s * 0.20, base[2])
        out.append((*block((0.15, 0.07, 0.46), along(b, lean, 0.25), pitch=lean, round_=0.035), "Leather"))
    out.append((*block((0.10, 0.25, 0.20), along(base, lean, 0.66), pitch=lean, round_=0.045), "Leather"))
    shell = (base[0] - 0.055, y, base[2])                               # the carbon shell behind the leather
    out.append((*block((0.03, 0.44, 0.74), along(shell, lean, 0.37), pitch=lean, round_=0.012), "Interior"))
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


def pieces():
    out = []
    # the tub: floor, door cards, bulkhead and toe board, as thin boxes so both of their sides are solid
    span = DASH_X + 0.10 - BULKHEAD_X
    mid_x = (DASH_X + 0.10 + BULKHEAD_X) / 2
    wall_h = BELT_Z - FLOOR_Z
    out.append((*block((span, 2 * HALF_W, 0.02), (mid_x, 0, FLOOR_Z), round_=0.004), "Interior"))
    for s in (-1, 1):
        out.append((*block((span, 0.025, wall_h), (mid_x, s * HALF_W, FLOOR_Z + wall_h / 2), round_=0.008), "Interior"))
        out.append((*block((0.62, 0.07, 0.07), (0.25, s * (HALF_W - 0.04), 0.50), round_=0.025), "Leather"))       # armrest
        out.append((*block((0.50, 0.012, 0.16), (0.30, s * (HALF_W - 0.016), 0.34), round_=0.004), "Leather"))     # door insert
    out.append((*block((0.025, 2 * HALF_W, wall_h), (BULKHEAD_X, 0, FLOOR_Z + wall_h / 2), round_=0.008), "Interior"))
    out.append((*block((0.025, 1.0, 0.30), (BULKHEAD_X, 0, BELT_Z + 0.14), round_=0.008), "Interior"))    # narrower above the belt
    out.append((*block((TOE_X - DASH_X, 2 * TOE_HALF_W, 0.02), ((TOE_X + DASH_X) / 2, 0, FLOOR_Z), round_=0.004), "Interior"))
    out.append((*block((0.025, 2 * TOE_HALF_W, DASH_Z - FLOOR_Z), (TOE_X, 0, (DASH_Z + FLOOR_Z) / 2), round_=0.008), "Interior"))
    # dash: a deep shelf under the screen, a leather pad along its edge, the driver's binnacle, and the portrait screen
    out.append((*block((TOE_X - DASH_X + 0.08, 2 * HALF_W, 0.20), ((TOE_X + DASH_X) / 2, 0, DASH_Z - 0.10), round_=0.05), "Interior"))
    out.append((*block((0.09, 2 * HALF_W - 0.04, 0.09), (DASH_X - 0.02, 0, DASH_Z - 0.05), round_=0.04), "Leather"))
    out.append((*block((0.20, 0.34, 0.09), (DASH_X + 0.06, SEAT_Y, DASH_Z + 0.03), round_=0.04), "Interior"))
    out.append((*block((0.012, 0.27, 0.085), (DASH_X - 0.035, SEAT_Y, DASH_Z + 0.022), pitch=-12, round_=0.004), "Screen"))
    out.append((*block((0.03, 0.215, 0.33), (DASH_X - 0.075, 0, 0.535), pitch=-24, round_=0.012), "Interior"))
    out.append((*block((0.012, 0.19, 0.30), (DASH_X - 0.092, 0, 0.537), pitch=-24, round_=0.004), "Screen"))
    # console between the seats, rising to the dash, with a bronze trim line and a drive selector
    out.append((*block((1.02, 0.20, 0.17), (0.20, 0, FLOOR_Z + 0.095), round_=0.04), "Interior"))
    out.append((*block((0.36, 0.20, 0.26), (0.62, 0, FLOOR_Z + 0.17), pitch=22, round_=0.05), "Interior"))
    out.append((*block((0.80, 0.012, 0.012), (0.18, 0.098, FLOOR_Z + 0.172), round_=0.004), "Bronze"))
    out.append((*block((0.80, 0.012, 0.012), (0.18, -0.098, FLOOR_Z + 0.172), round_=0.004), "Bronze"))
    out.append((*block((0.11, 0.06, 0.035), (0.34, 0, FLOOR_Z + 0.195), round_=0.014), "Bronze"))
    out.append((*block((0.34, 0.15, 0.05), (0.02, 0, FLOOR_Z + 0.20), round_=0.022), "Leather"))                    # elbow pad
    for y in (SEAT_Y, -SEAT_Y):
        out += seat(y)
    out += wheel(SEAT_Y)
    return out


def liner(v, t, body, inset=0.006):
    """The inside of the roof and pillars: the body's own triangles around the cabin, turned to face inwards and set
    in a few millimetres, so nothing is see-through from inside. body: mask of the body's opaque triangles."""
    c = v[t].mean(1)
    m = body & (c[:, 0] > BULKHEAD_X - 0.02) & (c[:, 0] < TOE_X + 0.07) & (c[:, 2] > BELT_Z - 0.08) & (np.abs(c[:, 1]) < 0.86)
    tri = t[m]
    used, inv = np.unique(tri, return_inverse=True)
    p = v[used].copy()
    fn = np.cross(v[tri[:, 1]] - v[tri[:, 0]], v[tri[:, 2]] - v[tri[:, 0]])
    n = np.zeros_like(p)
    for k in range(3):
        np.add.at(n, inv.reshape(-1, 3)[:, k], fn)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    return p - n * inset, inv.reshape(-1, 3)[:, ::-1].astype(np.int32)
