"""Obsidian showrooms for the concourses: an auto-show stand around a to-scale Obsidian V8 on a turntable (Blender).

Obsidian (Rob's car brand) is the stadium's naming sponsor. Every concourse level gets an Obsidian showroom in the
style of a modern car-brand store crossed with an auto-show stand:
  - black mirror floor with gold inlay, matte black walls and ceiling, a glass storefront with an 11 m open entrance
    and a gold OBSIDIAN fascia over it;
  - the Obsidian V8 Founder Edition at real size on a 6.2 m turntable that turns (Unreal: rotating movement), the
    plinth edged with a chasing gold LED ring, brass stanchions round it;
  - a 20 x 5 m LED video wall behind the car (the car, OBSIDIAN V8, FOUNDER EDITION, LAUNCHING 2028), the full spec
    wall on one side and the design reveal board (the 3D model's renders) back-lit on the other, two spec totems at the entrance, a reception
    desk, an oval halo light over the car, linear light strips across the ceiling and gold LED coves.
Writes unreal/SourceArt/Obsidian/: SM_Obsidian_Showroom (solid shell and furniture), SM_Obsidian_ShowroomGlow (every
lit face: screens, signs, light strips; no collision), SM_Obsidian_Turntable (the turning disc),
T_Obsidian_Signs.png (the 4096 signage atlas), obsidian_manifest.json; and content/sponsor/obsidian.json (the car's
specs, the showroom sites in the venue frame, their light rigs). The car itself is build_obsidian_car.py.

    python pipeline/obsidian/build_obsidian_assets.py --reveal-dir <folder of reveal renders> [--atlas-only]
        [--preview out.png]
"""
import argparse
import json
import math
import pathlib
import sys

import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import blender_util as bu  # noqa: E402
import obsidian_art as art  # noqa: E402
import obsidian_car as car  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Obsidian"
DATA = REPO / "content/sponsor/obsidian.json"

# showroom, local frame: origin at the middle of the back wall on the floor, +X out through the storefront, Z up (m)
W, D = 22.0, 12.0
TT = (6.0, 0.0)          # turntable centre
TT_R = 3.1
TT_TOP = 0.14
DOOR = 11.0
# sites (venue frame: field centre origin, metres): back wall on the concourse's inner side, storefront facing out
SITES = [
    {"id": "OBS-L6-E", "name": "Obsidian Showroom, Level 6 East", "level": 6, "theta": 110.0, "back_r": 136.0,
     "floor_z": 33.08, "H": 6.5},
    {"id": "OBS-L6-W", "name": "Obsidian Showroom, Level 6 West", "level": 6, "theta": 250.0, "back_r": 136.0,
     "floor_z": 33.08, "H": 6.5},
    {"id": "OBS-L4C-W", "name": "Obsidian Showroom, 400 Level West", "level": 7, "theta": 280.0, "back_r": 143.5,
     "floor_z": 48.52, "H": 6.0},
]


