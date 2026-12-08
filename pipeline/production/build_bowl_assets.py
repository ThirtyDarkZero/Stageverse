"""Bowl production assets for the stadium show: real seats, the ribbon LED boards and the centre-hung sky board faces.

Builds (exported like build_floor_assets.py: apply_unit_scale, -Y forward, Z up):
  SM_Prod_StadiumSeat     one stadium seat in its own frame (+X = the way it faces, origin on the tread under the
                          seat), self-rising pan folded up like an empty bowl. Unreal instances it on every seat
                          in seats.json (unreal/Scripts/build_production_led.py).
  SM_Prod_RibbonLED       LED faces laid 3 cm proud of every field-facing ribbon board on the bowl frame (the
                          venue model's ribbon bands), venue frame. Each band is rebuilt as whole screens, so the
                          picture runs along a ribbon without a step; stray pieces under 20 m stay dark.
  SM_Prod_SkyBoardLED     LED faces 4 cm proud of the centre-hung board, outside and inside, venue frame, one
                          continuous picture per side with four live camera windows (both ends and both sides).
  SM_Prod_StageLED        LED faces on the front of every led_surface in the stage kit (columns and IMAG),
                          floor frame (z 0 = top of the show floor).
  SM_Prod_RibbonFrame, SM_Prod_SkyBoardFrame
                          the black cabinet frames along the top and bottom edge of those screens.

Every LED face is cut into panels on a 4 m grid and carries four UV sets (written so Unreal's FBX import, which
flips V, ends up with these values):
  UV0  metres inside the panel: x along the screen as the viewer reads it, y up (0..4, so the pixel grid stays
       sharp even if Unreal stores the numbers at half precision)
  UV1  x: position 0..1 round the building (chases run all the way round), y: picture height in metres
  UV2  the live camera picture's texture coordinate (0..1 inside a camera window, -1 outside)
  UV3  which panel: x counted along the screen, y counted up (metres = UV3 * 4 + UV0)
Run with Blender's Python module (bpy 5.0.1):
    bpyenv/bin/python -I pipeline/production/build_bowl_assets.py --kit content/stages/stadium/stadium_horizon.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_floor_assets import Mesh, M, SLOTS  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
FEED_ASPECT = 16 / 9  # the IMAG camera render target
TREAD_BELOW_SEAT = 0.318  # seats.json z is the seat shell centre; the venue's seat pedestals stand 0.318 m lower


# ---------------- the seat ----------------
def stadium_seat(lod=0):
    """Charcoal stadium seat with the pan folded up, cast standard and armrest on its left (shared down the row).
    LOD0 ~150 triangles, LOD1 ~50, LOD2 12."""
    s = Mesh()
    if lod >= 2:
        s.box((-0.14, 0, 0.58), (0.20, 0.46, 0.52), "SeatPlastic")
        return s
    tilt = math.radians(14)  # back recline
    Rb = np.array([[math.cos(tilt), 0, math.sin(tilt)], [0, 1, 0], [-math.sin(tilt), 0, math.cos(tilt)]])
    if lod == 1:
        s.box((-0.21, 0, 0.62), (0.04, 0.46, 0.46), "SeatPlastic", Rb)
        s.box((-0.10, 0, 0.53), (0.06, 0.44, 0.40), "SeatPlastic")
        s.box((-0.04, -0.29, 0.31), (0.30, 0.05, 0.62), "SeatFrame")
        return s
    # back: five slightly yawed panels make the moulded curve, plus a rolled top edge
    for k, yy in enumerate((-0.184, -0.092, 0.0, 0.092, 0.184)):
        yaw = math.radians(-12 * (k - 2) / 2)
        Ry = np.array([[math.cos(yaw), -math.sin(yaw), 0], [math.sin(yaw), math.cos(yaw), 0], [0, 0, 1]])
        dx = -0.012 * abs(k - 2)  # wrap toward the sitter at the sides
        s.box((-0.21 + dx, yy, 0.62), (0.035, 0.094, 0.44), "SeatPlastic", Ry @ Rb)
    s.box((-0.265, 0, 0.845), (0.06, 0.44, 0.035), "SeatPlastic")
    # pan folded up (self-rising), underside facing the aisle, with its hinge bar
    fold = math.radians(-8)
    Rp = np.array([[math.cos(fold), 0, math.sin(fold)], [0, 1, 0], [-math.sin(fold), 0, math.cos(fold)]])
    s.box((-0.10, 0, 0.53), (0.05, 0.43, 0.40), "SeatPlastic", Rp)
    s.box((-0.10, 0, 0.53), (0.02, 0.36, 0.30), "SeatFrame", Rp)  # under-pan stiffener
    s.beam((-0.13, -0.29, 0.34), (-0.13, 0.29, 0.34), 0.03, "SeatFrame")  # hinge / beam
    # standard (left side) and armrest
    s.box((-0.03, -0.29, 0.30), (0.26, 0.05, 0.60), "SeatFrame")
    s.box((-0.02, -0.29, 0.015), (0.32, 0.12, 0.03), "SeatFrame")  # foot plate bolted to the tread
    s.box((0.0, -0.29, 0.635), (0.40, 0.065, 0.035), "SeatPlastic")  # armrest
    s.cyl((0.13, -0.29, 0.575), 0.045, 0.05, "SeatFrame", seg=8)  # cup holder ring at the front of the arm
    return s


# ---------------- LED faces ----------------
CELL = 4.0          # every LED face is cut into panels on a 4 m grid, counted along and up the screen
MIN_RUN_M = 20.0    # ribbon pieces shorter than this are left dark (stray steps in the venue model's bands)
FRAME = 0.07        # the black cabinet frame round a screen (m)


class LedMesh:
    """Flat polygons with four UV sets, written per corner."""

    def __init__(self):
        self.v, self.f, self.uv = [], [], [[], [], [], []]

    def poly(self, P, uvs):
        """P: corners (counter-clockwise seen from the front). uvs: four lists of (u, v), one per corner."""
        n = len(self.v)
        self.v += [list(map(float, p)) for p in P]
        self.f += [[n, n + i, n + i + 1] for i in range(1, len(P) - 1)]
        for k in range(4):
            self.uv[k] += [list(map(float, t)) for t in uvs[k]]

    def __len__(self):
        return len(self.f)


def poly_faces(npz_mesh, mat_index):
    """(corners, normal, centre) for every polygon of one material."""
    v, mi, ls, lt, li = (npz_mesh[k] for k in ("v", "mi", "ls", "lt", "li"))
    out = []
    for p in np.where(mi == mat_index)[0] if mat_index is not None else range(len(ls)):
        P = v[li[ls[p]:ls[p] + lt[p]]].astype(float)
        n = np.zeros(3)
        for i in range(1, len(P) - 1):
            n += np.cross(P[i] - P[0], P[i + 1] - P[0])
        a = np.linalg.norm(n)
        if a < 1e-9:
            continue
        out.append((P, n / a, P.mean(0)))
    return out


def load_fbx(name):
    """Venue part -> arrays (world space, model metres)."""
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(VENUE / f"{name}.fbx"))
    o = next(o for o in bpy.data.objects if o.type == "MESH")
    me = o.data
    W = np.array(o.matrix_world)
    v = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3) @ W[:3, :3].T + W[:3, 3]
    d = {"v": v, "mats": [m.name if m else "" for m in me.materials]}
    for k, src, n in (("mi", me.polygons, "material_index"), ("ls", me.polygons, "loop_start"),
                      ("lt", me.polygons, "loop_total"), ("li", me.loops, "vertex_index")):
        a = np.zeros(len(src), int)
        src.foreach_get(n, a)
        d[k] = a
    return d


def quad_corners(P, n):
    """Order a vertical quad's corners: bottom-left, bottom-right, top-right, top-left as seen from the front."""
    P = np.asarray(P, float)
    if len(P) != 4:
        return None
    right = np.cross([0, 0, 1.0], n)  # viewer faces -n, so +right = up x n
    right /= np.linalg.norm(right)
    zc = P[:, 2].mean()
    bot = sorted([p for p in P if p[2] < zc], key=lambda p: p @ right)
    top = sorted([p for p in P if p[2] >= zc], key=lambda p: p @ right)
    if len(bot) != 2 or len(top) != 2:
        return None
    return np.array([bot[0], bot[1], top[1], top[0]])


