"""The label's merch stores for the Level 6 concourse, stocked with the whole online catalog (Blender, bpy).

Every product of content/merch/catalog.json (pipeline/merch/fetch_catalog.py) hangs in the store from its own product
photo: the flat-lay photo is cut out of its white background and becomes the garment on a hanger (a softly bulged
cloth card the shape of the garment, at real size), hats sit on wall pegs, tees lie folded on the tables.

The store is a bright sneaker-store style shop: white walls lined with dark slatwall bays and face-out arms, a lit
header over every bay naming its collection, chrome racks and display tables down the middle, a cash wrap, fitting
benches, a mirror, light strips in the ceiling, a glass front with a wide open entrance and a back-lit sign. It is our
own brand (Thirty Dark Zero), no other retailer's name, logo or uniform.

Writes unreal/SourceArt/Merch/: SM_Merch_Store (the shop), SM_Merch_Signs (sign faces), SM_Merch_Hanger,
SM_Merch_FoldStack, SM_Merch_G_<nn> (one garment per product), T_Merch_Garments.png (all garments, one atlas),
T_Merch_Signs.png, merch_manifest.json; and content/merch/stores.json: where each store stands on the concourse and
which product every hanger, peg and table spot holds (with its link to buy), for the in-game shop.

    python pipeline/merch/build_merch_assets.py --photos <folder from fetch_catalog.py --images> [--preview out.png]
"""
import argparse
import json
import math
import os
import pathlib
import sys

import numpy as np

REPO = pathlib.Path(__file__).resolve().parents[2]
CATALOG = REPO / "content/merch/catalog.json"
OUT = REPO / "unreal/SourceArt/Merch"
STORES = REPO / "content/merch/stores.json"
FONT = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
ROW_ASPECT = 2048 / 128   # sign texture: width / height of one text row

# ---- the store (local frame: origin at the middle of the back wall on the floor, +X out to the concourse) ----
W, D, H, TOP = 18.0, 10.0, 4.2, 6.0
BAY = 1.25
DOOR = 7.0
RACK = 0.45            # half the gap between the two bars of a double rack
# Level 6 concourse (venue frame, metres): the street-level floor and where each store stands, its back to the glass
FLOOR_Z = 33.08
SITES = [{"id": "MERCH-E", "theta": 90.0, "back_r": 127.6, "name": "East Concourse Store"},
         {"id": "MERCH-W", "theta": 270.0, "back_r": 127.6, "name": "West Concourse Store"}]

SLOTS = ["StoreFloor", "StoreWall", "Slatwall", "Chrome", "Wood", "BlackGloss", "Leather", "LightPanel", "GlassClear",
         "Mirror", "Fabric", "Screen", "SignText", "Garment"]
MI = {n: i for i, n in enumerate(SLOTS)}


class UMesh:
    """Triangles with a material and a UV per corner (box-projected 1 UV = 1 m unless given)."""

    def __init__(self):
        self.v, self.f, self.m, self.uv = [], [], [], []

    def tri(self, a, b, c, mat, uva=None, uvb=None, uvc=None):
        self.f.append(len(self.v))
        self.v += [a, b, c]
        self.m.append(MI[mat])
        if uva is None:
            n = np.cross(np.subtract(b, a), np.subtract(c, a))
            ax = int(np.argmax(np.abs(n)))
            pick = {0: (1, 2), 1: (0, 2), 2: (0, 1)}[ax]
            uva, uvb, uvc = [(p[pick[0]], p[pick[1]]) for p in (a, b, c)]
        self.uv += [uva, uvb, uvc]

    def quad(self, a, b, c, d, mat, uvs=None):
        if uvs:
            self.tri(a, b, c, mat, uvs[0], uvs[1], uvs[2])
            self.tri(a, c, d, mat, uvs[0], uvs[2], uvs[3])
        else:
            self.tri(a, b, c, mat)
            self.tri(a, c, d, mat)

    def box(self, lo, hi, mat, skip=()):
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        P = lambda i, j, k: (x1 if i else x0, y1 if j else y0, z1 if k else z0)  # noqa: E731
        faces = {"-x": (P(0, 0, 0), P(0, 0, 1), P(0, 1, 1), P(0, 1, 0)), "+x": (P(1, 0, 0), P(1, 1, 0), P(1, 1, 1), P(1, 0, 1)),
                 "-y": (P(0, 0, 0), P(1, 0, 0), P(1, 0, 1), P(0, 0, 1)), "+y": (P(0, 1, 0), P(0, 1, 1), P(1, 1, 1), P(1, 1, 0)),
                 "-z": (P(0, 0, 0), P(0, 1, 0), P(1, 1, 0), P(1, 0, 0)), "+z": (P(0, 0, 1), P(1, 0, 1), P(1, 1, 1), P(0, 1, 1))}
        for k, q in faces.items():
            if k not in skip:
                self.quad(*q, mat)

    def cyl(self, a, b, r, mat, seg=10):
        a, b = np.asarray(a, float), np.asarray(b, float)
        z = b - a
        L = np.linalg.norm(z)
        z /= L
        x = np.cross(z, [0, 0, 1]) if abs(z[2]) < 0.99 else np.array([1.0, 0, 0])
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        ring = [(math.cos(2 * math.pi * i / seg), math.sin(2 * math.pi * i / seg)) for i in range(seg)]
        for i in range(seg):
            c0, s0 = ring[i]
            c1, s1 = ring[(i + 1) % seg]
            p0 = a + r * (c0 * x + s0 * y)
            p1 = a + r * (c1 * x + s1 * y)
            self.quad(tuple(p0), tuple(p1), tuple(p1 + z * L), tuple(p0 + z * L), mat)

    def xform(self, R, t):
        V = np.asarray(self.v) @ np.asarray(R).T + t
        self.v = [tuple(p) for p in V]
        return self