class USoup(car.Soup):
    """Triangle soup with an optional UV per corner (box projection, 1 UV = 1 m, where none is given)."""

    def __init__(self):
        super().__init__()
        self.uv = []

    def tri(self, a, b, c, mat, uvs=None):
        super().tri(a, b, c, mat)
        if uvs is None:
            n = np.cross(np.subtract(b, a), np.subtract(c, a))
            ax = int(np.argmax(np.abs(n)))
            pick = {0: (1, 2), 1: (0, 2), 2: (0, 1)}[ax]
            uvs = [(p[pick[0]], p[pick[1]]) for p in (a, b, c)]
        self.uv += list(uvs)

    def quad(self, a, b, c, d, mat, uvs=None):
        if uvs:
            self.tri(a, b, c, mat, [uvs[0], uvs[1], uvs[2]])
            self.tri(a, c, d, mat, [uvs[0], uvs[2], uvs[3]])
        else:
            self.tri(a, b, c, mat)
            self.tri(a, c, d, mat)

    def abox(self, lo, hi, mat):
        """Axis-aligned box from lo to hi."""
        c = (np.array(lo) + hi) / 2
        self.box(c, np.array(hi) - lo, mat)

    def sign(self, centre, normal_axis, width, height, region, mat="ObsScreen", flip=False):
        """A flat sign showing an atlas region, facing +normal_axis ('x', '-x', 'y', '-y'); centre = middle of it."""
        u0, v0, u1, v1 = art.uv_rect(region)
        cx, cy, cz = centre
        hw, hh = width / 2, height / 2
        if normal_axis == "x":
            q = [(cx, cy - hw, cz - hh), (cx, cy + hw, cz - hh), (cx, cy + hw, cz + hh), (cx, cy - hw, cz + hh)]
        elif normal_axis == "-x":
            q = [(cx, cy + hw, cz - hh), (cx, cy - hw, cz - hh), (cx, cy - hw, cz + hh), (cx, cy + hw, cz + hh)]
        elif normal_axis == "y":
            q = [(cx + hw, cy, cz - hh), (cx - hw, cy, cz - hh), (cx - hw, cy, cz + hh), (cx + hw, cy, cz + hh)]
        else:  # -y
            q = [(cx - hw, cy, cz - hh), (cx + hw, cy, cz - hh), (cx + hw, cy, cz + hh), (cx - hw, cy, cz + hh)]
        self.quad(*q, mat, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)])


def ring(so, cx, cy, z0, z1, r_in, r_out, mat, seg=72, rx=1.0, ry=1.0, top=True, outer=True, inner=False):
    a = np.linspace(0, 2 * math.pi, seg + 1)
    P = lambda r, t, z: (cx + r * rx * math.cos(t), cy + r * ry * math.sin(t), z)  # noqa: E731
    for t0, t1 in zip(a[:-1], a[1:]):
        if top:
            so.quad(P(r_in, t0, z1), P(r_out, t0, z1), P(r_out, t1, z1), P(r_in, t1, z1), mat)
        if outer:
            so.quad(P(r_out, t0, z0), P(r_out, t1, z0), P(r_out, t1, z1), P(r_out, t0, z1), mat)
        if inner:
            so.quad(P(r_in, t1, z0), P(r_in, t0, z0), P(r_in, t0, z1), P(r_in, t1, z1), mat)


def vrevolve(so, prof, c, mat, seg=16):
    """Upright surface of revolution about a vertical axis at c: prof = [(radius, z)] from the bottom up."""
    a = np.linspace(0, 2 * math.pi, seg + 1)
    for (r0, z0), (r1, z1) in zip(prof[:-1], prof[1:]):
        for t0, t1 in zip(a[:-1], a[1:]):
            P = lambda r, t, z: (c[0] + r * math.cos(t), c[1] + r * math.sin(t), z)  # noqa: E731
            so.quad(P(r0, t0, z0), P(r0, t1, z0), P(r1, t1, z1), P(r1, t0, z1), mat)


def disc(so, cx, cy, z, r, mat, seg=72, up=True):
    a = np.linspace(0, 2 * math.pi, seg + 1)
    for t0, t1 in zip(a[:-1], a[1:]):
        p0 = (cx + r * math.cos(t0), cy + r * math.sin(t0), z)
        p1 = (cx + r * math.cos(t1), cy + r * math.sin(t1), z)
        so.tri((cx, cy, z), p0, p1, mat) if up else so.tri((cx, cy, z), p1, p0, mat)


