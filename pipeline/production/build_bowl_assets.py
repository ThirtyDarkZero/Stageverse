"""Bowl production assets for the stadium show: real seats, the ribbon LED boards and the centre-hung sky board faces.

Builds (exported like build_floor_assets.py: apply_unit_scale, -Y forward, Z up):
  SM_Prod_StadiumSeat     one stadium seat in its own frame (+X = the way it faces, origin on the tread under the
                          seat), self-rising pan folded up like an empty bowl. Unreal instances it on every seat
                          in seats.json (unreal/Scripts/build_production_led.py).
  SM_Prod_RibbonLED       LED faces laid 3 cm proud of every field-facing ribbon board on the bowl frame (the
                          venue model's ribbon bands), venue frame.
  SM_Prod_SkyBoardLED     LED faces 4 cm proud of the centre-hung board, outside and inside, venue frame, with
                          four live camera windows (both ends and both sides).
  SM_Prod_StageLED        LED faces on the front of every led_surface in the stage kit (columns and IMAG),
                          floor frame (z 0 = top of the show floor).

Every LED face carries three UV sets (written so Unreal's FBX import, which flips V, ends up with these values):
  UV0  metres: x along the screen as the viewer reads it, y up from the bottom of the face (pixel grid + graphics)
  UV1  x: position 0..1 round the bowl (chases run all the way round), y: face height in metres
  UV2  the live camera picture's texture coordinate (0..1 inside a camera window, -1 outside)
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
class LedMesh:
    """Quads with three UV sets, written per corner."""

    def __init__(self):
        self.v, self.f, self.uv = [], [], [[], [], []]

    def quad(self, P, uvs):
        """P: 4 corners (counter-clockwise seen from the front). uvs: three lists of 4 (u, v)."""
        n = len(self.v)
        self.v += [list(map(float, p)) for p in P]
        self.f += [[n, n + 1, n + 2], [n, n + 2, n + 3]]
        for k in range(3):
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
    return [bot[0], bot[1], top[1], top[0]]


def led_ring(faces, centre, lift, sign, windows=None, ring_len=None):
    """faces: [(corners4, normal, centre)] -> LedMesh. windows: [(angle_deg, z_bottom, height)] camera windows."""
    m = LedMesh()
    good = []
    for P, n, c in faces:
        q = quad_corners(P, n)
        if q is not None:
            good.append((q, n, c))
    th = lambda p: math.atan2(p[1] - centre[1], p[0] - centre[0])
    # arc length at each corner: order the faces by the viewer's left-to-right and accumulate edge widths
    order = sorted(good, key=lambda f: sign * th(f[2]))
    s0, arcs = 0.0, []
    for q, n, c in order:
        w = float(np.linalg.norm((q[1] - q[0])[:2]))
        arcs.append((s0, s0 + w))
        s0 += w
    total = s0
    win = []
    if windows:
        for ang, zb, h in windows:
            a = math.radians(ang)
            k = min(range(len(order)), key=lambda i: abs(math.remainder(th(order[i][2]) - a, 2 * math.pi)))
            q = order[k][0]
            # arc position of the window centre: where the angle crosses inside that face
            ta, tb = th(q[0]), th(q[1])
            f = 0.5 if abs(math.remainder(tb - ta, 2 * math.pi)) < 1e-6 else \
                min(max(math.remainder(a - ta, 2 * math.pi) / math.remainder(tb - ta, 2 * math.pi), 0.0), 1.0)
            sc = arcs[k][0] + f * (arcs[k][1] - arcs[k][0])
            win.append((a, sc, zb, h, h * FEED_ASPECT))
    for (q, n, c), (sa, sb) in zip(order, arcs):
        q = [p + n * lift for p in q]
        zb = min(p[2] for p in q)
        H = max(p[2] for p in q) - zb
        u = [sa, sb, sb, sa]
        uv0 = [(u[i], q[i][2] - zb) for i in range(4)]
        ring = [((u[i] / total) if sign > 0 else 1 - u[i] / total) for i in range(4)]
        uv1 = [(ring[i], H) for i in range(4)]
        uv2 = [(-1.0, -1.0)] * 4
        if win:
            a = th(c)
            w = min(win, key=lambda W: abs(math.remainder(a - W[0], 2 * math.pi)))
            _, sc, wzb, wh, ww = w
            uv2 = [((u[i] - sc) / ww + 0.5, (q[i][2] - wzb) / wh) for i in range(4)]
        m.quad(q, [uv0, uv1, uv2])
    return m, total


def ribbon_boards(frame):
    """Field-facing ribbon bands on the bowl frame (material 'Material.001' in the venue model)."""
    k = next(i for i, n in enumerate(frame["mats"]) if n.startswith("Material.001"))
    faces = [(P, n, c) for P, n, c in poly_faces(frame, k)
             if abs(n[2]) < 0.3 and (P[:, 2].max() - P[:, 2].min()) < 2.5
             and float(n[:2] @ (-c[:2] / np.linalg.norm(c[:2]))) > 0.5]
    # bands: cluster by height
    faces.sort(key=lambda f: f[2][2])
    bands, cur = [], [faces[0]]
    for f in faces[1:]:
        if f[2][2] - cur[-1][2][2] > 0.8:
            bands.append(cur)
            cur = []
        cur.append(f)
    bands.append(cur)
    out = LedMesh()
    info = []
    for b in bands:
        if len(b) < 6:
            continue
        m, L = led_ring(b, (0.0, 0.0), 0.03, -1)
        out.v += [list(p) for p in np.array(m.v)]
        base = len(out.v) - len(m.v)
        out.f += [[i + base for i in f] for f in m.f]
        for j in range(3):
            out.uv[j] += m.uv[j]
        info.append({"z_m": round(float(np.median([c[2] for _, _, c in b])), 1), "faces": len(b), "length_m": round(L, 1)})
    return out, info


def sky_board(board):
    """Both faces of the centre-hung board with four live camera windows each (the ends and the long sides)."""
    faces = poly_faces(board, None)
    v = board["v"]
    centre = ((v[:, 0].min() + v[:, 0].max()) / 2, (v[:, 1].min() + v[:, 1].max()) / 2)
    out, info = LedMesh(), []
    for label, sign in (("outside", 1), ("inside", -1)):
        sel = []
        for P, n, c in faces:
            r = np.array([c[0] - centre[0], c[1] - centre[1]])
            if abs(n[2]) < 0.3 and sign * float(n[:2] @ (r / np.linalg.norm(r))) > 0.5:
                sel.append((P, n, c))
        # each window fills the face height where it sits, 16:9
        wins = []
        for ang in (0, 90, 180, -90):
            a = math.radians(ang)
            P, n, c = min(sel, key=lambda f: abs(math.remainder(math.atan2(f[2][1] - centre[1], f[2][0] - centre[0]) - a, 2 * math.pi)))
            zb, zt = P[:, 2].min(), P[:, 2].max()
            wins.append((ang, zb, zt - zb))
        m, L = led_ring(sel, centre, 0.04, sign, windows=wins)
        base = len(out.v)
        out.v += m.v
        out.f += [[i + base for i in f] for f in m.f]
        for j in range(3):
            out.uv[j] += m.uv[j]
        info.append({"side": label, "faces": len(sel), "length_m": round(L, 1),
                     "windows": [{"angle": w[0], "height_m": round(float(w[2]), 2), "width_m": round(float(w[2] * FEED_ASPECT), 2)} for w in wins]})
    return out, info


def stage_screens(kit):
    """Front faces of the kit's LED surfaces (the audience looks toward -X). IMAG towers show the camera picture,
    cropped to fill (portrait screens show the middle of the frame)."""
    m = LedMesh()
    for e in kit["elements"]:
        if e["kind"] != "led_surface" or e.get("shape") != "rect":
            continue
        x = e["x"] + e["w"] / 2 + 0.03
        y0, y1 = e["y"] - e["d"] / 2, e["y"] + e["d"] / 2
        z0, z1 = e["z"], e["z"] + e["h"]
        W, H = e["d"], e["h"]
        P = [(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)]  # seen from +X: +Y is the viewer's right
        uv0 = [(0, 0), (W, 0), (W, H), (0, H)]
        ring = [((y + 45.0) / 90.0) for y in (y0, y1, y1, y0)]
        uv1 = [(r, H) for r in ring]
        if e["id"].startswith("imag"):
            a = W / H
            cu = min(1.0, a / FEED_ASPECT)   # fraction of the frame width shown
            cv = min(1.0, FEED_ASPECT / a)   # fraction of the frame height shown
            uv2 = [(0.5 - cu / 2, 0.5 - cv / 2), (0.5 + cu / 2, 0.5 - cv / 2), (0.5 + cu / 2, 0.5 + cv / 2), (0.5 - cu / 2, 0.5 + cv / 2)]
        else:
            uv2 = [(-1.0, -1.0)] * 4
        m.quad(P, [uv0, uv1, uv2])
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
    for k in range(3):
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
    ribbons, rinfo = ribbon_boards(frame)
    board = load_fbx("SM_Stadium_Main_CenterBoard")
    sky, sinfo = sky_board(board)
    stage = stage_screens(kit)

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
    (out / "bowl_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


if __name__ == "__main__":
    main()