def chains(faces):
    """[(corners4, normal)] -> runs of faces joined edge to edge, each run left to right as the viewer reads it.
    Returns [(run, closed)]. The venue model's bands are in no order and broken into pieces; a run is one screen."""
    quads = [(q, n) for q, n in ((quad_corners(P, n), n) for P, n in faces) if q is not None]
    key = lambda p: tuple(np.round(p, 2))
    left = {}
    for i, (q, _) in enumerate(quads):
        left.setdefault(key(q[0]), []).append(i)
    nxt, prev = {}, {}
    for i, (q, _) in enumerate(quads):
        for j in left.get(key(q[1]), []):
            if j != i and j not in prev and np.linalg.norm(quads[j][0][3] - q[2]) < 0.05:
                nxt[i], prev[j] = j, i
                break
    runs, seen = [], set()
    for i in range(len(quads)):          # open runs start at a face with nothing on its left
        if i in prev:
            continue
        r = [i]
        while r[-1] in nxt:
            r.append(nxt[r[-1]])
        seen.update(r)
        runs.append(([quads[k] for k in r], False))
    for i in range(len(quads)):          # what is left are closed rings
        if i in seen:
            continue
        r = [i]
        seen.add(i)
        while nxt[r[-1]] not in seen:
            r.append(nxt[r[-1]])
            seen.add(r[-1])
        runs.append(([quads[k] for k in r], True))
    return runs


