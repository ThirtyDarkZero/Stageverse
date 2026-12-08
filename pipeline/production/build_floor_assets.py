"""Floor hardware for an end-stage stadium show, modelled at real size from the kit's floor plan (stadium_floor.py).

Builds, in the venue frame (kit metres: field centre at the origin, +x toward the audience, Z up):
  floor-relative (Z = 0 is the top of the floor):
    SM_Prod_FloorChairs   every reserved floor chair: white plastic folding chair on a steel frame, ganged in rows
    SM_Prod_Barricade     aluminium crowd barrier sections (1 m) with the crowd-side base plate and pit-side step
    SM_Prod_FOH           front of house (foh_kit.py): two-level mix riser under a truss roof, StageVerse branding,
                          sound, lighting, video, show-call and effects positions, racks, cases, barricade ring
    SM_Prod_VIP           the StageVerse VIP riser behind front of house (vip_kit.py): three carpeted decks with
                          drink rails, a bar and a lounge, the way in under a truss arch, and the support of its screen
    SM_Prod_CamRiser      scaffold camera riser with handrails, stairs and two long-lens cameras
    SM_Prod_ADA           wheelchair platforms with rails and 1:12 ramps
  venue frame (absolute heights):
    SM_Prod_KillDrape     black masking drape laid over every killed seat (behind the stage line, IMAG/PA kills)

Material slots (assigned to StageVerse master materials in Unreal by unreal/Scripts/build_production.py):
  ChairPlastic, Steel, Aluminium, DeckBlack, TentFabric, Drape, Console, Glass; and with their own materials:
  Screen (lit control screens), WorkLight, EdgeLight, BrandBanner, BrandScrim, BrandVIP (printed StageVerse
  panels), BrandCase (the StageVerse stencil on road cases); VipCarpet, VipGold, VipLeather

Exported like pipeline/venues/stadium_prep.py (apply_unit_scale, -Y forward, Z up) so the parts land in the same
frame as the venue. Run with Blender's Python module (bpy 5.0.1):
    bpyenv/bin/python -I pipeline/production/build_floor_assets.py --kit content/stages/stadium/stadium_horizon.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

REPO = Path(__file__).resolve().parents[2]
SLOTS = ["ChairPlastic", "Steel", "Aluminium", "DeckBlack", "TentFabric", "Drape", "Console", "Glass", "SeatPlastic", "SeatFrame",
         "SteelBlack", "Ballast", "Chain", "Motor", "PABox", "PAGrille", "Skirt", "Tape", "CableRamp",
         "Fixture", "Lens", "Beam", "LowFog",
         # lit and printed finishes (their own materials in Unreal): control screens, work and edge lights, branding
         "Screen", "WorkLight", "EdgeLight", "BrandBanner", "BrandScrim",
         # the VIP riser's finishes, its print, and the stencil on the road cases
         "VipCarpet", "VipGold", "VipLeather", "BrandVIP", "BrandCase",
         # outside the building (exterior_kit.py): the sign sheet and the floodlights' lamp faces
         "BrandSigns", "FloodLight"]
M = {n: i for i, n in enumerate(SLOTS)}


class Mesh:
    """Triangle soup builder: boxes, cylinders and quads with a material per face; numpy tiling for instances."""

    def __init__(self):
        self.v, self.f, self.m = [], [], []
        self.t = {}     # explicit UVs for some vertex blocks: {index into self.v: (n, 2)}; the rest get box UVs
        self.n = 0

    def add(self, verts, faces, mat, uv=None):
        if uv is not None:
            self.t[len(self.v)] = np.asarray(uv, float)
        self.v.append(np.asarray(verts, float))
        self.f.append(np.asarray(faces, int) + self.n)
        self.m.append(np.full(len(faces), M[mat]))
        self.n += len(verts)

    def quad(self, p, mat, uv=((0, 0), (1, 0), (1, 1), (0, 1)), both=False):
        """A flat panel from four corners (bottom left, bottom right, top right, top left as seen from its face) with
        its own UVs: a printed banner or a screen. both: readable from behind too (mirrored there)."""
        self.add(p, [[0, 1, 2], [0, 2, 3]], mat, uv)
        if both:
            self.add([p[1], p[0], p[3], p[2]], [[0, 1, 2], [0, 2, 3]], mat, [uv[1], uv[0], uv[3], uv[2]])

    def take(self, other):
        """Everything in another Mesh, as it stands."""
        for k, uv in other.t.items():
            self.t[len(self.v) + k] = uv
        self.v += other.v
        self.f += [f + self.n for f in other.f]
        self.m += other.m
        self.n += other.n

    def uvs(self):
        """(n, 2) explicit UVs, NaN where the box UVs apply."""
        out = np.full((self.n, 2), np.nan)
        at = 0
        for k, v in enumerate(self.v):
            if k in self.t:
                out[at:at + len(v)] = self.t[k]
            at += len(v)
        return out

    def box(self, c, s, mat, rot=None):
        """Axis box at centre c, size s; rot: optional 3x3 applied about c."""
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        p = np.array([[-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
                      [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]])
        if rot is not None:
            p = p @ np.asarray(rot).T
        f = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4],
             [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
        self.add(p + np.asarray(c), f, mat)

    def beam(self, a, b, t, mat):
        """Square tube of thickness t from point a to point b."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = b - a
        L = np.linalg.norm(d)
        if L < 1e-6:
            return
        z = d / L
        x = np.cross(z, [0, 0, 1]) if abs(z[2]) < 0.99 else np.array([1.0, 0, 0])
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        R = np.stack([x, y, z], 1)
        self.box((a + b) / 2, (t, t, L), mat, R)

    def cyl(self, c, r, h, mat, seg=12):
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        ring = np.c_[r * np.cos(ang), r * np.sin(ang)]
        v = np.r_[np.c_[ring, np.zeros(seg)], np.c_[ring, np.full(seg, h)], [[0, 0, 0], [0, 0, h]]] + np.asarray(c)
        f = []
        for i in range(seg):
            j = (i + 1) % seg
            f += [[i, j, seg + j], [i, seg + j, seg + i], [2 * seg, j, i], [2 * seg + 1, seg + i, seg + j]]
        self.add(v, f, mat)

    def merge(self, other, xforms):
        """Tile another Mesh at many (x, y, z, yaw_deg) placements."""
        V = np.concatenate(other.v)
        F = np.concatenate(other.f)
        Mm = np.concatenate(other.m)
        T = other.uvs() if other.t else None
        for x, y, z, yaw in xforms:
            c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
            R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
            if T is not None:
                self.t[len(self.v)] = T
            self.v.append(V @ R.T + [x, y, z])
            self.f.append(F + self.n)
            self.m.append(Mm)
            self.n += len(V)

    def arrays(self):
        return np.concatenate(self.v), np.concatenate(self.f), np.concatenate(self.m)


