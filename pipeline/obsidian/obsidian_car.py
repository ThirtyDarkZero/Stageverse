"""The Obsidian V8 Founder Edition, modelled to scale from Rob's blueprint (Blender, bpy).

Blueprint numbers (mm): length 4166, width 1880, height 1092, wheelbase 2667, front overhang 686, rear overhang 813,
ground clearance 114; wheels front 20 in 275/35ZR20, rear 21 in 345/30ZR21; carbon black body, Obsidian gold and
satin bronze accents, jet black and saddle tan interior; mid-engine, rear full-width light bar, single centre exhaust.
(The blueprint's track widths plus tyre widths come out wider than its 1880 mm overall width, so the wheels are set
in to sit flush with the body at the stated width.)

The body is lofted: a section of nine control points (rocker, side, shoulder, fender crest, greenhouse, roof) at
key stations along the car, splined along the length and around the section, closed at both ends; the wheel arches
are cut with booleans; lights, splitter, diffuser, mirrors, accents, wheels, brakes and the cabin are added on top.
Car frame: metres, X forward (nose +X), Y left, Z up, origin on the ground at the middle of the wheelbase.
"""
import math

import numpy as np

L, WIDTH, HEIGHT = 4.166, 1.880, 1.092
WB, OH_F, OH_R = 2.667, 0.686, 0.813
XC = OH_F + WB / 2                       # s (distance from the nose) of the car's origin
TYRE_F = dict(rim=20 * 0.0254 / 2, w=0.275, R=(20 * 25.4 + 2 * 275 * 0.35) / 2000)
TYRE_R = dict(rim=21 * 0.0254 / 2, w=0.345, R=(21 * 25.4 + 2 * 345 * 0.30) / 2000)

SLOTS = ["CarPaint", "CarCarbon", "CarGlass", "CarGold", "CarBronze", "CarIntake", "CarHeadLED", "CarTailLED",
         "CarTyre", "CarRim", "CarBrakeDisc", "CarCaliper", "CarWell", "CarLeather", "CarInterior", "CarBadge"]

# key stations: s, bottom z, half width, shoulder z, top-centre z
STATIONS = np.array([
    [0.000, 0.150, 0.50, 0.30, 0.34],
    [0.050, 0.130, 0.70, 0.36, 0.38],
    [0.150, 0.120, 0.82, 0.46, 0.44],
    [0.350, 0.118, 0.895, 0.58, 0.52],
    [0.686, 0.116, 0.930, 0.715, 0.600],
    [1.000, 0.115, 0.915, 0.690, 0.660],
    [1.350, 0.115, 0.880, 0.660, 0.770],
    [1.600, 0.115, 0.880, 0.660, 0.930],
    [2.000, 0.115, 0.895, 0.690, 1.088],
    [2.400, 0.115, 0.915, 0.735, 1.075],
    [2.750, 0.115, 0.935, 0.800, 1.000],
    [3.050, 0.116, 0.940, 0.845, 0.930],
    [3.353, 0.118, 0.940, 0.865, 0.885],
    [3.700, 0.135, 0.930, 0.850, 0.870],
    [4.000, 0.210, 0.900, 0.840, 0.885],
    [4.100, 0.260, 0.870, 0.830, 0.880],
    [4.166, 0.300, 0.820, 0.790, 0.840],
])
N_SEG = 6          # samples per section segment (8 segments per half)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def controls(s, zb, W, zsh, zt):
    """The nine half-section control points (y, z), bottom centre to top centre."""
    c = smoothstep(1.28, 1.58, s) * (1 - smoothstep(2.68, 3.12, s))     # 0 = hood/deck, 1 = cabin
    h = zsh - zb
    scoop = 0.085 * smoothstep(2.42, 2.62, s) * (1 - smoothstep(2.98, 3.20, s))   # the side intake behind the door
    crease = 0.025 * smoothstep(0.9, 1.3, s) * (1 - smoothstep(2.3, 2.6, s))        # sculpted door
    P = [(0.0, zb), (W - 0.10, zb), (W - 0.012, zb + min(0.10, 0.3 * h)), (W - scoop - crease, zb + 0.55 * h),
         (W - 0.035 - 0.25 * scoop, zsh - 0.02),
         (W - 0.15, zsh + 0.012)]
    hood = [(W - 0.36, zsh - 0.03), (0.30, zt + 0.008)]
    cab = [(0.70, zsh + 0.07), (0.56, zt - 0.045)]
    P += [((1 - c) * a[0] + c * b[0], (1 - c) * a[1] + c * b[1]) for a, b in zip(hood, cab)]
    P.append((0.0, zt))
    return np.array(P)