def to_blender(name, um):
    import bpy  # type: ignore
    V = np.asarray(um.v, np.float32)
    n = len(um.f)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.ravel())
    me.loops.add(n * 3)
    me.loops.foreach_set("vertex_index", np.arange(n * 3, dtype=np.int32))
    me.polygons.add(n)
    me.polygons.foreach_set("loop_start", (np.arange(n) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(n, 3, np.int32))
    used = sorted(set(um.m))
    remap = {m: i for i, m in enumerate(used)}
    me.polygons.foreach_set("material_index", np.array([remap[m] for m in um.m], np.int32))
    uv = me.uv_layers.new(name="UVMap")
    uv.data.foreach_set("uv", np.asarray(um.uv, np.float32).ravel())
    me.update(calc_edges=True)
    me.validate()
    for m in used:
        me.materials.append(bpy.data.materials.get(SLOTS[m]) or bpy.data.materials.new(SLOTS[m]))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.remove_doubles(threshold=0.0005)
    bpy.ops.object.mode_set(mode="OBJECT")
    return ob, n


def export(ob, path):
    import bpy  # type: ignore
    for o in bpy.data.objects:
        o.select_set(o == ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, axis_forward="-Y",
                             axis_up="Z", mesh_smooth_type="FACE", add_leaf_bones=False, embed_textures=False)


# ---------------- the catalog: kinds, sizes, cut-outs ----------------
def kind(name):
    n = name.lower()
    if any(w in n for w in ("hat", "cap", "beanie")):
        return "hat"
    if any(w in n for w in (" set", "suit", "tee and")):
        return "top"
    if "skirt" in n:
        return "skirt"
    if "short" in n and "sleeve" not in n:
        return "shorts"
    if any(w in n for w in ("pant", "jean", "jogger", "trouser")):
        return "pants"
    return "top"


# hanging height (m) of each kind; width follows the photo
HEIGHT = {"top": 0.72, "pants": 1.04, "shorts": 0.52, "skirt": 0.42, "hat": 0.30}


def collection(name):
    n = name.lower()
    if "robhayes" in n or "authority" in n:
        return "ROBHAYES AUTHORITY"
    if "distro" in n:
        return "TDZ DISTRO"
    if any(w in n for w in ("kit", "jersey", "athletic", "run club", "golf", "soccer", "performance")):
        return "TDZ FC"
    if "rome" in n:
        return "ROME & RICHES"
    if "rolling stones" in n or "scream" in n:
        return "COLLABS"
    return "THIRTY DARK ZERO"


def cutout(path):
    """The garment out of its white studio background: RGBA, cropped to the garment."""
    from PIL import Image
    from scipy import ndimage
    im = Image.open(path).convert("RGBA")
    a = np.asarray(im).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3]
    if alpha.min() < 250:      # already cut out (the hats)
        mask = alpha > 128
    else:
        hi, lo = rgb.max(-1), rgb.min(-1)
        bg = (lo > 236) & (hi - lo < 14)
        lab, _ = ndimage.label(bg)
        edge = np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        outside = np.isin(lab, edge[edge > 0])
        mask = ~outside
        mask = ndimage.binary_opening(mask, iterations=1)
        lab2, n = ndimage.label(mask)      # keep the garment, drop specks
        if n > 1:
            sizes = ndimage.sum(mask, lab2, range(1, n + 1))
            mask = np.isin(lab2, 1 + np.where(sizes > 0.02 * sizes.max())[0])
    soft = ndimage.gaussian_filter(mask.astype(np.float32), 0.8)
    ys, xs = np.where(mask)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    out = np.dstack([rgb, np.clip(soft * 255, 0, 255)])[y0:y1, x0:x1]
    # colour bleed under the transparent part so mip-maps never fringe white
    m = mask[y0:y1, x0:x1]
    mean = out[..., :3][m].mean(0)
    out[..., :3][~m] = mean
    return Image.fromarray(out.astype(np.uint8), "RGBA")