def clip(poly, axis, lo, hi):
    """Cut a polygon of (s, v) points to lo <= coordinate <= hi."""
    for sign, lim in ((1, lo), (-1, hi)):
        out = []
        for i, a in enumerate(poly):
            b = poly[(i + 1) % len(poly)]
            da, db = sign * (a[axis] - lim), sign * (b[axis] - lim)
            if da >= 0:
                out.append(a)
            if (da > 0 > db) or (da < 0 < db):
                t = da / (da - db)
                out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        poly = out
        if len(poly) < 3:
            return []
    return poly


def area(poly):
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))


def led_face(m, q, n, lift, s0, datum, ring, feed=None, height=None):
    """One screen face of the venue model -> LED panels on the 4 m grid.
    q: corners (bottom-left, bottom-right, top-right, top-left); s0: metres along the screen at its left edge;
    datum: (left, right) the height the picture counts up from, None for the face's own bottom edge;
    ring: (left, right) position round the building;
    feed: (s, z) -> camera picture coordinate, or None; height: the picture height (default: the face's own).
    The picture is laid out in (s, v) = metres along and up the screen, so it runs through every face of a run
    without a step, whatever the faces' slopes and heights."""
    q = [p + n * lift for p in q]
    w = float(np.linalg.norm((q[1] - q[0])[:2]))
    if w < 1e-4:
        return
    s1 = s0 + w
    if datum is None:
        datum = (q[0][2], q[1][2])
    vb = (q[0][2] - datum[0], q[1][2] - datum[1])
    vt = (q[3][2] - datum[0], q[2][2] - datum[1])
    H = (height, height) if height else (vt[0] - vb[0], vt[1] - vb[1])
    face = [(s0, vb[0]), (s1, vb[1]), (s1, vt[1]), (s0, vt[0])]

    def at(s, v):
        t = (s - s0) / w
        b, tp = q[0] + t * (q[1] - q[0]), q[3] + t * (q[2] - q[3])
        lo, hi = vb[0] + t * (vb[1] - vb[0]), vt[0] + t * (vt[1] - vt[0])
        k = (v - lo) / max(hi - lo, 1e-9)
        return b + k * (tp - b), t

    for ci in range(int(math.floor(s0 / CELL + 1e-9)), int(math.ceil(s1 / CELL - 1e-9))):
        strip = clip(face, 0, ci * CELL, (ci + 1) * CELL)
        if not strip:
            continue
        v_lo, v_hi = min(p[1] for p in strip), max(p[1] for p in strip)
        for cj in range(int(math.floor(v_lo / CELL + 1e-9)), int(math.ceil(v_hi / CELL - 1e-9))):
            cell = clip(strip, 1, cj * CELL, (cj + 1) * CELL)
            if len(cell) < 3 or area(cell) < 1e-6:
                continue
            P, uv = [], [[], [], [], []]
            for s, v in cell:
                p, t = at(s, v)
                P.append(p)
                uv[0].append((s - ci * CELL, v - cj * CELL))
                uv[1].append((ring[0] + t * (ring[1] - ring[0]), H[0] + t * (H[1] - H[0])))
                uv[2].append(feed(s, p[2]) if feed else (-1.0, -1.0))
                uv[3].append((ci, cj))
            m.poly(P, uv)