def showroom(H):
    """(shell, glow): the solid store and every lit face."""
    s, g = USoup(), USoup()
    hw = W / 2
    # floor: black mirror with a gold inlay border
    s.abox((0, -hw, -0.06), (D, hw, 0.02), "ObsFloor")
    for y in (-hw + 0.45, hw - 0.45):
        s.abox((0.45, y - 0.04, 0.02), (D - 0.45, y + 0.04, 0.024), "ObsGold")
    s.abox((0.41, -hw + 0.45, 0.02), (0.49, hw - 0.45, 0.024), "ObsGold")
    # walls and ceiling (matte black), outside skin included
    s.abox((-0.3, -hw, 0), (0, hw, H), "ObsWall")
    for y0 in (-hw - 0.25, hw):
        s.abox((-0.3, y0, 0), (D, y0 + 0.25, H), "ObsWall")
    s.abox((-0.3, -hw - 0.25, H), (D + 0.3, hw + 0.25, H + 0.35), "ObsWall")
    # storefront: glass either side of the open entrance, mullions, the fascia over it
    head = H - 1.5
    for side in (-1, 1):
        y_a, y_b = side * DOOR / 2, side * hw
        lo, hi = min(y_a, y_b), max(y_a, y_b)
        s.abox((D - 0.03, lo, 0.02), (D + 0.03, hi, head), "ObsGlass")
        for y in np.linspace(lo, hi, 4):
            s.abox((D - 0.06, y - 0.04, 0.0), (D + 0.06, y + 0.04, head), "ObsGold")
    s.abox((D - 0.2, -hw - 0.25, head), (D + 0.35, hw + 0.25, H + 0.35), "ObsWall")
    g.sign((D + 0.36, 0, head + 0.75), "x", 16.0, 1.0, "wordmark")
    g.sign((D - 0.21, 0, head + 0.75), "-x", 12.0, 0.75, "launch")
    g.abox((D + 0.30, -hw - 0.25, head - 0.06), (D + 0.38, hw + 0.25, head - 0.02), "ObsLightGold")   # fascia underline
    # outside of the side walls: tall crest banners facing the concourse flow
    g.sign((D / 2, hw + 0.26, H / 2), "y", 2.9, 5.8, "banner0")
    g.sign((D / 2, -hw - 0.26, H / 2), "-y", 2.9, 5.8, "banner4")
    # LED video wall behind the car, its frame
    s.abox((0, -10.3, 0.35), (0.16, 10.3, 5.85), "ObsGloss")
    g.sign((0.17, 0, 3.1), "x", 20.0, 5.0, "wall")
    # spec wall (left, +Y) and the blueprint (right, -Y), back-lit in gold-edged frames
    s.abox((1.3, hw - 0.12, 0.8), (9.7, hw, 5.2), "ObsGloss")
    g.sign((5.5, hw - 0.13, 3.0), "-y", 8.0, 4.0, "specs")
    s.abox((1.5, -hw, 0.7), (9.5, -hw + 0.12, 5.9), "ObsGloss")
    g.sign((5.5, -hw + 0.13, 3.3), "y", 7.2, 4.8, "blueprint")
    for y, nrm in ((hw - 0.125, -1), (-hw + 0.125, 1)):
        for z in ((0.78, 0.82) if nrm < 0 else (0.68, 0.72)):
            g.abox((1.3 if nrm < 0 else 1.5, y - 0.01, z), (9.7 if nrm < 0 else 9.5, y + 0.01, z + 0.03), "ObsLightGold")
    # turntable plinth (static) with the chasing LED edge; the disc itself is its own mesh
    ring(s, *TT, 0.0, TT_TOP - 0.02, TT_R + 0.02, TT_R + 0.32, "ObsGloss", inner=True)
    ring(g, *TT, 0.015, 0.06, TT_R + 0.32, TT_R + 0.325, "ObsLightGold", top=False)
    disc(s, *TT, 0.0, TT_R + 0.03, "ObsWall")
    # stanchions and velvet rope, open at the front so people can walk up to the car
    posts = [(TT[0] + 4.3 * math.cos(a), TT[1] + 4.3 * math.sin(a)) for a in np.radians(np.arange(22.5, 360, 45))]
    for x, y in posts:
        vrevolve(s, [(0.0, 0.0), (0.18, 0.0), (0.18, 0.03), (0.03, 0.05), (0.03, 0.95), (0.05, 0.97), (0.05, 1.03),
                     (0.0, 1.05)], (x, y), "ObsGold")
    for k in range(len(posts)):
        (x0, y0), (x1, y1) = posts[k], posts[(k + 1) % len(posts)]
        if (x0 + x1) / 2 > TT[0] + 3.5:     # the opening toward the entrance
            continue
        mid = ((x0 + x1) / 2, (y0 + y1) / 2, 0.80)
        d = np.array([x1 - x0, y1 - y0, 0.0])
        Lg = float(np.linalg.norm(d))
        ex = d / Lg
        R = np.stack([ex, np.cross([0, 0, 1.0], ex), [0, 0, 1.0]], 1)
        s.box(mid, (Lg - 0.1, 0.035, 0.035), "ObsRope", R)
    # spec totems at the entrance
    for y, region in ((7.6, "banner1"), (-7.6, "banner2")):
        s.abox((D - 2.4, y - 0.5, 0), (D - 2.0, y + 0.5, 2.3), "ObsGloss")
        g.sign((D - 1.99, y, 1.25), "x", 0.85, 1.7, region)
    # reception desk with the crest on its front
    s.abox((2.0, -9.4, 0), (3.0, -6.6, 1.05), "ObsGloss")
    s.abox((1.95, -9.45, 1.05), (3.05, -6.55, 1.09), "ObsStone")
    g.sign((3.01, -8.0, 0.55), "x", 0.75, 0.75, "crest")
    g.abox((3.0, -9.4, 0.04), (3.03, -6.6, 0.07), "ObsLightGold")
    # lighting: oval halo over the car, linear strips across the ceiling, gold coves at the floor
    zc = H - 0.02
    ring(g, *TT, H - 0.75, H - 0.70, 4.6, 4.9, "ObsLightWhite", seg=96, rx=1.0, ry=1.25, top=False, outer=True, inner=True)
    a = np.linspace(0, 2 * math.pi, 97)
    for t0, t1 in zip(a[:-1], a[1:]):   # underside of the halo (the lit face)
        P = lambda r, t: (TT[0] + r * math.cos(t), TT[1] + 1.25 * r * math.sin(t), H - 0.75)  # noqa: E731
        g.quad(P(4.9, t0), P(4.6, t0), P(4.6, t1), P(4.9, t1), "ObsLightWhite")
    for k in range(4):   # halo hangers
        t = math.pi / 4 + k * math.pi / 2
        x, y = TT[0] + 4.75 * math.cos(t), TT[1] + 1.25 * 4.75 * math.sin(t)
        s.abox((x - 0.01, y - 0.01, H - 0.70), (x + 0.01, y + 0.01, H), "ObsGold")
    for y in (-9.5, -8.0, 8.0, 9.5):
        g.quad((0.6, y - 0.06, zc), (D - 0.6, y - 0.06, zc), (D - 0.6, y + 0.06, zc), (0.6, y + 0.06, zc), "ObsLightWhite")
    for x in (1.0, D - 1.0):
        g.quad((x - 0.06, -6.0, zc), (x - 0.06, 6.0, zc), (x + 0.06, 6.0, zc), (x + 0.06, -6.0, zc), "ObsLightWhite")
    for (x0, y0, x1, y1) in ((0.02, -hw + 0.02, D, -hw + 0.06), (0.02, hw - 0.06, D, hw - 0.02), (0.02, -hw, 0.06, hw)):
        g.abox((x0, y0, 0.025), (x1, y1, 0.06), "ObsLightGold")
    # glow faces: flip the ceiling quads so they face down (they were wound for +Z)
    return s, g