def atlas(cuts, size=4096):
    """All garments in one texture: a square grid; returns the image and each garment's UV rectangle."""
    from PIL import Image
    n = len(cuts)
    g = int(math.ceil(math.sqrt(n)))
    cell = size // g
    img = Image.new("RGBA", (size, size), (40, 40, 40, 0))
    rects = []
    for i, c in enumerate(cuts):
        cx, cy = (i % g) * cell, (i // g) * cell
        im = c.copy()
        im.thumbnail((cell - 6, cell - 6), Image.LANCZOS)
        ox, oy = cx + (cell - im.width) // 2, cy + (cell - im.height) // 2
        img.alpha_composite(im, (ox, oy))
        # UV (0,0) bottom-left in Unreal/Blender: v flips
        rects.append((ox / size, 1 - (oy + im.height) / size, (ox + im.width) / size, 1 - oy / size))
    return img, rects


def garment_mesh(w, h, uvr, k):
    """A cloth card hanging from its hook point (origin): bulged toward +X in the middle, top edge just under the
    hanger; the photo on the front, mirrored on the back."""
    um = UMesh()
    nx, ny = 8, 10
    top = -0.10 if k in ("top", "hat") else -0.07
    u0, v0, u1, v1 = uvr

    def P(i, j):
        s, t = i / nx, j / ny                # s across (0 left .. 1 right), t down (0 top .. 1 bottom)
        y = (s - 0.5) * w
        z = top - t * h
        bulge = 0.035 * math.sin(math.pi * s) * math.sin(math.pi * min(1.0, t * 1.15 + 0.05))
        if k == "hat":
            bulge = 0.08 * math.sin(math.pi * s) * math.sin(math.pi * t)
        return (bulge, y, z), (u0 + s * (u1 - u0), v1 - t * (v1 - v0))

    for i in range(nx):
        for j in range(ny):
            (a, ua), (b, ub), (c, uc), (d, ud) = P(i, j), P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)
            um.quad(a, d, c, b, "Garment", [ua, ud, uc, ub])                       # front (+X)
            back = lambda p: (p[0] - 0.012, p[1], p[2])                           # noqa: E731
            um.quad(back(a), back(b), back(c), back(d), "Garment", [ua, ub, uc, ud])
    return um


def hanger():
    um = UMesh()
    um.cyl((0.0, 0, -0.10), (0.0, 0, 0.0), 0.004, "Chrome", 6)                  # hook stem
    um.cyl((0.0, 0, 0.0), (0.0, 0.025, 0.02), 0.004, "Chrome", 6)               # hook curl
    for s in (-1, 1):                                                            # shoulders (black plastic)
        um.cyl((0.0, 0, -0.09), (0.0, s * 0.21, -0.15), 0.009, "BlackGloss", 8)
    um.cyl((0.0, -0.21, -0.155), (0.0, 0.21, -0.155), 0.006, "BlackGloss", 6)    # bar
    return um


def fold_stack():
    """Three folded garments on a table (the top one carries the product photo as a separate card)."""
    um = UMesh()
    for k in range(3):
        z = k * 0.045
        um.box((-0.17, -0.2, z), (0.17, 0.2, z + 0.04), "Fabric")
    return um