# ---------------- parts ----------------
def folding_chair():
    """White plastic folding chair, facing -X (the stage). Seat 0.45 m high, 0.46 m wide."""
    c = Mesh()
    c.box((0.0, 0, 0.455), (0.42, 0.44, 0.03), "ChairPlastic")                       # seat pan
    tilt = math.radians(12)
    R = np.array([[math.cos(tilt), 0, math.sin(tilt)], [0, 1, 0], [-math.sin(tilt), 0, math.cos(tilt)]])
    c.box((0.205, 0, 0.80), (0.025, 0.42, 0.26), "ChairPlastic", R)                  # backrest
    for s in (-1, 1):
        y = s * 0.215
        c.beam((0.17, y, 0.0), (0.24, y, 0.94), 0.022, "Steel")                       # rear legs up into the back
        c.beam((-0.19, y, 0.0), (0.10, y, 0.44), 0.022, "Steel")                      # front legs (scissor)
        c.beam((-0.20, y, 0.44), (0.17, y, 0.44), 0.02, "Steel")                      # seat rail
    c.beam((-0.19, -0.215, 0.05), (-0.19, 0.215, 0.05), 0.018, "Steel")              # foot rail
    c.beam((0.17, -0.215, 0.20), (0.17, 0.215, 0.20), 0.018, "Steel")                # gang bar
    return c