def ring_of(q, centre):
    """Position round the building (0..1, anticlockwise from +X) at a face's left and right edge."""
    a = math.atan2(q[0][1] - centre[1], q[0][0] - centre[0])
    b = math.atan2(q[1][1] - centre[1], q[1][0] - centre[0])
    ra = (a / (2 * math.pi)) % 1.0
    return ra, ra + math.remainder(b - a, 2 * math.pi) / (2 * math.pi)


def frame_run(fm, run, closed, proud=0.05):
    """The black cabinet frame of one screen: a bar along its top and bottom edge and one at each open end."""
    for q, n in run:
        o = n * proud
        up = np.array([0, 0, FRAME / 2])
        fm.beam(q[0] + o - up, q[1] + o - up, FRAME, "SteelBlack")
        fm.beam(q[3] + o + up, q[2] + o + up, FRAME, "SteelBlack")
    if not closed:
        for (q, n), (a, b) in ((run[0], (0, 3)), (run[-1], (1, 2))):
            o = n * proud
            fm.beam(q[a] + o - [0, 0, FRAME], q[b] + o + [0, 0, FRAME], FRAME, "SteelBlack")


def start_at(run, centre, angle_deg):
    """Turn a closed ring so its first face is the one at this angle (where the picture's join will sit)."""
    a = math.radians(angle_deg)
    th = lambda q: math.atan2(q[:2, 1].mean() - centre[1], q[:2, 0].mean() - centre[0])
    k = min(range(len(run)), key=lambda i: abs(math.remainder(th(run[i][0]) - a, 2 * math.pi)))
    return run[k:] + run[:k]


def ribbon_boards(frame):
    """LED on every field-facing ribbon band of the bowl frame (material 'Material.001' in the venue model).
    Each band is rebuilt as whole screens: runs of faces joined edge to edge, the picture counted along the run and
    up from its own bottom edge. Where the model's twin band on the other sideline has its faces turned inside out,
    they are used too, so both sidelines carry the same ribbons."""
    k = next(i for i, n in enumerate(frame["mats"]) if n.startswith("Material.001"))
    inward = lambda n, c: float(n[:2] @ (-c[:2] / np.linalg.norm(c[:2])))
    band = [(P, n, c) for P, n, c in poly_faces(frame, k) if abs(n[2]) < 0.3 and (P[:, 2].max() - P[:, 2].min()) < 2.5]
    faces = [(P, n, c) for P, n, c in band if inward(n, c) > 0.5]
    C = np.array([c for _, _, c in faces])
    flipped = 0
    for P, n, c in band:
        if inward(n, c) < -0.5:
            # its twin: an inward-facing band face at the same place on the other sideline, and none in front of it
            twin = (np.abs(C[:, 0] - c[0]) < 1.5) & (np.abs(C[:, 2] - c[2]) < 0.3) & (C[:, 1] * c[1] < 0) \
                & (np.abs(np.abs(C[:, 1]) - abs(c[1])) < 8.0)
            if twin.any() and np.linalg.norm(C - c, axis=1).min() > 3.0:
                faces.append((P, -n, c))
                flipped += 1
    led, fm, info = LedMesh(), Mesh(), []
    for run, closed in sorted(chains([(P, n) for P, n, _ in faces]), key=lambda r: r[0][0][0][0][2]):
        length = sum(float(np.linalg.norm((q[1] - q[0])[:2])) for q, _ in run)
        if length < MIN_RUN_M:
            continue
        if closed:
            run = start_at(run, (0.0, 0.0), 180.0)   # the join sits behind the stage
        s = 0.0
        for q, n in run:
            led_face(led, q, n, 0.03, s, None, ring_of(q, (0.0, 0.0)))
            s += float(np.linalg.norm((q[1] - q[0])[:2]))
        frame_run(fm, run, closed)
        zs = [q[0][2] for q, _ in run]
        info.append({"z_m": round(float(np.median(zs)), 1), "faces": len(run), "length_m": round(length, 1),
                     "height_m": round(float(run[0][0][3][2] - run[0][0][0][2]), 2), "ring": closed})
    return led, fm, info, flipped