def turntable():
    t = USoup()
    disc(t, 0, 0, TT_TOP, TT_R, "ObsFloor", seg=96)
    ring(t, 0, 0, 0.02, TT_TOP, TT_R, TT_R, "ObsGloss", seg=96, top=False)
    ring(t, 0, 0, TT_TOP, TT_TOP + 0.003, TT_R - 0.16, TT_R - 0.10, "ObsGold", seg=96, outer=False)
    return t


def fix_down(soup, mats=("ObsLightWhite",), z_min=2.0):
    """Light faces up in the ceiling must face down: flip any +Z-facing face above z_min of those materials."""
    for i, (f, m) in enumerate(zip(soup.f, soup.m)):
        if m not in mats:
            continue
        a, b, c = (np.array(soup.v[j]) for j in f)
        if min(a[2], b[2], c[2]) > z_min and np.cross(b - a, c - a)[2] > 0:
            soup.f[i] = (f[0], f[2], f[1])


def render_car_shots(tmp):
    """Hero renders of the car for the LED wall and the banners (Cycles)."""
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(OUT / "SM_Obsidian_V8.fbx"))
    import build_obsidian_car as bc  # noqa: E402
    bu.look(bc.LOOK)
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    fl = bpy.context.active_object
    fl.data.materials.append(bpy.data.materials.new("Floor"))
    bu.look({"Floor": dict(color=(0.003, 0.003, 0.004), rough=0.6, spec=0.0)})
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 40
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)
    bu.light("AREA", "top", (0, 0, 5.0), 1400, size=6, color=(1.0, 0.95, 0.88))
    bu.light("AREA", "rimL", (-1.0, 6.0, 1.2), 1600, size=8, rot=(math.radians(-80), 0, 0), color=(1.0, 0.78, 0.45))
    bu.light("AREA", "rimR", (1.0, -6.0, 1.2), 1200, size=8, rot=(math.radians(80), 0, 0), color=(0.75, 0.85, 1.0))
    bu.light("AREA", "back", (-7.0, 0.0, 2.0), 900, size=5, rot=(0, math.radians(-75), 0), color=(1.0, 0.8, 0.5))
    shots = {}
    for name, (eye, tgt, lens, res) in {"hero": ((5.4, -4.3, 1.15), (0, 0, 0.45), 42, (2000, 1000)),
                                        "side": ((0.0, -8.0, 0.75), (0, 0, 0.5), 45, (1600, 700))}.items():
        sc.camera = bu.camera(name, eye, tgt, lens)
        sc.render.resolution_x, sc.render.resolution_y = res
        sc.render.filepath = str(tmp / f"obsidian_{name}.png")
        bpy.ops.render.render(write_still=True)
        shots[name] = sc.render.filepath
    return shots