# ---------------- the store ----------------
def store_mesh(headers):
    """Shell, fixtures and lights of one store. headers: [(bay centre (x, y), normal axis, collection)] for lit
    collection headers (their text is on SM_Merch_Signs)."""
    m = UMesh()
    hw = W / 2
    # floor, ceiling, roof
    m.box((0, -hw, -0.02), (D, hw, 0.0), "StoreFloor")
    m.quad((0, -hw, H), (0, hw, H), (D, hw, H), (D, -hw, H), "StoreWall")      # ceiling (seen from below)
    m.box((-0.15, -hw - 0.15, TOP - 0.1), (D + 0.3, hw + 0.15, TOP), "BlackGloss")
    # walls: back and sides, white inside, black outside up to the roof
    m.box((-0.15, -hw - 0.15, 0), (0.0, hw + 0.15, TOP - 0.1), "BlackGloss", skip=("+x",))
    m.quad((0.0, hw, 0), (0.0, hw, H), (0.0, -hw, H), (0.0, -hw, 0), "StoreWall")
    for s in (-1, 1):
        y_in, y_out = s * hw, s * (hw + 0.15)
        m.box((0, min(y_in, y_out), 0), (D, max(y_in, y_out), TOP - 0.1), "BlackGloss",
              skip=("-y",) if s > 0 else ("+y",))
        a, b = (0, y_in, 0), (D, y_in, 0)
        q = [a, (a[0], a[1], H), (b[0], b[1], H), b]
        m.quad(*(q[::-1] if s > 0 else q), "StoreWall")
    # front: glass either side of the entrance, mullions, fascia with the sign box
    for y0, y1 in ((-hw, -DOOR / 2), (DOOR / 2, hw)):
        m.quad((D, y0, 0.15), (D, y1, 0.15), (D, y1, H), (D, y0, H), "GlassClear")
        m.quad((D, y0, H), (D, y1, H), (D, y1, 0.15), (D, y0, 0.15), "GlassClear")
        m.box((D - 0.05, y0, 0), (D + 0.05, y1, 0.15), "BlackGloss")
        for y in np.linspace(y0, y1, 4):
            m.box((D - 0.04, y - 0.03, 0), (D + 0.04, y + 0.03, H), "BlackGloss")
    m.box((D, -hw - 0.15, H), (D + 0.3, hw + 0.15, TOP - 0.1), "BlackGloss")
    # ceiling light strips
    for x in np.arange(1.2, D - 0.5, 1.5):
        m.box((x - 0.08, -hw + 0.6, H - 0.04), (x + 0.08, hw - 0.6, H), "LightPanel")
    # wall bays: slatwall panel, lit header box, face-out arms are added per product (see layout)
    for (cx, cy), ax, _ in headers:
        if ax == "x":            # back wall, facing +X
            m.box((0.0, cy - BAY / 2 + 0.05, 0.3), (0.05, cy + BAY / 2 - 0.05, 3.1), "Slatwall")
            m.box((0.0, cy - BAY / 2 + 0.05, 3.18), (0.22, cy + BAY / 2 - 0.05, 3.58), "LightPanel")
        else:                    # side walls, facing in
            s = 1 if cy > 0 else -1
            y = s * hw
            m.box((cx - BAY / 2 + 0.05, min(y, y - s * 0.05), 0.3), (cx + BAY / 2 - 0.05, max(y, y - s * 0.05), 3.1), "Slatwall")
            m.box((cx - BAY / 2 + 0.05, min(y, y - s * 0.22), 3.18), (cx + BAY / 2 - 0.05, max(y, y - s * 0.22), 3.58), "LightPanel")
    # display tables (wood top, black base) and benches
    for y in (-3.6, 3.6):
        m.box((4.6, y - 1.0, 0.0), (5.4, y + 1.0, 0.70), "BlackGloss")
        m.box((4.5, y - 1.1, 0.70), (5.5, y + 1.1, 0.76), "Wood")
    for y in (-1.0, 1.0):
        m.box((6.6, y - 0.8, 0.0), (7.05, y + 0.8, 0.36), "BlackGloss")
        m.box((6.58, y - 0.82, 0.36), (7.07, y + 0.82, 0.46), "Leather")
    # two chrome double racks
    for y in (-6.4, 6.4):
        for yy in (y - RACK, y + RACK):
            m.cyl((2.4, yy, 1.42), (4.2, yy, 1.42), 0.016, "Chrome", 8)
        for x in (2.4, 4.2):
            m.cyl((x, y, 0.0), (x, y, 1.42), 0.02, "Chrome", 8)
            m.cyl((x, y - RACK - 0.05, 1.42), (x, y + RACK + 0.05, 1.42), 0.016, "Chrome", 8)
            m.box((x - 0.25, y - RACK, 0.0), (x + 0.25, y + RACK, 0.04), "Chrome")
    # cash wrap with the till screen, near the front on the +Y side
    m.box((7.3, 5.2, 0.0), (8.1, 7.8, 1.0), "BlackGloss")
    m.box((7.25, 5.15, 1.0), (8.15, 7.85, 1.05), "Wood")
    m.box((7.55, 6.3, 1.05), (7.6, 6.75, 1.4), "Screen")
    # mirror on the -Y wall by the front
    m.box((8.55, -hw, 0.25), (9.75, -hw + 0.03, 2.4), "Mirror")
    return m