def barricade_section():
    """1 m aluminium crowd barrier, crowd side +X: base plate under the crowd, step on the pit side (-X)."""
    b = Mesh()
    b.box((0.0, 0, 1.15), (0.10, 1.0, 0.08), "Aluminium")                            # top rail (rounded in real life)
    b.box((0.0, 0, 0.62), (0.03, 0.98, 1.0), "Aluminium")                            # mesh panel
    for s in (-1, 1):
        b.beam((0.0, s * 0.48, 0.0), (0.0, s * 0.48, 1.18), 0.06, "Aluminium")      # uprights
        b.beam((0.0, s * 0.48, 1.05), (0.85, s * 0.48, 0.02), 0.05, "Aluminium")    # brace down to the plate
    b.box((0.55, 0, 0.01), (1.0, 1.0, 0.02), "Steel")                                # crowd-side base plate
    b.box((-0.16, 0, 0.32), (0.26, 1.0, 0.03), "Aluminium")                          # security step
    return b


def foh(c):
    """Front of house at c = (x, y): the two-level mix riser, its roof, branding and every position (foh_kit.py)."""
    import sys
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import foh_kit
    return foh_kit.build(Mesh, c)


def vip(item, screen):
    """The StageVerse VIP riser behind front of house and the support of its screen (vip_kit.py)."""
    import sys
    here = str(Path(__file__).resolve().parent)
    if here not in sys.path:
        sys.path.insert(0, here)
    import vip_kit
    return vip_kit.build(Mesh, item, screen)


def vip_screen_led(screen):
    """The lit face of the screen at the VIP riser: its own LED mesh (four UV sets, like every screen in the
    building), facing the riser (+X) and carrying the show's whole camera picture."""
    import numpy as np
    import build_bowl_assets as bba
    m = bba.LedMesh()
    x, y, w, h, z0 = screen["x"], screen["y"], screen["w"], screen["h"], screen["z"]
    y0, y1 = y - w / 2, y + w / 2
    q = np.array([(x, y0, z0), (x, y1, z0), (x, y1, z0 + h), (x, y0, z0 + h)], float)
    feed = lambda s, z: (s / w, (z - z0) / h)
    bba.led_face(m, q, np.array([1.0, 0, 0]), 0.03, 0.0, (z0, z0), ((y0 + 45.0) / 90.0, (y1 + 45.0) / 90.0), feed)
    return m


def cam_riser(c):
    m = Mesh()
    x, y = c
    W, D, H = 3.0, 5.0, 1.8
    m.box((x, y, H - 0.05), (W, D, 0.1), "DeckBlack")
    for sx in (-1, 0, 1):
        for sy in (-1, 0, 1):
            m.beam((x + sx * (W / 2 - 0.05), y + sy * (D / 2 - 0.05), 0), (x + sx * (W / 2 - 0.05), y + sy * (D / 2 - 0.05), H - 0.1), 0.048, "Steel")
    for sy in (-1, 1):
        m.beam((x - W / 2, y + sy * D / 2, H + 1.0), (x + W / 2, y + sy * D / 2, H + 1.0), 0.048, "Steel")
        m.beam((x - W / 2, y + sy * D / 2, 0.3), (x + W / 2, y + sy * D / 2, 0.3), 0.048, "Steel")
    m.beam((x + W / 2, y - D / 2, H + 1.0), (x + W / 2, y + D / 2, H + 1.0), 0.048, "Steel")
    for k in range(6):  # stairs off the side, clear of front of house behind
        m.box((x + 0.6, y + D / 2 + 0.15 + k * 0.28, H - 0.3 * (k + 1)), (1.0, 0.28, 0.04), "Steel")
    for dy in (-1.0, 1.0):  # two long-lens cameras on tripods, facing the stage
        for t in range(3):
            a = 2 * math.pi * t / 3
            m.beam((x, y + dy, H + 1.3), (x + 0.45 * math.cos(a), y + dy + 0.45 * math.sin(a), H), 0.03, "Steel")
        m.box((x, y + dy, H + 1.45), (0.5, 0.25, 0.3), "Console")
        m.box((x - 0.5, y + dy, H + 1.45), (0.6, 0.2, 0.2), "Console")  # long lens toward the stage
    return m