def manifest_sites():
    out = []
    for s in SITES:
        t = math.radians(s["theta"])
        o = [s["back_r"] * math.cos(t), s["back_r"] * math.sin(t), s["floor_z"]]
        yaw = s["theta"]
        c, sn = math.cos(t), math.sin(t)
        to_v = lambda x, y, z: [round(o[0] + x * c - y * sn, 3), round(o[1] + x * sn + y * c, 3), round(o[2] + z, 3)]  # noqa
        H = s["H"]
        lights = {"spots": [to_v(TT[0] + dx, dy, H - 0.4) for dx, dy in ((-2.8, -2.6), (-2.8, 2.6), (2.8, -2.6),
                                                                        (2.8, 2.6), (0.0, -3.4), (0.0, 3.4))],
                  "target": to_v(TT[0], TT[1], 0.6), "rect": to_v(TT[0], TT[1], H - 0.8),
                  "fills": [to_v(x, y, H - 1.2) for x, y in ((2.5, -6.5), (2.5, 6.5), (9.5, -6.5), (9.5, 6.5))]}
        out.append({**{k: s[k] for k in ("id", "name", "level")}, "origin_m": [round(v, 3) for v in o],
                    "yaw_deg": yaw, "size_m": [D, W, H], "turntable_m": to_v(TT[0], TT[1], 0.0),
                    "car_m": to_v(TT[0], TT[1], TT_TOP), "rpm": 0.75, "lights": lights})
    return out