def sky_board(board):
    """Both faces of the centre-hung board as one continuous picture each, with four live camera windows (the
    ends and the long sides). The board is taller on its long sides than at its ends: the picture is one canvas as
    tall as the tallest part, counted up from the board's lowest edge, so nothing steps where the height changes."""
    faces = poly_faces(board, None)
    v = board["v"]
    centre = ((v[:, 0].min() + v[:, 0].max()) / 2, (v[:, 1].min() + v[:, 1].max()) / 2)
    led, fm, info = LedMesh(), Mesh(), []
    for label, sign in (("outside", 1), ("inside", -1)):
        sel = []
        for P, n, c in faces:
            r = np.array([c[0] - centre[0], c[1] - centre[1]])
            if abs(n[2]) < 0.3 and sign * float(n[:2] @ (r / np.linalg.norm(r))) > 0.5:
                sel.append((P, n))
        runs = chains(sel)
        run, closed = max(runs, key=lambda r: len(r[0]))
        if closed:
            run = start_at(run, centre, -135.0)      # the join sits at a corner, between two camera windows
        z0 = min(float(q[:, 2].min()) for q, _ in run)
        z1 = max(float(q[:, 2].max()) for q, _ in run)
        arcs, s = [], 0.0
        for q, _ in run:
            w = float(np.linalg.norm((q[1] - q[0])[:2]))
            arcs.append((s, s + w))
            s += w
        total = s
        th = lambda p: math.atan2(p[1] - centre[1], p[0] - centre[0])
        wins = []
        for ang in (0, 90, 180, -90):   # each window fills the board's height where it sits, 16:9
            a = math.radians(ang)
            k = min(range(len(run)), key=lambda i: abs(math.remainder(th(run[i][0][:2].mean(0)) - a, 2 * math.pi)))
            q = run[k][0]
            ta, tb = th(q[0]), th(q[1])
            d = math.remainder(tb - ta, 2 * math.pi)
            f = 0.5 if abs(d) < 1e-6 else min(max(math.remainder(a - ta, 2 * math.pi) / d, 0.0), 1.0)
            zb, zt = float(q[:, 2].min()), float(q[:, 2].max())
            wins.append((a, arcs[k][0] + f * (arcs[k][1] - arcs[k][0]), zb, zt - zb, (zt - zb) * FEED_ASPECT, ang))
        for (q, n), (sa, sb) in zip(run, arcs):
            a = th(q[:2].mean(0))
            _, sc, wzb, wh, ww, _ = min(wins, key=lambda W: abs(math.remainder(a - W[0], 2 * math.pi)))
            # metres from the window's centre, the short way round the ring (the join must not cut a window)
            shift = round(((sa + sb) / 2 - sc) / total) * total if closed else 0.0
            feed = lambda s_, z_, sc=sc + shift, ww=ww, wzb=wzb, wh=wh: ((s_ - sc) / ww + 0.5, (z_ - wzb) / wh)
            led_face(led, q, n, 0.04, sa, (z0, z0), ring_of(q, centre), feed, height=z1 - z0)
        frame_run(fm, run, closed, proud=0.06)
        info.append({"side": label, "faces": len(run), "length_m": round(total, 1), "canvas_m": round(z1 - z0, 2),
                     "windows": [{"angle": w[5], "height_m": round(w[3], 2), "width_m": round(w[4], 2)} for w in wins]})
    return led, fm, info