def catmull(P, n):
    """Centripetal-ish Catmull-Rom through P (open), n samples per segment, ends included."""
    Q = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    for k in range(len(P) - 1):
        p0, p1, p2, p3 = Q[k], Q[k + 1], Q[k + 2], Q[k + 3]
        for t in np.linspace(0, 1, n, endpoint=False):
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-1])
    return np.array(out)


def s_grid():
    return np.unique(np.concatenate([np.linspace(0, 0.40, 24), np.linspace(0.40, 3.75, 120), np.linspace(3.75, L, 18)]))


def body_grid():
    """Right-half section points for every station: G[i, h] = (x, y, z) in the car frame (y >= 0)."""
    from scipy.interpolate import PchipInterpolator
    S = s_grid()
    cols = [PchipInterpolator(STATIONS[:, 0], STATIONS[:, k]) for k in range(1, 5)]
    G = []
    for s in S:
        zb, W, zsh, zt = (float(f(s)) for f in cols)
        sec = catmull(controls(s, zb, W, zsh, zt), N_SEG)
        G.append(np.c_[np.full(len(sec), XC - s), sec[:, 0], sec[:, 1]])
    return S, np.array(G)


def body_material(s, k):
    """Material of the face at station s on section segment k (0 = bottom ... 7 = top)."""
    if k == 0:
        return "CarCarbon"
    if k == 1:
        return "CarCarbon" if 0.30 < s < 3.95 else "CarPaint"
    if 1.40 < s < 1.93 and k >= 6:
        return "CarGlass"                                       # windscreen
    if 1.60 < s < 2.64 and k == 6:
        return "CarGlass"                                       # side windows
    if 2.80 < s < 3.50 and k == 7:
        return "CarCarbon"                                      # engine cover louvres
    if 2.52 < s < 3.12 and k == 3:
        return "CarIntake"                                      # side intake behind the door
    if s < 0.33 and k in (2, 3):
        return "CarIntake"                                      # front corner intakes
    return "CarPaint"


class Soup:
    def __init__(self):
        self.v, self.f, self.m = [], [], []

    def tri(self, a, b, c, mat):
        n = len(self.v)
        self.v += [tuple(a), tuple(b), tuple(c)]
        self.f.append((n, n + 1, n + 2))
        self.m.append(mat)

    def quad(self, a, b, c, d, mat):
        self.tri(a, b, c, mat)
        self.tri(a, c, d, mat)

    def box(self, c, s, mat, R=None):
        h = np.array(s) / 2
        p = np.array([[-1, -1, -1], [1, -1, -1], [1, 1, -1], [-1, 1, -1], [-1, -1, 1], [1, -1, 1], [1, 1, 1], [-1, 1, 1]]) * h
        if R is not None:
            p = p @ np.asarray(R).T
        p = p + c
        for q in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.quad(*(p[i] for i in q), mat)

    def revolve(self, prof, centre, axis_sign, mat, seg=48):
        """Surface of revolution about the Y axis through centre: prof = [(radius, y offset)], y scaled by axis_sign."""
        ang = np.linspace(0, 2 * math.pi, seg + 1)
        for k in range(len(prof) - 1):
            (r0, y0), (r1, y1) = prof[k], prof[k + 1]
            for a0, a1 in zip(ang[:-1], ang[1:]):
                P = lambda r, y, a: (centre[0] + r * math.cos(a), centre[1] + axis_sign * y, centre[2] + r * math.sin(a))  # noqa
                q = [P(r0, y0, a0), P(r0, y0, a1), P(r1, y1, a1), P(r1, y1, a0)]
                self.quad(*(q if axis_sign > 0 else q[::-1]), mat)