def ada(c):
    m = Mesh()
    x, y = c
    W, D, H = 3.0, 10.0, 0.6
    m.box((x, y, H / 2), (W, D, H), "DeckBlack")
    for sy in (-1, 1):
        m.beam((x - W / 2, y + sy * D / 2, H + 1.05), (x + W / 2, y + sy * D / 2, H + 1.05), 0.048, "Aluminium")
    m.beam((x + W / 2, y - D / 2, H + 1.05), (x + W / 2, y + D / 2, H + 1.05), 0.048, "Aluminium")
    for k in range(int(D) + 1):
        m.beam((x + W / 2, y - D / 2 + k, H), (x + W / 2, y - D / 2 + k, H + 1.05), 0.04, "Aluminium")
    L = H * 12  # 1:12 ramp along the back
    a = math.atan2(H, L)
    R = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])
    m.box((x + W / 2 + L / 2, y - D / 2 + 0.75, H / 2), (math.hypot(L, H), 1.5, 0.05), "DeckBlack", R)
    return m


def drape(seats, kills, lift=0.60):
    """Black drape over killed seats: a height-field sheet laid over the seat backs, split at gaps > 1.6 m.
    seats.json z is the seat centre; the instanced seats' backs stand 0.53 m above it, so the sheet sits at +0.6 m."""
    from scipy.spatial import Delaunay
    m = Mesh()
    for sec in seats["sections"]:
        killed = set(kills.get(sec["id"], []))
        pts = np.array([[s[0] / 100, -s[1] / 100, s[2] / 100 + lift] for k, s in enumerate(sec["seats"]) if s[5] == 2 or k in killed])
        if len(pts) < 3:
            continue
        try:
            tri = Delaunay(pts[:, :2])
        except Exception:
            continue
        T = tri.simplices
        e = np.max([np.linalg.norm(pts[T[:, i], :2] - pts[T[:, (i + 1) % 3], :2], axis=1) for i in range(3)], axis=0)
        T = T[e < 1.6]
        if len(T):
            m.add(pts, T[:, [0, 2, 1]], "Drape")
    return m


# ---------------- export ----------------
def to_blender(name, mesh):
    import bpy  # type: ignore
    V, F, Mi = mesh.arrays()
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    me.loops.add(len(F) * 3)
    me.loops.foreach_set("vertex_index", F.astype(np.int32).ravel())
    me.polygons.add(len(F))
    me.polygons.foreach_set("loop_start", (np.arange(len(F)) * 3).astype(np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(F), 3, np.int32))
    me.polygons.foreach_set("material_index", Mi.astype(np.int32))
    me.update(calc_edges=True)
    if me.validate():        # it dropped faces: every UV after them would land on the wrong corner
        print(f"WARNING {name}: doubled or degenerate faces were dropped; printed panels after them may be misplaced")
    used = sorted(set(Mi.tolist()))
    for i in range(len(SLOTS)):
        mat = bpy.data.materials.get(SLOTS[i]) or bpy.data.materials.new(SLOTS[i])
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    # world-aligned box UVs (1 UV unit = 1 m) so tiling textures work
    uv = me.uv_layers.new(name="UVMap")
    co = V[F.ravel()]
    nrm = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    ax = np.repeat(np.argmax(np.abs(nrm), 1), 3)
    u = np.where(ax == 0, co[:, 1], co[:, 0])
    v = np.where(ax == 2, co[:, 1], co[:, 2])
    box_uv = np.c_[u, v]
    own = mesh.uvs()[F.ravel()] if getattr(mesh, "t", None) else None
    if own is not None:                       # panels that bring their own UVs (branding, screens)
        keep = ~np.isnan(own[:, 0])
        box_uv[keep] = own[keep]
    uv.data.foreach_set("uv", box_uv.astype(np.float32).ravel())
    # drop material slots that are not used so Unreal gets only real ones
    for i in reversed(range(len(SLOTS))):
        if i not in used:
            ob.active_material_index = i
            bpy.context.view_layer.objects.active = ob
            bpy.ops.object.material_slot_remove()
    return ob, len(F)