def stage_screens(kit):
    """Front faces of the kit's LED surfaces (the audience looks toward -X). IMAG towers show the camera picture,
    cropped to fill (portrait screens show the middle of the frame)."""
    m = LedMesh()
    for e in kit["elements"]:
        if e["kind"] != "led_surface" or e.get("shape") != "rect":
            continue
        x = e["x"] + e["w"] / 2
        y0, y1 = e["y"] - e["d"] / 2, e["y"] + e["d"] / 2
        z0, z1 = e["z"], e["z"] + e["h"]
        W, H = e["d"], e["h"]
        q = np.array([(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], float)  # seen from +X: +Y is the viewer's right
        feed = None
        if e["id"].startswith("imag"):
            a = W / H
            cu = min(1.0, a / FEED_ASPECT)   # fraction of the frame width shown
            cv = min(1.0, FEED_ASPECT / a)   # fraction of the frame height shown
            feed = lambda s, z, W=W, H=H, z0=z0, cu=cu, cv=cv: (0.5 + (s / W - 0.5) * cu, 0.5 + ((z - z0) / H - 0.5) * cv)
        led_face(m, q, np.array([1.0, 0, 0]), 0.03, 0.0, (z0, z0), ((y0 + 45.0) / 90.0, (y1 + 45.0) / 90.0), feed)
    return m


# ---------------- export ----------------
def led_to_blender(name, m, slot):
    import bpy  # type: ignore
    V = np.array(m.v, float)
    F = np.array(m.f, int)
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(len(F) * 3)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", (np.arange(len(F)) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(F), 3, np.int32))
    me.update(calc_edges=True)
    me.validate()
    me.materials.append(bpy.data.materials.get(slot) or bpy.data.materials.new(slot))
    for k in range(4):
        uv = np.array(m.uv[k], float)[F.ravel()]
        uv[:, 1] = 1.0 - uv[:, 1]  # Unreal's FBX import flips V back
        layer = me.uv_layers.new(name=f"UV{k}")
        layer.data.foreach_set("uv", uv.astype(np.float32).ravel())
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, len(F)


def export(ob, path):
    import bpy  # type: ignore
    for o in bpy.data.objects:
        o.select_set(o == ob)
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, axis_forward="-Y", axis_up="Z",
                             mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False)


def main() -> None:
    import bpy  # type: ignore
    from build_floor_assets import to_blender
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(REPO / "content/stages/stadium/stadium_horizon.json"))
    ap.add_argument("--out", default=str(REPO / "unreal/SourceArt/Production"))
    a = ap.parse_args()
    kit = json.load(open(a.kit))
    out = Path(a.out) / kit["stageKit"]
    out.mkdir(parents=True, exist_ok=True)

    frame = load_fbx("SM_Stadium_Main_BowlFrame")
    ribbons, ribbon_frame, rinfo, flipped = ribbon_boards(frame)
    board = load_fbx("SM_Stadium_Main_CenterBoard")
    sky, sky_frame, sinfo = sky_board(board)
    stage = stage_screens(kit)
    print(f"ribbons: {len(rinfo)} screens, {sum(r['length_m'] for r in rinfo):.0f} m; {flipped} faces taken from the "
          f"model's inside-out twin band")

    manifest = {"stageKit": kit["stageKit"], "seat": {}, "led": []}
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for lod in range(3):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        name = "SM_Prod_StadiumSeat" + (f"_LOD{lod}" if lod else "")
        ob, tris = to_blender(name, stadium_seat(lod))
        export(ob, out / f"{name}.fbx")
        manifest["seat"][f"LOD{lod}"] = {"file": f"{name}.fbx", "tris": tris, "slots": [mm.name for mm in ob.data.materials]}
        print(f"{name}: {tris} tris")
    manifest["seat"]["tread_below_seat_m"] = TREAD_BELOW_SEAT
    for name, mesh, frame_kind, extra in (("SM_Prod_RibbonLED", ribbons, "venue", {"bands": rinfo}),
                                          ("SM_Prod_SkyBoardLED", sky, "venue", {"faces": sinfo}),
                                          ("SM_Prod_StageLED", stage, "floor", {})):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        ob, tris = led_to_blender(name, mesh, "LED")
        export(ob, out / f"{name}.fbx")
        V = np.array(mesh.v)
        manifest["led"].append({"file": f"{name}.fbx", "frame": frame_kind, "tris": tris, "role": name.split("_")[-1],
                                "bbox_m": [[round(float(x), 2) for x in V.min(0)], [round(float(x), 2) for x in V.max(0)]], **extra})
        print(f"{name}: {tris} tris {extra}")
    # the black cabinet frames round the ribbon boards and the sky board
    manifest["frames"] = []
    for name, mesh in (("SM_Prod_RibbonFrame", ribbon_frame), ("SM_Prod_SkyBoardFrame", sky_frame)):
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        ob, tris = to_blender(name, mesh)
        export(ob, out / f"{name}.fbx")
        V = mesh.arrays()[0]
        manifest["frames"].append({"file": f"{name}.fbx", "frame": "venue", "tris": tris,
                                   "bbox_m": [[round(float(x), 2) for x in V.min(0)], [round(float(x), 2) for x in V.max(0)]]})
        print(f"{name}: {tris} tris")
    manifest["led_cell_m"] = CELL
    (out / "bowl_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


if __name__ == "__main__":
    main()
