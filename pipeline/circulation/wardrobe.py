"""What stands backstage: the show's wardrobe, label merch, road cases and show monitors.

The wardrobe is the show's own: Arizona Rae's look (a sheer black floral-lace catsuit with long sleeves over an opaque
black bodysuit, under a cropped off-shoulder faux-fur top; black heels with clear straps) and her four dancers' (a
flocked-velvet jumpsuit with a plunging neckline; a strapless jumpsuit with separate lace sleeves and lace side
panels; a crochet-lace catsuit with flared cuffs; a floral-lace catsuit under a satin wrap skirt), all black. Each is
built as a garment: a flattened tube per body, leg and sleeve, hanging from a hanger on a rail or dressed on a tailor's
form. Sheer cloth is the slot WardrobeLace (a cut-out lace in Unreal), the rest velvet, satin or fur.

The merch is the label's own catalogue: every piece is a card showing its photo from the merch store's garment sheet
(unreal/SourceArt/Merch, slot MerchGarments).

Everything is a Mesh in its own frame, z up from the floor; garments hang from z 0 down. Sizes in metres.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

import build_floor_assets as bfa
from build_floor_assets import Mesh

REPO = Path(__file__).resolve().parents[2]
MERCH = REPO / "unreal/SourceArt/Merch/merch_manifest.json"
NEW_SLOTS = ("WardrobeVelvet", "WardrobeSatin", "WardrobeFur", "WardrobeLace", "MerchGarments", "Carton")
for _s in NEW_SLOTS:
    if _s not in bfa.M:
        bfa.SLOTS.append(_s)
        bfa.M[_s] = len(bfa.SLOTS) - 1

SEG = 10                         # sides of a garment's tube; side 2 is the middle of the front (+y), 7 of the back
LOOKS = ("arizona", "velvet", "sweetheart", "crochet", "wrap")
VEL, SAT, FUR, LACE = "WardrobeVelvet", "WardrobeSatin", "WardrobeFur", "WardrobeLace"


# ---------------- cloth ----------------
def loft(m, rings, mat, seg=SEG, close=True, rough=0.0):
    """A tube through flattened ovals. rings: (x, y, z, half width along x, half depth along y[, tilt]) from one end
    to the other; tilt lets an oval slope across its width (a wrap skirt's hem). mat: a slot, or
    f(ring index, side index) -> slot. close: a lid on both ends (cloth hangs shut). rough: how far the pile
    stands off unevenly (fur), as a share of the oval."""
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    rng = np.random.default_rng(7)
    V = []
    for r in rings:
        x, y, z, hw, hd = r[:5]
        tilt = r[5] if len(r) > 5 else 0.0
        k = 1.0 + rough * rng.uniform(-1.0, 1.0, seg) if rough else 1.0
        V.append(np.c_[x + hw * k * np.cos(a), y + hd * k * np.sin(a), z + tilt * hw * np.cos(a)])
    V = np.concatenate(V)
    faces = {}
    for i in range(len(rings) - 1):
        for j in range(seg):
            k = (j + 1) % seg
            p0, p1, p2, p3 = i * seg + j, i * seg + k, (i + 1) * seg + k, (i + 1) * seg + j
            name = mat(i, j) if callable(mat) else mat
            faces.setdefault(name, []).extend([[p0, p2, p1], [p0, p3, p2]])
    # outward: the first face must look away from its ring's middle
    name0 = mat(0, 0) if callable(mat) else mat
    f = faces[name0][0]
    nrm = np.cross(V[f[1]] - V[f[0]], V[f[2]] - V[f[0]])
    flip = float(nrm @ (V[f[0]] - np.array(rings[0][:3]))) < 0
    lids = []
    if close:
        n = len(V)
        V = np.r_[V, [list(rings[0][:3])], [list(rings[-1][:3])]]
        last = (len(rings) - 1) * seg
        for j in range(seg):
            k = (j + 1) % seg
            lids += [[n, k, j], [n + 1, last + j, last + k]]
    for name, F in faces.items():
        F = np.array(F + (lids if name == name0 else []))
        m.add(V, F[:, ::-1] if flip else F, name)


def hanger(m, w=0.40, mat="BrushedSteel"):
    m.beam((0, 0, 0.0), (0, 0, -0.07), 0.012, mat)
    m.beam((-w / 2, 0, -0.115), (0, 0, -0.07), 0.014, mat)
    m.beam((w / 2, 0, -0.115), (0, 0, -0.07), 0.014, mat)
    m.beam((-w / 2, 0, -0.115), (w / 2, 0, -0.115), 0.012, mat)


def _body(m, mat, top=-0.10, full=1.0, shrink=1.0, y=0.0):
    """Shoulders to crotch. top: where it starts (-0.10 shoulders, -0.24 a strapless neckline)."""
    rows = [(-0.10, 0.190, 0.030), (-0.20, 0.200, 0.050), (-0.34, 0.170, 0.055), (-0.52, 0.125, 0.045),
            (-0.72, 0.180, 0.055), (-0.84, 0.175, 0.050)]
    rows = [r for r in rows if r[0] <= top + 1e-6]
    if top < -0.10:
        rows = [(top, 0.185, 0.052)] + [r for r in rows if r[0] < top - 0.05]
    loft(m, [(0, y, z, hw * shrink, hd * full * shrink) for z, hw, hd in rows], mat)


def _legs(m, mat, flare=False, full=1.0, shrink=1.0, y=0.0):
    f = 1.0 + (full - 1.0) * 0.5
    for s in (-1, 1):
        loft(m, [(s * 0.088 * shrink, y, -0.84, 0.085 * shrink, 0.050 * f), (s * 0.092, y, -1.20, 0.064 * shrink, 0.040 * f),
                 (s * 0.095, y, -1.40, 0.052 * shrink, 0.036 * f),
                 (s * (0.10 if flare else 0.095), y, -1.56, (0.105 if flare else 0.048) * shrink, (0.05 if flare else 0.034) * f)], mat)


def _sleeves(m, mat, flare=False, out=0.0, y=0.0):
    for s in (-1, 1):
        rings = [(s * (0.215 + out), y, -0.12, 0.050, 0.034), (s * (0.240 + out), y, -0.42, 0.042, 0.030),
                 (s * (0.262 + out), y, -0.72, 0.034, 0.027)]
        if flare:
            rings.append((s * (0.270 + out), y, -0.86, 0.085, 0.045))
        loft(m, rings, mat)


def fur_top(m, deep=1.0):
    """The cropped off-shoulder faux-fur top: three shaggy tiers that wrap the bust and the upper arms, the
    neckline dipping at the front."""
    rings = []
    for z0, z1, hw, hd in ((-0.125, -0.215, 0.300, 0.100), (-0.205, -0.305, 0.318, 0.108), (-0.295, -0.400, 0.286, 0.098)):
        for t in (0.0, 0.22, 0.5, 0.78, 1.0):
            b = 0.86 + 0.14 * math.sin(math.pi * (0.15 + 0.7 * t))
            rings.append((0, 0, z0 + (z1 - z0) * t, hw * b, hd * b * deep))
    loft(m, rings, FUR, seg=18, rough=0.045)


def outfit(look, full=1.0):
    """One of the show's looks, hanging from z 0 (its shoulders at -0.10, its hems at -1.56). full: how round it
    hangs (1 flat on a hanger, 2.3 dressed on a form)."""
    m = Mesh()
    if look == "arizona":
        _body(m, LACE, full=full)
        _body(m, VEL, top=-0.30, full=full, shrink=0.93)                      # the bodysuit under the lace
        _legs(m, LACE, full=full)
        _sleeves(m, LACE)
        fur_top(m, 0.6 + 0.4 * full)
    elif look == "velvet":
        _body(m, lambda i, j: LACE if (j == 2 and i < 3) else VEL, full=full)     # the neckline plunges to the waist
        _legs(m, VEL, full=full)
        _sleeves(m, LACE)
    elif look == "sweetheart":
        _body(m, lambda i, j: LACE if j in (9, 0, 4, 5) else SAT, top=-0.24, full=full)   # strapless, lace side panels
        _legs(m, lambda i, j: LACE if j in (9, 0, 4, 5) and i == 0 else SAT, full=full)
        _sleeves(m, LACE, out=0.04 if full == 1.0 else 0.0)                   # the sleeves are separate pieces
    elif look == "crochet":
        _body(m, LACE, full=full)
        _body(m, VEL, top=-0.24, full=full, shrink=0.93)
        _legs(m, LACE, flare=True, full=full)
        _sleeves(m, LACE, flare=True)
    elif look == "wrap":
        _body(m, LACE, full=full)
        _body(m, VEL, top=-0.24, full=full, shrink=0.93)
        _legs(m, LACE, full=full)
        _sleeves(m, LACE)
        k = 0.6 + 0.4 * full
        loft(m, [(0, 0, -0.50, 0.135, 0.055 * k), (0, 0, -0.62, 0.205, 0.075 * k), (0.01, 0, -0.90, 0.26, 0.09 * k, 0.22)], SAT)
    else:
        raise KeyError(look)
    return m


def short(kind):
    """What hangs in a locker stall: 'fur' the fur top, 'robe' a satin robe, 'sleeves' a pair of lace sleeves,
    'skirt' the wrap skirt. Hems above -1.05."""
    m = Mesh()
    hanger(m)
    if kind == "fur":
        fur_top(m, 0.72)
    elif kind == "robe":
        loft(m, [(0, 0, -0.10, 0.20, 0.035), (0, 0, -0.30, 0.21, 0.05), (0, 0, -0.55, 0.17, 0.045), (0, 0, -1.02, 0.24, 0.05)], SAT)
        for s in (-1, 1):
            loft(m, [(s * 0.23, 0, -0.12, 0.06, 0.035), (s * 0.27, 0, -0.62, 0.07, 0.035)], SAT)
        m.box((0, 0.05, -0.55), (0.36, 0.012, 0.035), VEL)
    elif kind == "sleeves":
        _sleeves(m, LACE, out=-0.10)
    elif kind == "skirt":
        loft(m, [(0, 0, -0.14, 0.135, 0.04), (0, 0, -0.26, 0.205, 0.05), (0.01, 0, -0.54, 0.26, 0.06, 0.22)], SAT)
    else:
        raise KeyError(kind)
    return m


def hung(look):
    """A look on its hanger, flat, the way it rides on a rail."""
    m = outfit(look)
    hanger(m)
    return m


def heels(clear=True):
    """A pair of black stiletto heels (toes to -x), with clear straps."""
    m = Mesh()
    for y in (-0.06, 0.06):
        m.box((-0.07, y, 0.012), (0.10, 0.075, 0.02), "LuxGloss")
        t = math.atan2(0.085, 0.12)
        R = np.array([[math.cos(t), 0, -math.sin(t)], [0, 1, 0], [math.sin(t), 0, math.cos(t)]])
        m.box((0.035, y, 0.062), (0.15, 0.065, 0.012), "LuxGloss", R)
        m.box((0.105, y, 0.108), (0.05, 0.06, 0.012), "LuxGloss")
        m.box((0.118, y, 0.052), (0.012, 0.012, 0.104), "LuxGloss")
        if clear:
            m.box((-0.075, y, 0.045), (0.02, 0.078, 0.05), "GlassClear")
            m.box((0.10, y, 0.16), (0.012, 0.07, 0.09), "GlassClear")
    return m


def dress_form(look):
    """A tailor's form on a stand wearing one of the looks, facing -x; the garment's own heels at its foot."""
    m = Mesh()
    m.cyl((0, 0, 0), 0.24, 0.03, "BrushedSteel", 16)
    m.cyl((0, 0, 0.03), 0.02, 0.81, "BrushedSteel", 8)
    k = 0.92
    form = [(0.84, 0.150, 0.095), (0.96, 0.172, 0.115), (1.16, 0.118, 0.090), (1.34, 0.160, 0.118), (1.47, 0.172, 0.122),
            (1.58, 0.185, 0.066), (1.63, 0.060, 0.055), (1.68, 0.050, 0.050)]
    g = Mesh()
    loft(g, [(0, 0, z, hw * k, hd * k) for z, hw, hd in form], "Velvet")
    g.cyl((0, 0, 1.68), 0.03, 0.035, "Gold", 8)
    g.merge(outfit(look, full=2.3), [(0.0, 0.0, 1.68, 0.0)])
    m.merge(g, [(0, 0, 0, 90.0)])                  # the garments are built facing +y: turn the front to -x
    m.merge(heels(look == "arizona"), [(-0.34, 0.0, 0.0, 0.0)])
    return m


def rail(looks, length=1.9, height=1.98):
    """A rolling wardrobe rail (the rail along y) with the looks on it, front to back."""
    m = Mesh()
    hl = length / 2
    for y in (-hl, hl):
        m.box((0, y, height / 2 + 0.05), (0.03, 0.03, height - 0.1), "BrushedSteel")
        m.box((0, y, 0.11), (0.6, 0.04, 0.04), "BrushedSteel")
        for x in (-0.27, 0.27):
            m.cyl((x, y, 0.0), 0.04, 0.09, "Fixture", 8)
    m.beam((0, -hl, height), (0, hl, height), 0.03, "BrushedSteel")
    m.beam((0, -hl, 0.35), (0, hl, 0.35), 0.025, "BrushedSteel")
    made = {}
    for i, look in enumerate(looks):
        y = -hl + 0.14 + i * (length - 0.28) / max(len(looks) - 1, 1)
        g = made.setdefault(look, hung(look) if look in LOOKS else short(look))
        m.merge(g, [(0.0, float(y), height - 0.015, 0.0)])
    return m


# ---------------- merch ----------------
_merch = None


def merch():
    global _merch
    if _merch is None:
        _merch = json.load(open(MERCH))["garments"] if MERCH.exists() else []
    return _merch


def merch_card(g, both=True):
    """One piece of merch as a card showing its photo, hanging from z 0, its face to -x."""
    m = Mesh()
    w, h = g["size_m"]
    u0, v0, u1, v1 = g["uv"]
    x = 0.0
    m.quad([(x, w / 2, -0.03 - h), (x, -w / 2, -0.03 - h), (x, -w / 2, -0.03), (x, w / 2, -0.03)], "MerchGarments",
           uv=((u0, v0), (u1, v0), (u1, v1), (u0, v1)), both=both)
    m.beam((0, 0, 0), (0, 0, -0.04), 0.012, "BrushedSteel")
    return m


def merch_wall(first, cols, rows=2, pitch=1.0):
    """Label merch on a slat wall, faces out to -x (the wall behind at +x): rows of pieces under a lit shelf."""
    m = Mesh()
    G = merch()
    W = cols * pitch
    m.box((0.02, 0, 1.5), (0.03, W + 0.1, 2.5), "LuxGloss")
    for z in np.arange(0.4, 2.71, 0.2):
        m.box((0.0, 0, float(z)), (0.012, W + 0.1, 0.012), "BrushedSteel")
    m.box((-0.12, 0, 2.78), (0.3, W + 0.1, 0.03), "LuxGloss")
    m.box((-0.12, 0, 2.762), (0.26, W, 0.01), "CoveLight")
    if not G:
        return m
    tops = [g for g in G if g["kind"] == "top"]
    k = first
    for r in range(rows):
        for c in range(cols):
            g = tops[k % len(tops)]
            k += 1
            y = (c + 0.5) * pitch - W / 2
            z = 2.62 - r * 1.12
            m.beam((0.0, y, z), (-0.10, y, z), 0.012, "BrushedSteel")
            m.merge(merch_card(g, both=False), [(-0.09, y, z, 0.0)])
    return m


def merch_rail(first, n=8, length=1.9, height=1.75):
    """A rolling rail of label merch, each piece turned part way out so its print shows."""
    m = Mesh()
    hl = length / 2
    for y in (-hl, hl):
        m.box((0, y, height / 2 + 0.05), (0.03, 0.03, height - 0.1), "BrushedSteel")
        m.box((0, y, 0.11), (0.6, 0.04, 0.04), "BrushedSteel")
        for x in (-0.27, 0.27):
            m.cyl((x, y, 0.0), 0.04, 0.09, "Fixture", 8)
    m.beam((0, -hl, height), (0, hl, height), 0.03, "BrushedSteel")
    G = merch()
    for i in range(n if G else 0):
        g = G[(first + i * 5) % len(G)]
        y = -hl + 0.2 + i * (length - 0.4) / max(n - 1, 1)
        m.merge(merch_card(g), [(0.0, float(y), height - 0.015, 62.0)])
    return m


def folded(n=6, k=0):
    """A stack of folded tees."""
    m = Mesh()
    cloth = ("Fascia", "Velvet", "Upholstery", "Fascia", "WardrobeVelvet", "Velvet")
    for i in range(n):
        m.box((0, 0, 0.0125 + i * 0.026), (0.30, 0.24, 0.024), cloth[(i + k) % len(cloth)])
    return m


def cartons(n=3):
    """Merch cartons stacked on a pallet, taped."""
    m = Mesh()
    for y in (-0.5, 0.0, 0.5):
        m.box((0, y, 0.05), (1.0, 0.1, 0.1), "WoodVeneer")
    m.box((0, 0, 0.11), (1.0, 1.2, 0.02), "WoodVeneer")
    rng = np.random.default_rng(7 + n)
    for layer in range(n):
        for x in (-0.25, 0.25):
            for y in (-0.3, 0.3):
                if layer == n - 1 and rng.random() < 0.3:
                    continue
                c = (x + float(rng.uniform(-0.015, 0.015)), y + float(rng.uniform(-0.015, 0.015)), 0.12 + 0.2 + layer * 0.4)
                m.box(c, (0.46, 0.56, 0.4), "Carton")
                m.box((c[0], c[1], c[2] + 0.2), (0.462, 0.06, 0.004), "Fascia")
                m.box((c[0] - 0.231, c[1], c[2] + 0.05), (0.004, 0.2, 0.12), "Porcelain")     # the shipping label
    return m


# ---------------- road cases ----------------
_STENCILS = [0]


def stencil(m, c, n, face_w, face_h):
    """The tour's white StageVerse stencil on a case face centred at c, facing n (level): one of the eight labels of
    T_Prod_BrandCase (2 columns x 4 rows, the sheet the front-of-house and wing cases use), the next one each time."""
    w = min(0.62, face_w - 0.10)
    h = w / 2
    if h > face_h - 0.08:
        h = face_h - 0.08
        w = h * 2
    if w < 0.24:
        return
    k = _STENCILS[0] % 8
    _STENCILS[0] += 1
    u0, v1 = (k % 2) / 2, 1.0 - (k // 2) / 4
    n = np.asarray(n, float)
    up = np.array((0.0, 0.0, 1.0))
    r = np.cross(-n, up)
    c = np.asarray(c, float)
    p = [c - r * w / 2 - up * h / 2, c + r * w / 2 - up * h / 2, c + r * w / 2 + up * h / 2, c - r * w / 2 + up * h / 2]
    m.quad([tuple(q) for q in p], "BrandCase", ((u0, v1 - 0.25), (u0 + 0.5, v1 - 0.25), (u0 + 0.5, v1), (u0, v1)))


def road_case(w=1.2, d=0.6, h=0.75, lid=0.25, wheels=True):
    """A touring road case: black laminate panels in aluminium edging, ball corners, butterfly latches on the lid
    line, recessed handles on the ends, four casters. w along y, d along x; the floor at z 0."""
    m = Mesh()
    z0 = 0.13 if wheels else 0.0
    m.box((0, 0, z0 + h / 2), (d, w, h), "Fascia")
    e = 0.03
    hx, hy = d / 2, w / 2
    for sx in (-1, 1):                                                      # edging: 12 edges
        for sy in (-1, 1):
            m.box((sx * hx, sy * hy, z0 + h / 2), (e, e, h), "BrushedSteel")
        for z in (z0, z0 + h):
            m.box((sx * hx, 0, z), (e, w, e), "BrushedSteel")
    for sy in (-1, 1):
        for z in (z0, z0 + h):
            m.box((0, sy * hy, z), (d, e, e), "BrushedSteel")
    for sx in (-1, 1):                                                      # ball corners
        for sy in (-1, 1):
            for z in (z0, z0 + h):
                m.box((sx * hx, sy * hy, z), (0.055, 0.055, 0.055), "BrushedSteel")
    zl = z0 + h - lid                                                       # the lid line, all the way round
    for sx in (-1, 1):
        m.box((sx * (hx + 0.002), 0, zl), (0.012, w, 0.022), "BrushedSteel")
        for y in (-w * 0.28, w * 0.28):                                     # butterfly latches
            m.box((sx * (hx + 0.006), y, zl), (0.014, 0.11, 0.13), "BrushedSteel")
            m.box((sx * (hx + 0.012), y, zl), (0.01, 0.05, 0.05), "Fixture")
    for sy in (-1, 1):
        m.box((0, sy * (hy + 0.002), zl), (d, 0.012, 0.022), "BrushedSteel")
        zc = z0 + (h - lid) * 0.55                                          # recessed handles
        m.box((0, sy * (hy + 0.004), zc), (0.22, 0.012, 0.14), "BrushedSteel")
        m.box((0, sy * (hy + 0.008), zc), (0.17, 0.012, 0.09), "Fixture")
        m.box((0, sy * (hy + 0.016), zc - 0.01), (0.12, 0.014, 0.018), "BrushedSteel")
    for sx in (-1, 1):                                                      # StageVerse on both long sides
        stencil(m, (sx * (hx + 0.004), 0, z0 + (h - lid) / 2 - 0.02), (sx, 0, 0), w, h - lid - 0.10)
    if wheels:
        for sx in (-1, 1):
            for sy in (-1, 1):
                x, y = sx * (hx - 0.09), sy * (hy - 0.11)
                m.box((x, y, 0.118), (0.09, 0.11, 0.012), "BrushedSteel")
                for s2 in (-1, 1):
                    m.box((x + s2 * 0.028, y, 0.075), (0.006, 0.05, 0.085), "BrushedSteel")
                m.box((x, y, 0.05), (0.035, 0.10, 0.10), "Fixture")
    return m


def wardrobe_case(looks):
    """A wardrobe trunk stood open: two halves on casters, a rail of costumes in one, drawers in the other. Its open
    face to -x, 1.3 wide."""
    m = Mesh()
    z0, h, d, w = 0.13, 1.85, 0.76, 0.64   # deep enough that the widest costume hangs inside it
    for s in (-1, 1):
        yc = s * (w / 2 + 0.01)
        m.box((d / 2 - 0.01, yc, z0 + h / 2), (0.02, w, h), "Fascia")                  # back
        for y in (yc - w / 2 + 0.01, yc + w / 2 - 0.01):
            m.box((0, y, z0 + h / 2), (d, 0.02, h), "Fascia")
        for z in (z0 + 0.01, z0 + h - 0.01):
            m.box((0, yc, z), (d, w, 0.02), "Fascia")
        for y in (yc - w / 2, yc + w / 2):                                           # edging round the open face
            m.box((-d / 2, y, z0 + h / 2), (0.03, 0.03, h), "BrushedSteel")
            m.box((d / 2, y, z0 + h / 2), (0.03, 0.03, h), "BrushedSteel")
        for z in (z0, z0 + h):
            m.box((-d / 2, yc, z), (0.03, w, 0.03), "BrushedSteel")
            m.box((0, yc - s * w / 2, z), (d, 0.03, 0.03), "BrushedSteel")
            m.box((0, yc + s * w / 2, z), (d, 0.03, 0.03), "BrushedSteel")
        for sx in (-1, 1):
            m.box((sx * (d / 2 - 0.09), yc, 0.118), (0.09, 0.11, 0.012), "BrushedSteel")
            m.box((sx * (d / 2 - 0.09), yc, 0.055), (0.05, 0.04, 0.11), "Fixture")
        stencil(m, (d / 2 + 0.004, yc, z0 + h * 0.62), (1, 0, 0), w, 0.5)             # StageVerse on the back
        stencil(m, (0, yc + s * (w / 2 + 0.004), z0 + h * 0.62), (0, s, 0), d, 0.5)   # and the outer side
    # the hanging half
    yc = -(w / 2 + 0.01)
    m.beam((-0.02, yc - w / 2 + 0.03, z0 + h - 0.12), (-0.02, yc + w / 2 - 0.03, z0 + h - 0.12), 0.025, "BrushedSteel")
    made = {}
    for i, look in enumerate(looks):
        y = yc - w / 2 + 0.12 + i * (w - 0.24) / max(len(looks) - 1, 1)
        g = made.setdefault(look, hung(look) if look in LOOKS else short(look))
        m.merge(g, [(-0.02, float(y), z0 + h - 0.135, 0.0)])
    # the drawer half
    yc = w / 2 + 0.01
    for k in range(5):
        z = z0 + 0.2 + k * 0.33
        m.box((-d / 2 + 0.03, yc, z), (0.04, w - 0.08, 0.29), "LuxGloss")
        m.box((-d / 2 + 0.005, yc, z + 0.05), (0.02, 0.16, 0.02), "BrushedSteel")
    return m


# ---------------- screens ----------------
def monitor(w=1.42, frame=True):
    """A wall screen w wide (16:9), facing -x, its middle at the origin (the wall behind at +x). Its face carries
    its own UVs, 0 to 1: Unreal shows the show's camera feed on it."""
    m = Mesh()
    h = w * 9 / 16
    m.box((0.03, 0, 0), (0.05, w + 0.04, h + 0.04), "Fixture")
    x = -0.002
    m.quad([(x, w / 2, -h / 2), (x, -w / 2, -h / 2), (x, -w / 2, h / 2), (x, w / 2, h / 2)], "Screen")
    if frame:
        m.box((0.062, 0, 0), (0.012, w + 0.24, h + 0.24), "CoveLight")            # a halo of light on the wall behind it
        m.box((0.058, 0, 0), (0.012, w + 0.14, h + 0.14), "LuxGloss")
    return m