def main() -> None:
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(REPO / "content/stages/stadium/stadium_horizon.json"))
    ap.add_argument("--out", default=str(REPO / "unreal/SourceArt/Production"))
    a = ap.parse_args()
    kit = json.load(open(a.kit))
    floor = json.load(open(Path(a.kit).with_suffix(".floor.json")))
    seats = json.load(open(REPO / "unreal/SourceArt/Venues/Stadium_Main/seats.json"))
    out = Path(a.out) / kit["stageKit"]
    out.mkdir(parents=True, exist_ok=True)

    parts = {}
    ch = Mesh()
    ch.merge(folding_chair(), [(x, y, 0.0, 0.0) for x, y, _ in floor["chairs"]])
    parts["SM_Prod_FloorChairs"] = (ch, "floor")
    bar, sec = Mesh(), barricade_section()
    xf = []
    for b in floor["barricade"]:
        if "circle" in b:
            cx, cy, r = b["circle"]
            n = int(2 * math.pi * r)
            for k in range(n):
                t = 2 * math.pi * (k + 0.5) / n
                px, py = cx + r * math.cos(t), cy + r * math.sin(t)
                if px < cx and abs(py) < 2.0 + 1.8:  # opening where the runway meets the B-stage
                    continue
                xf.append((px, py, 0.0, math.degrees(t)))  # crowd side (+X of the section) points outward
        else:
            (x0, y0), (x1, y1) = b["pts"]
            L = math.hypot(x1 - x0, y1 - y0)
            ang = math.degrees(math.atan2(y1 - y0, x1 - x0)) - 90.0  # section's +X = crowd side
            mx, my = (x0 + x1) / 2, (y0 + y1) / 2
            if x0 == x1:  # front of stage: crowd toward +X
                ang = 0.0
            else:  # runway sides: crowd away from the centre line
                ang = 90.0 if my > 0 else -90.0
            for k in range(int(L)):
                f = (k + 0.5) / max(int(L), 1)
                xf.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, 0.0, ang))
    bar.merge(sec, xf)
    parts["SM_Prod_Barricade"] = (bar, "floor")
    items = {i["kind"]: i for i in floor["items"]}
    parts["SM_Prod_FOH"] = (foh((items["foh_riser"]["x"], items["foh_riser"]["y"])), "floor")
    parts["SM_Prod_CamRiser"] = (cam_riser((items["camera_riser"]["x"], items["camera_riser"]["y"])), "floor")
    if "vip_riser" in items:
        parts["SM_Prod_VIP"] = (vip(items["vip_riser"], items["vip_screen"]), "floor")
    adam = Mesh()
    for p in floor["items"]:
        if p["kind"] == "ada_platform":
            adam.take(ada((p["x"], p["y"])))
    parts["SM_Prod_ADA"] = (adam, "floor")
    parts["SM_Prod_KillDrape"] = (drape(seats, floor["productionKills"]["seats"]), "venue")

    bpy.ops.wm.read_factory_settings(use_empty=True)
    manifest = {"stageKit": kit["stageKit"], "units": "metres in the venue frame; 'floor' parts sit on the floor top (z 0 = floor), "
                "'venue' parts at absolute venue heights", "slots": SLOTS, "parts": []}
    for name, (mesh, frame) in parts.items():
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        ob, tris = to_blender(name, mesh)
        ob.select_set(True)
        f = out / f"{name}.fbx"
        bpy.ops.export_scene.fbx(filepath=str(f), use_selection=True, apply_unit_scale=True, axis_forward="-Y", axis_up="Z",
                                 mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False)
        V = mesh.arrays()[0]
        manifest["parts"].append({"file": f.name, "frame": frame, "tris": int(tris), "slots": [m.name for m in ob.data.materials],
                                  "bbox_m": [[round(float(v), 2) for v in V.min(0)], [round(float(v), 2) for v in V.max(0)]]})
        print(f"{name}: {tris:,} tris -> {f}")
    if "vip_screen" in items:   # an LED face like the building's screens: placed by the LED step, not the floor step
        import numpy as np
        import build_bowl_assets as bba
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        led = vip_screen_led(items["vip_screen"])
        ob, tris = bba.led_to_blender("SM_Prod_VIPScreenLED", led, "LED")
        bba.export(ob, out / "SM_Prod_VIPScreenLED.fbx")
        V = np.array(led.v)
        manifest["led"] = [{"file": "SM_Prod_VIPScreenLED.fbx", "frame": "floor", "tris": tris, "role": "VIPScreenLED",
                            "bbox_m": [[round(float(v), 2) for v in V.min(0)], [round(float(v), 2) for v in V.max(0)]]}]
        print(f"SM_Prod_VIPScreenLED: {tris} tris")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


if __name__ == "__main__":
    main()