def sign_texture(words):
    """Back-lit sign faces: white lettering on black; one row per text, returns the image and each row's UV rect."""
    from PIL import Image, ImageDraw, ImageFont
    w, rh = 2048, 128
    img = Image.new("RGB", (w, rh * len(words)), (0, 0, 0))
    dr = ImageDraw.Draw(img)
    rects = []
    for i, t in enumerate(words):
        size = 100
        f = ImageFont.truetype(FONT, size)
        while dr.textlength(t, font=f) > w - 40:
            size -= 4
            f = ImageFont.truetype(FONT, size)
        tw = dr.textlength(t, font=f)
        dr.text(((w - tw) / 2, i * rh + (rh - size) / 2 - size * 0.12), t, font=f, fill=(255, 255, 255))
        rects.append((0.0, 1 - (i + 1) / len(words), 1.0, 1 - i / len(words), tw / w))
    return img, rects


def sign_mesh(headers, rects, words):
    """Text faces: the big front sign and each collection header (UVs into T_Merch_Signs)."""
    m = UMesh()

    def face(c, along, up, hgt, r, max_w=None):
        u0, v0, u1, v1, frac = r                      # the text fills frac of its row, centred
        u0, u1 = 0.5 - frac / 2 - 0.01, 0.5 + frac / 2 + 0.01
        wdt = hgt * (u1 - u0) * ROW_ASPECT
        if max_w and wdt > max_w:
            hgt, wdt = hgt * max_w / wdt, max_w
        c = np.asarray(c, float)
        a = c - along * wdt / 2 - up * hgt / 2
        b = c + along * wdt / 2 - up * hgt / 2
        cc = c + along * wdt / 2 + up * hgt / 2
        d = c - along * wdt / 2 + up * hgt / 2
        m.quad(tuple(a), tuple(b), tuple(cc), tuple(d), "SignText", [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])

    up = np.array([0, 0, 1.0])
    # front sign: two rows on the fascia, facing +X
    face((D + 0.31, 0, 5.25), np.array([0, 1.0, 0]), up, 0.95, rects[0], W - 2.0)
    face((D + 0.31, 0, 4.45), np.array([0, 1.0, 0]), up, 0.26, rects[1])
    for (cx, cy), ax, coll in headers:
        r = rects[words.index(coll)]
        if ax == "x":
            face((0.225, cy, 3.38), np.array([0, 1.0, 0]), up, 0.2, r, BAY - 0.2)
        else:
            s = 1 if cy > 0 else -1
            face((cx, s * (W / 2 - 0.225), 3.38), np.array([s * 1.0, 0, 0]), up, 0.2, r, BAY - 0.2)
    return m