def main():
    import bpy  # type: ignore
    from PIL import Image
    ap = argparse.ArgumentParser()
    ap.add_argument("--blueprint", default="", help="Rob's Obsidian V8 blueprint sheet (png), for the backlit display "
                    "when there are no reveal renders")
    ap.add_argument("--reveal-dir", default="", help="folder with the 3D model's studio renders "
                    "(obsidian_v8_reveal_front/side/rear/tail.png from build_obsidian_reveal.py): they go on the LED "
                    "wall, the backlit display and the banners in place of the earlier car pictures")
    ap.add_argument("--atlas-only", action="store_true", help="write T_Obsidian_Signs.png and stop")
    ap.add_argument("--tmp", default="/tmp/obsidian_build")
    ap.add_argument("--preview", default="")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    tmp = pathlib.Path(a.tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if not (OUT / "SM_Obsidian_V8.fbx").exists():
        raise SystemExit("run build_obsidian_car.py first")
    if a.reveal_dir:
        R = {k: Image.open(pathlib.Path(a.reveal_dir) / f"obsidian_v8_reveal_{k}.png") for k in ("front", "side", "rear", "tail")}
        A = art.atlas(R["front"], R["side"], board=art.reveal_board(R["side"], R["rear"], R["tail"]), studio=True)
    else:
        if not a.blueprint:
            raise SystemExit("give --reveal-dir or --blueprint")
        shots = render_car_shots(tmp)
        A = art.atlas(Image.open(shots["hero"]), Image.open(shots["side"]))
        bp = Image.open(a.blueprint).convert("RGB")
        x0, y0, x1, y1 = art.REGIONS["blueprint"]
        A.paste(bp.resize((x1 - x0, y1 - y0), Image.LANCZOS), (x0, y0))
    A.save(OUT / "T_Obsidian_Signs.png", optimize=True)
    print(f"T_Obsidian_Signs.png: 4096 x 4096 ({(OUT / 'T_Obsidian_Signs.png').stat().st_size / 1e6:.1f} MB)")
    if a.atlas_only:
        return

    man = {"frame": "showroom local: origin mid back wall on the floor, +X out through the storefront (m)",
           "atlas": "T_Obsidian_Signs.png", "regions": art.REGIONS, "parts": []}
    heights = sorted({s["H"] for s in SITES})
    for H in heights:
        shell, glow = showroom(H)
        fix_down(glow)
        sfx = f"_H{int(round(H * 10))}"
        for name, soup, mesh_collision in ((f"SM_Obsidian_Showroom{sfx}", shell, True),
                                           (f"SM_Obsidian_ShowroomGlow{sfx}", glow, False)):
            bpy.ops.wm.read_factory_settings(use_empty=True)
            ob = bu.to_object(name, soup, merge=0.0)
            bu.export(ob, OUT / f"{name}.fbx")
            man["parts"].append({"file": f"{name}.fbx", "H": H, "solid": mesh_collision, "tris": bu.tris(ob),
                                 "slots": [m.name for m in ob.data.materials]})
            print(f"{name}: {bu.tris(ob):,} triangles, slots {[m.name for m in ob.data.materials]}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = bu.to_object("SM_Obsidian_Turntable", turntable(), merge=0.0)
    bu.smooth(ob, 30)
    bu.export(ob, OUT / "SM_Obsidian_Turntable.fbx")
    man["parts"].append({"file": "SM_Obsidian_Turntable.fbx", "solid": True, "tris": bu.tris(ob),
                         "slots": [m.name for m in ob.data.materials]})
    man["parts"].append({"file": "SM_Obsidian_V8.fbx", "solid": True, "frame": "car: X forward, origin on the ground "
                         "at the middle of the wheelbase"})
    sites = manifest_sites()
    (OUT / "obsidian_manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps({
        "sponsor": "Obsidian", "venue_name": "Obsidian Stadium",
        "note": "Obsidian is the stadium's naming sponsor (Rob's car brand). Positions in venue model metres.",
        "car": {"name": "Obsidian V8 Founder Edition", "launch": 2028, "specs": dict(art.SPECS),
                "palette": {"body": "carbon black", "accent": "Obsidian gold, satin bronze",
                            "interior": "jet black / saddle tan"},
                "size_m": [car.L, car.WIDTH, car.HEIGHT], "wheelbase_m": car.WB},
        "showrooms": sites}, indent=1) + "\n")
    print(f"{len(sites)} showrooms: " + ", ".join(s["id"] for s in sites))
    if a.preview:
        preview(a.preview, heights[-1])