def body_soup(S, G):
    so = Soup()
    nh = G.shape[1]
    full = lambda i: np.vstack([G[i], (G[i][::-1] * [1, -1, 1])[1:-1]])  # noqa: E731  ring, right half then left
    M = 2 * (nh - 1)
    for i in range(len(S) - 1):
        A, B = full(i), full(i + 1)
        sm = (S[i] + S[i + 1]) / 2
        for j in range(M):
            j1 = (j + 1) % M
            h = j if j < nh - 1 else M - j - 1            # mirrored half index of the face
            k = min(h // N_SEG, 7)
            so.quad(A[j], A[j1], B[j1], B[j], body_material(sm, k))
    for i, mat in ((0, "CarIntake"), (len(S) - 1, "CarIntake")):
        R = full(i)
        c = R.mean(0)
        for j in range(M):
            a, b = R[j], R[(j + 1) % M]
            so.tri(c, b, a, mat) if i == 0 else so.tri(c, a, b, mat)
    return so


def surface(S, G, s, h):
    """Point and outward normal on the right side at station s and half-section index h (fractional)."""
    i = int(np.clip(np.searchsorted(S, s) - 1, 0, len(S) - 2))
    f = (s - S[i]) / (S[i + 1] - S[i])
    j = int(np.clip(math.floor(h), 0, G.shape[1] - 2))
    g = h - j
    P = lambda ii, jj: G[ii, jj]  # noqa: E731
    p = ((1 - f) * ((1 - g) * P(i, j) + g * P(i, j + 1)) + f * ((1 - g) * P(i + 1, j) + g * P(i + 1, j + 1)))
    du = (1 - f) * (P(i, j + 1) - P(i, j)) + f * (P(i + 1, j + 1) - P(i + 1, j))
    ds = (1 - g) * (P(i + 1, j) - P(i, j)) + g * (P(i + 1, j + 1) - P(i, j + 1))
    n = np.cross(du, ds)
    n /= np.linalg.norm(n) + 1e-12
    if n[1] < -0.2 or (abs(n[1]) <= 0.2 and n[2] < 0 and p[2] > 0.5):
        n = -n
    return p, n


def strip(so, S, G, path, width, mat, lift=0.004, both=True):
    """A thin band on the body along a path of (s, h) points (right side, mirrored left)."""
    pts = [surface(S, G, s, h) for s, h in path]
    for side in ((1, -1) if both else (1,)):
        for (p0, n0), (p1, n1) in zip(pts[:-1], pts[1:]):
            d = p1 - p0
            w0 = np.cross(n0, d)
            w0 = w0 / (np.linalg.norm(w0) + 1e-12) * width / 2
            q = [p0 + n0 * lift - w0, p1 + n1 * lift - w0, p1 + n1 * lift + w0, p0 + n0 * lift + w0]
            if side < 0:
                q = [x * [1, -1, 1] for x in q][::-1]
            so.quad(*q, mat)
            # a back face so it reads from any side
            so.quad(*q[::-1], mat)


def wheel(so, x, y, t, front):
    """Tyre, ten-spoke rim, brake disc and caliper; y > 0 = left side; outer face at y + w/2 * sign."""
    sg = 1 if y > 0 else -1
    R, rim, w = t["R"], t["rim"], t["w"]
    c = (x, y, R)
    # tyre: tread, rounded shoulders, sidewalls (y offsets measured outward)
    sh = 0.035
    prof = [(rim + 0.01, w / 2), (R - sh, w / 2), (R - 0.008, w / 2 - 0.012), (R, w / 2 - sh), (R, -w / 2 + sh),
            (R - 0.008, -w / 2 + 0.012), (R - sh, -w / 2), (rim + 0.01, -w / 2)]
    so.revolve(prof[::-1], c, sg, "CarTyre", seg=56)
    # rim barrel and lip
    so.revolve([(rim, -w / 2 + 0.02), (rim, w / 2 - 0.03), (rim + 0.012, w / 2 - 0.02), (rim + 0.012, w / 2 - 0.005)],
               c, sg, "CarRim", seg=56)
    face = w / 2 - 0.045                              # spoke face plane, set in from the tyre face
    # brake disc and caliper (behind the spokes)
    so.revolve([(0.08, face - 0.10), (rim - 0.05, face - 0.10), (rim - 0.05, face - 0.13), (0.08, face - 0.13)], c, sg,
               "CarBrakeDisc", seg=40)
    ca = math.radians(20 if front else 160)
    cx, cz = x + (rim - 0.075) * math.cos(ca), R + (rim - 0.075) * math.sin(ca)
    Rz = np.array([[math.cos(ca + math.pi / 2), 0, -math.sin(ca + math.pi / 2)], [0, 1, 0],
                   [math.sin(ca + math.pi / 2), 0, math.cos(ca + math.pi / 2)]])
    so.box((cx, y + sg * (face - 0.09), cz), (0.20, 0.07, 0.07), "CarCaliper", Rz)
    # hub and ten spokes in five pairs, dished out to the lip
    so.revolve([(0.0, face + 0.012), (0.055, face + 0.012), (0.075, face)], c, sg, "CarRim", seg=24)
    for k in range(10):
        a = 2 * math.pi * (k // 2) / 5 + (0.12 if k % 2 else -0.12)
        r0, r1 = 0.06, rim - 0.004
        p0 = np.array([x + r0 * math.cos(a), y + sg * (face + 0.01), R + r0 * math.sin(a)])
        p1 = np.array([x + r1 * math.cos(a + (0.05 if k % 2 else -0.05)), y + sg * (face - 0.015),
                       R + r1 * math.sin(a + (0.05 if k % 2 else -0.05))])
        d = p1 - p0
        Lg = np.linalg.norm(d)
        ex = d / Lg
        ey = np.array([0, 1.0, 0])
        ez = np.cross(ex, ey)
        so.box((p0 + p1) / 2, (Lg, 0.035, 0.022 if k % 2 else 0.026), "CarRim", np.stack([ex, ey, ez], 1))
    # centre badge
    so.revolve([(0.0, face + 0.016), (0.03, face + 0.016)], c, sg, "CarGold", seg=16)


def cabin(so):
    """Seats, dash and console seen through the glass (saddle tan and jet black)."""
    for y in (0.30, -0.30):
        so.box((XC - 2.05, y, 0.30), (0.55, 0.50, 0.12), "CarLeather")           # cushion
        a = -0.38
        R = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
        so.box((XC - 2.40, y, 0.56), (0.12, 0.48, 0.55), "CarLeather", R)       # back, reclined
    so.box((XC - 1.55, 0, 0.62), (0.40, 1.40, 0.18), "CarInterior")              # dash
    so.box((XC - 1.85, 0, 0.35), (0.80, 0.20, 0.22), "CarInterior")              # console
    so.box((XC - 2.05, 0, 0.13), (1.60, 1.55, 0.03), "CarInterior")              # tub floor
    so.box((XC - 2.70, 0, 0.50), (0.05, 1.40, 0.72), "CarInterior")              # bulkhead behind the seats


def details(so, S, G):
    nh = G.shape[1] - 1
    H = lambda k, f=0.0: k * N_SEG + f * N_SEG  # noqa: E731  half index of control point k (+ a fraction)
    # LED headlight blades: a thin L along the front corner, and a light strip on the nose lip
    strip(so, S, G, [(0.10, H(4, 0.70)), (0.20, H(4, 0.75)), (0.32, H(4, 0.55)), (0.46, H(4, 0.25))], 0.028, "CarHeadLED")
    strip(so, S, G, [(0.10, H(4, 0.70)), (0.07, H(3, 0.55)), (0.05, H(3, 0.05)), (0.06, H(2, 0.4))], 0.024, "CarHeadLED")
    # second blade lower in the bumper, and gold trim on the front intakes
    strip(so, S, G, [(0.04, H(2, 0.9)), (0.12, H(2, 0.6)), (0.22, H(2, 0.5))], 0.012, "CarHeadLED")
    # gold accent: rocker line from the front wheel to the rear, and round the side intake
    strip(so, S, G, [(s, H(2, 0.15)) for s in np.linspace(1.08, 2.95, 24)], 0.010, "CarGold")
    strip(so, S, G, [(2.52, H(3, 0.05)), (2.52, H(3, 0.95)), (3.12, H(4, 0.1))], 0.008, "CarGold")
    # shut lines (door, front lid) in carbon
    strip(so, S, G, [(1.30, H(2, 0.3)), (1.33, H(4, 0.9)), (1.50, H(5, 0.9))], 0.006, "CarCarbon")
    strip(so, S, G, [(2.48, H(2, 0.3)), (2.50, H(4, 0.9)), (2.62, H(6, 0.0))], 0.006, "CarCarbon")
    # tail: full-width light bar on the rear deck edge, single centre exhaust, OBSIDIAN badge, diffuser fins
    xr = XC - L
    so.box((xr - 0.004, 0.0, 0.745), (0.012, 1.50, 0.026), "CarTailLED")
    so.revolve([(0.0, -0.10), (0.055, -0.10), (0.065, -0.08), (0.065, 0.02), (0.050, 0.02), (0.050, -0.08), (0.0, -0.08)],
               (xr, 0.0, 0.40), 1, "CarBronze", seg=28)  # placed on the Y axis; turned below
    so.box((xr - 0.003, 0.0, 0.62), (0.006, 0.42, 0.045), "CarBadge")
    for k in range(-3, 4):
        so.box((xr + 0.34, k * 0.20, 0.24), (0.62, 0.012, 0.12), "CarCarbon")
    # front splitter (gold leading edge) and side skirts' blades
    so.box((XC - 0.23, 0, 0.085), (0.36, 1.60, 0.018), "CarCarbon")
    so.box((XC - 0.052, 0, 0.085), (0.008, 1.56, 0.020), "CarGold")
    for sgn in (1, -1):
        so.box((XC - 2.0, sgn * 0.905, 0.12), (1.5, 0.06, 0.016), "CarCarbon")
        # mirrors: stalk and head
        p, n = surface(S, G, 1.52, H(5, 0.5))
        base = np.array([p[0], sgn * p[1], p[2]])
        so.box(base + [0, sgn * 0.05, 0.03], (0.04, 0.10, 0.015), "CarCarbon")
        so.box(base + [-0.02, sgn * 0.12, 0.06], (0.13, 0.11, 0.065), "CarPaint")
        # bonnet crest badge
    p, n = surface(S, G, 0.42, H(8))
    so.box(p + [0, 0, 0.006], (0.07, 0.055, 0.006), "CarBadge")


def fix_exhaust(so, start, xr):
    """The exhaust was revolved about Y; turn its vertices 90 degrees about Z so it points out of the tail."""
    V = np.array(so.v[start:])
    c = np.array([xr, 0.0, 0.40])
    d = V - c
    so.v[start:] = [tuple(c + [-dy, dx, dz]) for dx, dy, dz in d]


def build():
    """Returns {'body': Soup (to be cut by the arches), 'parts': Soup, 'arches': [(x, y, z, r, y_inner)]}."""
    S, G = body_grid()
    body = body_soup(S, G)
    parts = Soup()
    details(parts, S, G)
    # the exhaust is the revolve added in details(): find it by material and turn it
    xr = XC - L
    idx = [i for i, m in enumerate(parts.m) if m == "CarBronze"]
    if idx:
        start = parts.f[idx[0]][0]
        end = parts.f[idx[-1]][2] + 1
        V = np.array(parts.v[start:end])
        c = np.array([xr, 0.0, 0.40])
        d = V - c
        parts.v[start:end] = [tuple(c + [-dy, dx, dz]) for dx, dy, dz in d]
    cabin(parts)
    arches = []
    for x, t, front in ((XC - OH_F, TYRE_F, True), (XC - OH_F - WB, TYRE_R, False)):
        W = float(np.interp(XC - x, STATIONS[:, 0], STATIONS[:, 2]))
        y = W - t["w"] / 2 - 0.012
        for sgn in (1, -1):
            wheel(parts, x, sgn * y, t, front)
        arches.append((x, y, t["R"] + 0.035, y - t["w"] / 2 - 0.09))
    return {"body": body, "parts": parts, "arches": arches, "grid": (S, G)}