# ---------------- the layout: every product somewhere ----------------
def bays():
    """Wall bays: back wall (facing +X) and the two side walls (facing in), as (centre, facing unit vector, axis)."""
    out = []
    n_back = int(W // BAY) - 1
    for i in range(n_back):
        y = (i - (n_back - 1) / 2) * BAY
        out.append(((0.0, y), (1.0, 0.0), "x"))
    n_side = int((D - 1.6) // BAY)
    for s in (1, -1):
        for i in range(n_side):
            x = 0.9 + BAY / 2 + i * BAY
            out.append(((x, s * W / 2), (0.0, -s * 1.0), "y"))
    return out


def layout(products):
    """-> headers, placements [(mesh, product index, (x, y, z), yaw_deg)] in the store frame."""
    B = bays()
    hats = [i for i, p in enumerate(products) if p["kind"] == "hat"]
    rest = [i for i, p in enumerate(products) if p["kind"] != "hat"]
    rest.sort(key=lambda i: (products[i]["collection"], products[i]["kind"] != "top", products[i]["name"]))
    place, headers = [], []
    hat_bay = B[-1]                                   # last side bay, by the entrance: the hat wall
    wall = B[:-1]
    # fill bays column by column: tops on 3 rows (2.85, 2.0, 1.15 m); a bottom takes the lowest row (1.55 m)
    k = 0
    for (cx, cy), (fx, fy), ax in wall:
        if k >= len(rest):
            break
        headers.append(((cx, cy), ax, products[rest[k]]["collection"]))
        rows = []
        while k < len(rest) and len(rows) < 3:
            kd = products[rest[k]]["kind"]
            if kd == "pants":                 # long: always the lowest row, at most one other garment above it
                if len(rows) <= 1:
                    rows.append((rest[k], kd))
                    k += 1
                break
            rows.append((rest[k], kd))
            k += 1
        if rows[-1][1] == "pants":
            heights = [1.9] if len(rows) == 1 else [2.95, 1.55]
        else:
            heights = {1: [2.5], 2: [2.95, 2.05], 3: [2.95, 2.05, 1.15]}[len(rows)]
        yaw = math.degrees(math.atan2(fy, fx))
        for (pi, kd), hz in zip(rows, heights):
            # face-out arm and three of the garment, front to back
            arm_from = (cx + fx * 0.05, cy + fy * 0.05, hz)
            arm_to = (cx + fx * 0.42, cy + fy * 0.42, hz)
            place.append(("ARM", None, arm_from, arm_to))
            for j, off in enumerate((0.38, 0.30, 0.22)):
                pos = (cx + fx * off, cy + fy * off, hz)
                place.append(("SM_Merch_Hanger", pi, pos, yaw))
                place.append((f"G{pi}", pi, pos, yaw))
    left = rest[k:]
    if left:
        print(f"WARNING: {len(left)} products did not fit on the walls; they go on the racks")
    # hat wall: pegs in a 4 x 4 grid, every hat
    (cx, cy), (fx, fy), ax = hat_bay
    headers.append(((cx, cy), ax, "HATS"))
    yaw = math.degrees(math.atan2(fy, fx))
    slots = [(c, r) for r in range(4) for c in range(4)]
    for n, (c, r) in enumerate(slots):
        if not hats:
            break
        pi = hats[n % len(hats)]
        along = (c - 1.5) * 0.29
        # side bays run along X
        pos = (cx + along, cy + fy * 0.2, 2.75 - r * 0.6) if ax == "y" else (cx + fx * 0.2, cy + along, 2.75 - r * 0.6)
        peg_from = (pos[0] - fx * 0.15, pos[1] - fy * 0.15, pos[2] - 0.05)
        place.append(("ARM", None, peg_from, (pos[0], pos[1], pos[2] - 0.05)))
        place.append((f"G{pi}", pi, pos, yaw))
    # racks: side-hung (garment edge-on along the bar), the tops of the catalog again, plus anything left over
    tops = [i for i in rest if products[i]["kind"] == "top"]
    pool = left + tops
    n = 0
    for ry in (-6.4, 6.4):
        for side in (-RACK, RACK):
            for x in np.linspace(2.6, 4.0, 6):
                pi = pool[n % len(pool)]
                n += 1
                place.append(("SM_Merch_Hanger", pi, (float(x), ry + side, 1.42), 0.0 if side > 0 else 180.0))
                place.append((f"G{pi}", pi, (float(x), ry + side, 1.42), 0.0 if side > 0 else 180.0))
    # tables: folded stacks with the product lying on top
    flat = [i for i in rest if products[i]["kind"] == "top"]
    n = 0
    for y in (-3.6, 3.6):
        for x in (4.75, 5.25):
            for yy in (-0.65, 0.0, 0.65):
                pi = flat[n % len(flat)]
                n += 1
                place.append(("SM_Merch_FoldStack", pi, (x, y + yy, 0.76), 90.0))
                place.append((f"F{pi}", pi, (x, y + yy, 0.76 + 0.14), 90.0))
    return headers, place


def arms_mesh(place):
    m = UMesh()
    for p in place:
        if p[0] == "ARM":
            m.cyl(p[2], p[3], 0.009, "Chrome", 6)
    return m


def main():
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos", required=True, help="folder written by fetch_catalog.py --images")
    ap.add_argument("--preview", default="")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    cat = json.load(open(CATALOG))
    products = cat["products"]
    for p in products:
        p["kind"] = kind(p["name"])
        p["collection"] = collection(p["name"])
    OUT.mkdir(parents=True, exist_ok=True)

    # garments: cut out, atlas, one mesh each
    cuts = []
    for p in products:
        d = pathlib.Path(a.photos) / p["slug"]
        f = sorted(d.iterdir())[0]
        cuts.append(cutout(f))
    img, rects = atlas(cuts)
    img.save(OUT / "T_Merch_Garments.png", optimize=True)
    words = ["THIRTY DARK ZERO", "OFFICIAL STORE", "THIRTY DARK ZERO ", "TDZ DISTRO", "ROBHAYES AUTHORITY", "TDZ FC",
             "ROME & RICHES", "COLLABS", "HATS"]
    simg, srects = sign_texture(words)
    simg.save(OUT / "T_Merch_Signs.png", optimize=True)
    words[2] = "THIRTY DARK ZERO"     # the header row for the label's own line (same text, smaller row)
    man = {"frame": "store: origin middle of the back wall on the floor, +X out to the concourse, metres",
           "garments": [], "parts": []}
    for i, (p, c, r) in enumerate(zip(products, cuts, rects)):
        h = HEIGHT[p["kind"]]
        w = h * c.width / c.height
        if p["kind"] == "top" and w > 0.95:       # sleeves spread flat: keep the body a real width
            w, h = 0.95, 0.95 * c.height / c.width
        p["size_m"] = (round(w, 3), round(h, 3))
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob, n = to_blender(f"SM_Merch_G_{i:02d}", garment_mesh(w, h, r, p["kind"]))
        export(ob, OUT / f"SM_Merch_G_{i:02d}.fbx")
        man["garments"].append({"file": f"SM_Merch_G_{i:02d}.fbx", "product": p["id"], "name": p["name"],
                                "kind": p["kind"], "size_m": p["size_m"], "uv": [round(x, 5) for x in r]})
    print(f"{len(products)} garments cut out and built")

    headers, place = layout(products)
    sm = store_mesh(headers)
    am = arms_mesh(place)
    sm.v += am.v
    sm.f += [f + 0 for f in am.f]
    sm.m += am.m
    sm.uv += am.uv
    sm.f = list(range(0, len(sm.v), 3))
    parts = {"SM_Merch_Store": sm, "SM_Merch_Signs": sign_mesh(headers, srects, words),
             "SM_Merch_Hanger": hanger(), "SM_Merch_FoldStack": fold_stack()}
    for name, um in parts.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob, n = to_blender(name, um)
        export(ob, OUT / f"{name}.fbx")
        man["parts"].append({"file": f"{name}.fbx", "tris": n, "slots": [m.name for m in ob.data.materials]})
        print(f"{name}: {n:,} triangles")

    # the stores on the concourse and what every spot holds
    stores = []
    for s in SITES:
        th = math.radians(s["theta"])
        ox, oy = s["back_r"] * math.cos(th), s["back_r"] * math.sin(th)
        R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
        items = []
        for p in place:
            if p[0] == "ARM":
                continue
            mesh, pi, pos, yaw = p
            q = R @ np.array(pos[:2]) + [ox, oy]
            mesh_name = mesh if mesh.startswith("SM_") else f"SM_Merch_G_{pi:02d}"
            flat = mesh.startswith("F")
            if flat:   # the card lies face up (pitch 90), shifted so its middle sits on the stack
                gy = math.radians(s["theta"] + yaw)
                off = (0.10 + products[pi]["size_m"][1] / 2) * 0.5
                q = q - off * np.array([math.cos(gy), math.sin(gy)])
            items.append({"mesh": mesh_name, "product": products[pi]["id"] if pi is not None else None,
                          "pos_m": [round(float(q[0]), 3), round(float(q[1]), 3), round(FLOOR_Z + pos[2], 3)],
                          "yaw_deg": round(s["theta"] + yaw, 2), "pitch_deg": 90.0 if flat else 0.0,
                          "scale": 0.5 if flat else 1.0})
        stores.append({"id": s["id"], "name": s["name"], "level": 6,
                       "origin_m": [round(ox, 3), round(oy, 3), FLOOR_Z], "yaw_deg": s["theta"],
                       "size_m": [D, W, TOP], "items": items})
    STORES.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"frame": "venue model metres; Unreal: (x, -y, z) * 100 at the venue actor, yaw -> -yaw",
               "catalog": "content/merch/catalog.json",
               "products": {p["id"]: {"name": p["name"], "url": p["url"], "priceMin": p["priceMin"],
                                      "priceMax": p["priceMax"], "kind": p["kind"], "collection": p["collection"],
                                      "colours": p["colours"], "sizes": p["sizes"]} for p in products},
               "stores": stores}, open(STORES, "w"), indent=1)
    man["stores"] = [{"id": s["id"], "items": len(s["items"])} for s in stores]
    json.dump(man, open(OUT / "merch_manifest.json", "w"), indent=1)
    print(f"{len(stores)} stores, {len(stores[0]['items'])} placed pieces each, every one of {len(products)} products")
    if a.preview:
        preview(products, place, a.preview)