def preview(path, H):
    """Cycles check render of one showroom with the car on the turntable."""
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sfx = f"_H{int(round(H * 10))}"
    for f in (f"SM_Obsidian_Showroom{sfx}", f"SM_Obsidian_ShowroomGlow{sfx}", "SM_Obsidian_Turntable", "SM_Obsidian_V8"):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(OUT / f"{f}.fbx"))
        o = next(iter(set(bpy.data.objects) - before))
        if f == "SM_Obsidian_Turntable":
            o.location = (TT[0], TT[1], 0)
        if f == "SM_Obsidian_V8":
            o.location = (TT[0], TT[1], TT_TOP)
            o.rotation_euler = (0, 0, math.radians(-35))
    import build_obsidian_car as bc  # noqa: E402
    tex = str(OUT / "T_Obsidian_Signs.png")
    bu.look({**bc.LOOK,
             "ObsFloor": dict(color=(0.008, 0.008, 0.009), rough=0.06, metal=0.2),
             "ObsWall": dict(color=(0.02, 0.02, 0.022), rough=0.7),
             "ObsGloss": dict(color=(0.01, 0.01, 0.011), rough=0.15),
             "ObsGold": dict(color=(0.78, 0.58, 0.30), rough=0.25, metal=1.0),
             "ObsStone": dict(color=(0.75, 0.73, 0.70), rough=0.2),
             "ObsRope": dict(color=(0.03, 0.02, 0.015), rough=0.9),
             "ObsGlass": dict(color=(0.6, 0.65, 0.7), rough=0.02, alpha=0.12),
             "ObsLightWhite": dict(color=(1, 1, 1), emit=18.0, emit_color=(1.0, 0.96, 0.9)),
             "ObsLightGold": dict(color=(1, 0.75, 0.4), emit=14.0),
             "ObsScreen": dict(color=(1, 1, 1), emit=2.2, image=tex, emit_image=True)})
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 40
    sc.render.resolution_x, sc.render.resolution_y = 1600, 900
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.05
    for k, (dx, dy) in enumerate(((-2.8, -2.6), (-2.8, 2.6), (2.8, -2.6), (2.8, 2.6))):
        L = bu.light("SPOT", f"s{k}", (TT[0] + dx, TT[1] + dy, H - 0.4), 1800, spot=40, color=(1.0, 0.95, 0.88))
        import mathutils  # type: ignore
        d = mathutils.Vector((TT[0], TT[1], 0.6)) - mathutils.Vector(L.location)
        L.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    bu.light("AREA", "fill", (TT[0], 0, H - 0.9), 900, size=6)
    for k, (eye, tgt) in enumerate((((D + 9.0, -6.0, 1.8), (5.0, 0.0, 1.6)), ((D - 1.0, 6.5, 1.7), (3.0, -2.0, 1.4)),
                                    ((D - 0.5, -6.0, 1.6), (4.0, 5.0, 2.2)))):
        sc.camera = bu.camera(f"c{k}", eye, tgt, 20)
        sc.render.filepath = path.replace(".png", f"_{k}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