def preview(products, place, path):
    """Cycles check render from the store entrance."""
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    objs = {}
    for f in ["SM_Merch_Store", "SM_Merch_Signs", "SM_Merch_Hanger", "SM_Merch_FoldStack"] + \
             [f"SM_Merch_G_{i:02d}" for i in range(len(products))]:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(OUT / f"{f}.fbx"))
        objs[f] = next(iter(set(bpy.data.objects) - before))
    gtex = bpy.data.images.load(str(OUT / "T_Merch_Garments.png"))
    stex = bpy.data.images.load(str(OUT / "T_Merch_Signs.png"))
    cols = {"StoreFloor": (0.5, 0.5, 0.5, 0.25), "StoreWall": (0.85, 0.85, 0.84, 0.6), "Slatwall": (0.06, 0.06, 0.065, 0.5),
            "Chrome": (0.9, 0.9, 0.9, 0.15), "Wood": (0.45, 0.32, 0.2, 0.5), "BlackGloss": (0.01, 0.01, 0.01, 0.2),
            "Leather": (0.02, 0.02, 0.02, 0.5), "Mirror": (0.9, 0.9, 0.92, 0.02), "Fabric": (0.05, 0.05, 0.055, 0.9)}
    for mat in bpy.data.materials:
        mat.use_nodes = True
        nt = mat.node_tree
        b = nt.nodes.get("Principled BSDF")
        if not b:
            continue
        key = next((k for k in SLOTS if mat.name.startswith(k)), None)
        if key in cols:
            c = cols[key]
            b.inputs["Base Color"].default_value = c[:3] + (1,)
            b.inputs["Roughness"].default_value = c[3]
            b.inputs["Metallic"].default_value = 1.0 if key in ("Chrome", "Mirror") else 0.0
        elif key in ("LightPanel", "Screen"):
            b.inputs["Emission Color"].default_value = (1, 1, 1, 1) if key == "LightPanel" else (0.2, 0.4, 1, 1)
            b.inputs["Emission Strength"].default_value = 6.0
        elif key == "GlassClear":
            b.inputs["Alpha"].default_value = 0.12
        elif key in ("Garment", "SignText"):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = gtex if key == "Garment" else stex
            nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
            if key == "Garment":
                nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
                b.inputs["Roughness"].default_value = 0.85
            else:
                nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
                b.inputs["Emission Strength"].default_value = 3.0
    for k, o in objs.items():
        if k != "SM_Merch_Store" and k != "SM_Merch_Signs":
            o.hide_render = True
    for p in place:
        if p[0] == "ARM":
            continue
        mesh, pi, pos, yaw = p
        src = objs["SM_Merch_Hanger" if mesh == "SM_Merch_Hanger" else "SM_Merch_FoldStack" if mesh == "SM_Merch_FoldStack"
                   else f"SM_Merch_G_{pi:02d}"]
        o = src.copy()
        o.hide_render = False
        bpy.context.scene.collection.objects.link(o)
        o.location = pos
        if mesh.startswith("F"):
            o.rotation_euler = (0, math.radians(-90), math.radians(yaw))
            o.scale = (0.5, 0.5, 0.5)
            off = (0.10 + products[pi]["size_m"][1] / 2) * 0.5
            o.location = (pos[0] - off * math.cos(math.radians(yaw)), pos[1] - off * math.sin(math.radians(yaw)), pos[2])
        else:
            o.rotation_euler = (0, 0, math.radians(yaw))
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 24
    sc.render.resolution_x, sc.render.resolution_y = 1400, 800
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.3
    for x in (2.5, 6.5):
        L = bpy.data.objects.new(f"L{x}", bpy.data.lights.new(f"L{x}", "AREA"))
        L.data.energy = 1500
        L.data.size = 6
        L.location = (x, 0, H - 0.1)
        sc.collection.objects.link(L)
    import mathutils  # type: ignore
    for k, (eye, look) in enumerate([((D + 4.0, -3.0, 1.7), (0, 1.0, 1.6)), ((7.5, -7.5, 1.65), (0.0, 3.0, 1.5)),
                                     ((2.0, 0.5, 1.6), (0.0, -6.0, 1.8))]):
        cam = bpy.data.objects.new(f"cam{k}", bpy.data.cameras.new(f"cam{k}"))
        sc.collection.objects.link(cam)
        cam.location = eye
        d = mathutils.Vector(look) - mathutils.Vector(eye)
        cam.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 18
        sc.camera = cam
        sc.render.filepath = path.replace(".png", f"_{k}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
