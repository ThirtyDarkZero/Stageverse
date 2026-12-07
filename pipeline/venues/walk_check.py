"""Walk the stadium offline, the way the player does in Play, and report where they get stuck or fall.

The player in the game is a capsule 0.6 m across and 1.92 m tall that climbs steps of up to 0.45 m, and every solid
part of the building uses its own triangles as collision (unreal/Scripts/make_walkable.py). This puts the same solid
parts together from the files the build imports (the stadium model with its cut copies, the suites and their
furniture, the stair towers, backstage, the concourse fit-out, the stage and floor hardware), then floods the
building on a grid with that body:

  - a step to the next cell is a walk when the floor there is within one step up or down and the body fits;
  - a floor further down is a drop (the player walks off the edge and lands there);
  - no floor below at all is a fall into nothing.

It reports
  - falls into nothing, and the drops of 1.5 m or more, grouped by place (where a rail or a floor is missing);
  - traps: places a drop lands in with no way back to any start;
  - floors that are looks only: the concourse finishes have no collision of their own, so wherever one has no solid
    slab right under it the player sinks through what looks like floor;
  - the starts that are cut off from the rest (a start is a place the build puts people: the floor, the dressing
    room, every suite, the tower doors, the concourse);
  - with --suites, every suite walked on its own: corridor, suite door, aisle, glass door, balcony and the rail gap
    down to its seats must all join up.

The bowl's aisle stairs, stair flights, rails and back walls are built in Unreal by sv_walk.py; this runs that same
script here on the same triangles (a stand-in takes Unreal's place), so the walk has them too. The stage's decks,
lift, LED columns and towers come from the stage kit, as boxes, the way build_stage_kit.py places them.

With --guards it writes what the game needs to make the building safe: one invisible, solid part with a wall along
every edge that drops into a place with no way back, and floor under the looks-only finishes that had none
(unreal/SourceArt/Venues/Stadium_Main/Walk/SM_Walk_Guards.fbx; make_walkable.py places it).

What it leaves out: the bowl's seats, the floor chairs, the elevator cabs and their doors (they move). Jumping is not
modelled.

    bpyenv/bin/python -I pipeline/venues/walk_check.py [--suites] [--guards] [--cell 0.3] [--maps <dir>]
                                     [--out <report.json>] [--cache <dir>] [--box x0 y0 x1 y1] [--accept x y z ...]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from collections import defaultdict, deque
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "unreal/SourceArt"
VENUE = SRC / "Venues/Stadium_Main"
CONTENT = REPO / "content/venues/stadium_main"
sys.path.insert(0, str(REPO / "pipeline/production"))

RADIUS, HEIGHT, STEP = 0.30, 1.92, 0.45          # the player's body (sv_player.BODY) and Unreal's step height
WALK_NZ = math.cos(math.radians(44.0))            # Unreal's steepest walkable floor
FALL_MAX = 120.0                                  # m: no floor within this = nothing below
LEDGE = 1.5                                       # m: drops of this or more are reported
# the parts make_walkable.py leaves non-solid, or that this check does not place
SKIP_SHELL = ("Canopy", "CanopyBody", "CanopyFrame", "CanopyGlass", "CenterBoard", "FieldMarkings", "Seats")
LOOKS_ONLY = ("SM_CC_L6_Floor", "SM_CC_L300_Decks")                     # build_concourse.NO_COLLISION floors
CC_NO_COLLISION = ("SM_CC_L6_Floor", "SM_CC_L6_Wall", "SM_CC_L6_Ceiling", "SM_CC_L6_Columns", "SM_CC_L6_LED", "SM_CC_L300_Decks")
FLOOR_PARTS = ("SM_Prod_Deck", "SM_Prod_Steel", "SM_Prod_Barricade", "SM_Prod_FOH", "SM_Prod_CamRiser", "SM_Prod_ADA")
SUBFLOOR = 0.15                                   # build_stage_kit.py --floor: the slab laid over the pitch
SITE = (-230.0, -200.0, 230.0, 200.0)             # the stadium and its plaza (the landscape runs on for 1.4 km)
GUARD_UP, GUARD_DOWN = 2.6, 0.5                   # an invisible guard wall: this far above and below the edge it guards
KIT = REPO / "content/stages/stadium/stadium_horizon.json"   # the stage the stadium is built with
GUARDS = VENUE / "Walk/SM_Walk_Guards.fbx"
GUARD_DATA = CONTENT / "walk_guards.json"


# ---------------- the building's solid triangles ----------------
def read_fbx(bpy, path):
    """Every triangle of an FBX in its own world frame: vertices [n, 3] (m), triangles [m, 3]."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(path))
    V, T, n0 = [], [], 0
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        me = ob.data
        me.calc_loop_triangles()
        v = np.empty(len(me.vertices) * 3, np.float64)
        me.vertices.foreach_get("co", v)
        t = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", t)
        mw = np.array(ob.matrix_world)
        V.append(v.reshape(-1, 3) @ mw[:3, :3].T + mw[:3, 3])
        T.append(t.reshape(-1, 3) + n0)
        n0 += len(me.vertices)
    if not V:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int32)
    return np.concatenate(V), np.concatenate(T)


def placed(v, pos, yaw_deg):
    a = math.radians(yaw_deg)
    R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    return v @ R.T + np.asarray(pos, float)


class Scene:
    def __init__(self):
        self.V, self.T, self.n = [], [], 0
        self.ghostV, self.ghostT, self.gn = [], [], 0
        self.parts = []

    def add(self, name, v, t, ghost=False):
        if not len(t):
            return
        if ghost:
            self.ghostV.append(v)
            self.ghostT.append(t + self.gn)
            self.gn += len(v)
        else:
            self.V.append(v)
            self.T.append(t + self.n)
            self.n += len(v)
        self.parts.append((name, int(len(t)), bool(ghost)))

    def arrays(self):
        g = (np.concatenate(self.ghostV), np.concatenate(self.ghostT)) if self.ghostV else (np.zeros((0, 3)), np.zeros((0, 3), np.int32))
        return np.concatenate(self.V), np.concatenate(self.T), g[0], g[1]

    def owners(self):
        """Which part each solid triangle belongs to: (names, first triangle of each)."""
        solid = [(n, c) for n, c, ghost in self.parts if not ghost]
        return np.array([n for n, _ in solid]), np.cumsum([0] + [c for _, c in solid])[:-1]


def build_scene(bpy, log=print):
    sc = Scene()
    mesh = {}

    def fbx(path):
        if path not in mesh:
            mesh[path] = read_fbx(bpy, path)
        return mesh[path]

    # the stadium model, with the copies the suites and the towers cut doors and wells through
    circ = json.load(open(CONTENT / "circulation.json")) if (CONTENT / "circulation.json").exists() else {}
    swaps = {"SM_Stadium_Main_Bowl": VENUE / "Suites/SM_Stadium_Main_Bowl_Suites.fbx"}
    for sw in circ.get("swaps", []):
        swaps[sw["replaces"]] = VENUE / "Circulation" / sw["file"]
    for f in sorted(VENUE.glob("SM_Stadium_Main_*.fbx")):
        part = f.stem[len("SM_Stadium_Main_"):]
        if part in SKIP_SHELL:
            continue
        src = swaps.get(f.stem, f)
        sc.add(src.stem, *fbx(src if src.exists() else f))
    floor_z = float(fbx(VENUE / "SM_Stadium_Main_Field.fbx")[0][:, 2].max()) + SUBFLOOR
    v = fbx(VENUE / "SM_Stadium_Main_FieldSurround.fbx")[0]
    lo, hi = v.min(0), v.max(0)
    box = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]]])
    sc.add("Floor_ConcreteSubfloor", np.c_[box, np.full(4, floor_z)], np.array([[0, 1, 2], [0, 2, 3]], np.int32))
    # the suites and their furniture
    sdir = VENUE / "Suites"
    for f in sorted(sdir.glob("SM_Suite_Shell_L*.fbx")):
        sc.add(f.stem, *fbx(f))
    suites = json.load(open(CONTENT / "suites.json"))["suites"] if (CONTENT / "suites.json").exists() else []
    for s in suites:
        for p in s["furniture"]:
            v, t = fbx(sdir / f"{p['mesh']}.fbx")
            sc.add(p["mesh"], placed(v, p["pos_m"], p["yaw_deg"]), t)
    # stair towers and backstage
    for name in ("SM_Circ_Towers", "SM_Circ_Backstage"):
        f = VENUE / "Circulation" / f"{name}.fbx"
        if f.exists():
            sc.add(name, *fbx(f))
    # the concourse: its ring finishes are looks only (the building's own slab is what the player stands on)
    cdir = SRC / "Concourse"
    if (cdir / "concourse_manifest.json").exists():
        man = json.load(open(cdir / "concourse_manifest.json"))
        for p in man["parts"]:
            name = Path(p["file"]).stem
            if p.get("frame") == "venue" and name in LOOKS_ONLY:
                sc.add(name, *fbx(cdir / p["file"]), ghost=True)
        for p in man["placements"]:
            if p.get("solid", True) and p["mesh"] not in CC_NO_COLLISION:
                v, t = fbx(cdir / f"{p['mesh']}.fbx")
                sc.add(p["mesh"], placed(v, p["pos_m"], p["yaw_deg"]), t)
    # the stage, steel and floor hardware stand on the sub-floor
    pdir = SRC / "Production/stadium_horizon"
    for name in FLOOR_PARTS:
        f = pdir / f"{name}.fbx"
        if f.exists():
            v, t = fbx(f)
            sc.add(name, v + np.array([0, 0, floor_z]), t)
    # the stage itself: the kit's decks, lifts, LED columns and towers are solid boxes in the game (build_stage_kit.py)
    if KIT.exists():
        for e in json.load(open(KIT))["elements"]:
            if e["kind"] in ("deck", "lift", "turntable"):
                z0, z1 = floor_z, floor_z + max(e["z"], 0.1)
            else:
                z0, z1 = floor_z + e["z"], floor_z + e["z"] + (e["h"] if e.get("h", 0) > 0 else 0.1)
            if e["shape"] == "rect":
                ring = [(e["x"] + sx * e["w"] / 2, e["y"] + sy * e["d"] / 2) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            elif e["shape"] == "disc":
                ring = [(e["x"] + e["r"] * math.cos(t), e["y"] + e["r"] * math.sin(t)) for t in np.linspace(0, 2 * np.pi, 32, endpoint=False)]
            else:
                continue
            n = len(ring)
            v = np.array([(x, y, z) for z in (z0, z1) for x, y in ring] + [(e["x"], e["y"], z0), (e["x"], e["y"], z1)])
            t = []
            for i in range(n):
                j = (i + 1) % n
                t += [(i, j, n + j), (i, n + j, n + i), (2 * n, j, i), (2 * n + 1, n + i, n + j)]
            sc.add(f"Kit_{e['id']}", v, np.array(t, np.int32))
    count = defaultdict(lambda: [0, 0])
    for name, n, ghost in sc.parts:
        count[name][0] += 1
        count[name][1] += n
    log(f"scene: {sum(n for _, n, g in sc.parts if not g):,} solid triangles in {len(sc.parts)} placed parts; "
        f"floor top z {floor_z:.2f}")
    return sc, floor_z


def scene_arrays(cache, log=print, owners=False):
    """(V, T, ghost V, ghost T, floor z), from the cache when no source file is newer than it. With owners, also the
    part names and each part's first triangle (to name what is in the way)."""
    srcs = [p for d in (VENUE, SRC / "Concourse", SRC / "Production/stadium_horizon") for p in d.rglob("*.fbx")
            if "Seats" not in p.name and p != GUARDS] + [p for p in CONTENT.glob("*.json") if p != GUARD_DATA] + [KIT, Path(__file__)]
    newest = max(p.stat().st_mtime for p in srcs)
    f = Path(cache) / "walk_scene.npz" if cache else None
    if f and f.exists() and f.stat().st_mtime > newest:
        z = np.load(f)
        log(f"scene: from {f}")
        return (z["V"], z["T"], z["GV"], z["GT"], float(z["floor_z"])) + ((z["names"], z["first"]) if owners else ())
    import bpy  # type: ignore
    sc, floor_z = build_scene(bpy, log)
    V, T, GV, GT = sc.arrays()
    names, first = sc.owners()
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        np.savez(f, V=V, T=T, GV=GV, GT=GT, floor_z=floor_z, names=names, first=first)
    return (V, T, GV, GT, floor_z) + ((names, first) if owners else ())


# ---------------- the walk ----------------
class Walker:
    def __init__(self, V, T, cell, box=None):
        import bpy  # type: ignore  # noqa: F401  (mathutils comes with it)
        from mathutils import Vector  # type: ignore
        from mathutils.bvhtree import BVHTree  # type: ignore
        self.Vector = Vector
        if box is not None:  # only the triangles near the box: a quick look at one place
            x0, y0, x1, y1 = box
            tv = V[T]
            keep = ((tv[:, :, 0].max(1) > x0 - 3) & (tv[:, :, 0].min(1) < x1 + 3) & (tv[:, :, 1].max(1) > y0 - 3)
                    & (tv[:, :, 1].min(1) < y1 + 3))
            T = T[keep]
        self.bvh = BVHTree.FromPolygons(V.tolist(), T.tolist(), all_triangles=True, epsilon=0.0)
        self.cell = cell
        self.box = box
        self.down = Vector((0.0, 0.0, -1.0))
        self.layers = defaultdict(list)       # (ix, iy) -> [state id]
        self.z = []                           # state id -> floor z
        self.ij = []                          # state id -> (ix, iy)
        self.parent = []                      # union-find over walks
        self.drops = []                       # (from state, to state, height)
        self.voids = []                       # (from state, dx, dy)
        self.steep = 0
        self.under = 0                        # standing places whose floor faces down (needs two-sided collision)

    # -- the body
    def floor(self, x, y, z):
        """The floor a body coming from feet height z finds at (x, y): (z, walkable) or None when nothing is below.
        'blocked' when what is there stands more than a step above z."""
        loc, nrm, _i, _d = self.bvh.ray_cast(self.Vector((x, y, z + 0.9)), self.down, FALL_MAX)
        if loc is None:
            return None
        if loc.z > z + STEP:
            return "blocked"
        self.facing_down = nrm.z < 0
        return loc.z, abs(nrm.z) >= WALK_NZ

    def fits(self, x, y, z):
        """The body stands at (x, y) on a floor at z without touching anything above step height."""
        r = RADIUS - 0.02
        for h in (STEP + RADIUS, 1.2, HEIGHT - RADIUS):
            if self.bvh.find_nearest(self.Vector((x, y, z + h)), r)[0] is not None:
                return False
        return True

    # -- states
    def find(self, i):
        p = self.parent
        while p[i] != i:
            p[i] = p[p[i]]
            i = p[i]
        return i

    def state(self, ij, z):
        for s in self.layers[ij]:
            if abs(self.z[s] - z) < 0.3:
                return s, False
        s = len(self.z)
        self.z.append(z)
        self.ij.append(ij)
        self.parent.append(s)
        self.layers[ij].append(s)
        return s, True

    def xy(self, ij):
        return ij[0] * self.cell, ij[1] * self.cell

    def seed(self, x, y, z):
        """A start: the cell nearest (x, y) where the body stands on a floor within a step of z. None if it cannot."""
        c = self.cell
        i0, j0 = round(x / c), round(y / c)
        for di, dj in sorted(((a, b) for a in range(-3, 4) for b in range(-3, 4)), key=lambda q: q[0] ** 2 + q[1] ** 2):
            ij = (i0 + di, j0 + dj)
            px, py = self.xy(ij)
            f = self.floor(px, py, z + 0.3)
            if f is None or f == "blocked" or abs(f[0] - z) > 0.8 or not self.fits(px, py, f[0]):
                continue
            return self.state(ij, f[0])
        return None

    def flood(self, starts, log=print, every=400000):
        q = deque(starts)
        c, box = self.cell, self.box
        t0, done = time.time(), 0
        while q:
            s = q.popleft()
            done += 1
            if done % every == 0:
                log(f"  {done:,} places walked, {len(q):,} waiting, {time.time() - t0:.0f} s")
            (i, j), z = self.ij[s], self.z[s]
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ij = (i + di, j + dj)
                x, y = ij[0] * c, ij[1] * c
                if box and not (box[0] <= x <= box[2] and box[1] <= y <= box[3]):
                    continue
                f = self.floor(x, y, z)
                if f == "blocked":
                    continue
                if f is None:
                    # over the edge with nothing below: only if the body can get out there at all
                    if self.fits(x, y, z):
                        self.voids.append((s, di, dj))
                    continue
                fz, ok = f
                if fz >= z - STEP:                       # a walk, both ways
                    if not ok:
                        self.steep += 1
                        continue
                    if not self.fits(x, y, fz):
                        continue
                    under = self.facing_down
                    n, new = self.state(ij, fz)
                    a, b = self.find(s), self.find(n)
                    if a != b:
                        self.parent[b] = a
                    if new:
                        self.under += under
                        q.append(n)
                else:                                    # walks off an edge and lands lower down
                    if not self.fits(x, y, z) or not self.fits(x, y, fz):
                        continue
                    n, new = self.state(ij, fz)
                    self.drops.append((s, n, z - fz))
                    if new:
                        q.append(n)
        log(f"  {len(self.z):,} places a player can stand, {time.time() - t0:.0f} s")


def clusters(points, size=6.0):
    """Group (x, y, z, value) points on a coarse grid: [(x, y, z, n, min value, max value)] largest first."""
    g = defaultdict(list)
    for p in points:
        g[(int(p[0] // size), int(p[1] // size), int(p[2] // 3.0))].append(p)
    out = []
    for ps in g.values():
        a = np.array(ps)
        out.append((float(a[:, 0].mean()), float(a[:, 1].mean()), float(a[:, 2].mean()), len(ps), float(a[:, 3].min()),
                    float(a[:, 3].max())))
    return sorted(out, key=lambda r: -r[3])


def looks_only_floors(w, GV, GT, cell=0.5):
    """Places where a looks-only floor finish has no solid floor within 0.4 m under it: (x, y, z, gap)."""
    from mathutils.bvhtree import BVHTree  # type: ignore
    if not len(GT):
        return []
    g = BVHTree.FromPolygons(GV.tolist(), GT.tolist(), all_triangles=True, epsilon=0.0)
    lo, hi = GV.min(0), GV.max(0)
    out = []
    for x in np.arange(lo[0], hi[0], cell):
        for y in np.arange(lo[1], hi[1], cell):
            z = hi[2] + 1.0
            while True:
                loc, nrm, _i, _d = g.ray_cast(w.Vector((x, y, z)), w.down, 200.0)
                if loc is None:
                    break
                if nrm.z > 0.7:
                    s = w.bvh.ray_cast(w.Vector((x, y, loc.z + 0.5)), w.down, FALL_MAX)[0]
                    gap = (loc.z - s.z) if s is not None else FALL_MAX
                    if gap > 0.4:
                        out.append((float(x), float(y), float(loc.z), float(gap)))
                z = loc.z - 0.05
    return out


# ---------------- the bowl's stairs ----------------
def bowl_stairs(cache, log=print):
    """The aisle stairs, stair flights, rails and back walls the game adds in the bowl (unreal/Scripts/sv_walk.py,
    run here on the same triangles with a stand-in for Unreal): (vertices, triangles) of its solid blocks."""
    import types
    V, T, _gv, _gt, floor_z, names, first = scene_arrays(cache, log=lambda m: None, owners=True)
    f = Path(cache) / "walk_bowl.npz" if cache else None
    scene = Path(cache) / "walk_scene.npz" if cache else None
    script = REPO / "unreal/Scripts/sv_walk.py"
    if f and f.exists() and scene.exists() and f.stat().st_mtime > max(scene.stat().st_mtime, script.stat().st_mtime):
        z = np.load(f)
        return z["V"], z["T"]

    class Vec:
        def __init__(s, x=0.0, y=0.0, z=0.0):
            s.x, s.y, s.z = x, y, z

    class Rot:
        def __init__(s, roll=0.0, pitch=0.0, yaw=0.0):
            s.roll, s.pitch, s.yaw = roll, pitch, yaw

    class Xf:
        def __init__(s, loc, rot, scale):
            s.loc, s.rot, s.scale = loc, rot, scale

    class Any:
        def __getattr__(s, n):
            return Any()

        def __call__(s, *a, **k):
            return Any()

    class Sub:
        def get_all_level_actors(s):
            return []

        def spawn_actor_from_class(s, *a):
            return Any()

    u = types.ModuleType("unreal")
    u.Vector, u.Rotator, u.Transform = Vec, Rot, Xf
    u.get_editor_subsystem = lambda c: Sub()
    u.EditorActorSubsystem = object
    u.EditorAssetLibrary = Any()
    u.EditorAssetLibrary.does_asset_exist = lambda path: False
    u.StaticMeshActor = object
    u.ComponentMobility = Any()
    had = sys.modules.get("unreal")
    sys.modules["unreal"] = u
    sys.path.insert(0, str(REPO / "unreal/Scripts"))
    try:
        import sv_walk  # type: ignore
        keep = []
        ends = list(first[1:]) + [len(T)]
        for name, a, b in zip(names, first, ends):
            n = str(name).replace("SM_Stadium_Main_", "")
            if n in sv_walk.VENUE_SURFACES or n.startswith(sv_walk.BUILT_SURFACES) or n.endswith("_Circ") or n == "Floor_ConcreteSubfloor":
                keep.append(np.arange(a, b))
        tri = V[T[np.concatenate(keep)]] * np.array([100.0, -100.0, 100.0])
        tl = [tuple(map(tuple, t)) for t in tri.tolist()]
        sv_walk.venue_triangles = lambda sub, origin: tl
        sv_walk.block_mesh = lambda h: None
        got = {}

        class Comp:
            def __init__(s, name):
                s.name = name
                got[name] = []

            def add_instances(s, xf, w):
                got[s.name] += xf

            def __getattr__(s, n):
                return lambda *a, **k: None

        bm = json.load(open(SRC / "Production/stadium_horizon/bowl_manifest.json"))
        st = sv_walk.build(Any(), None, Vec(0, 0, 0), str(VENUE / "seats.json"), bm["seat"]["tread_below_seat_m"] * 100.0,
                           "X", lambda a, label: Comp(label))
    finally:
        if had is None:
            sys.modules.pop("unreal", None)
        else:
            sys.modules["unreal"] = had
    corners = np.array([[sx, sy, sz] for sz in (-0.5, 0.5) for sy in (-0.5, 0.5) for sx in (-0.5, 0.5)])
    quads = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]])
    tris = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    BV, BT, n = [], [], 0
    for label in ("Aisles", "Flights", "Rails"):                       # the treads are looks only
        for x in got.get(label, []):
            yaw = math.radians(-x.rot.yaw)
            c, s_ = math.cos(yaw), math.sin(yaw)
            q = corners * np.array([x.scale.x, x.scale.y, x.scale.z])
            BV.append(np.c_[x.loc.x / 100.0 + q[:, 0] * c - q[:, 1] * s_, -x.loc.y / 100.0 + q[:, 0] * s_ + q[:, 1] * c,
                            x.loc.z / 100.0 + q[:, 2]])
            BT.append(tris + n)
            n += 8
    BV, BT = np.concatenate(BV), np.concatenate(BT).astype(np.int32)
    log("bowl stairs (as the game builds them): " + ", ".join(f"{k} {v:,}" for k, v in sorted(st.items())
                                                             if k.startswith(("aisle blocks", "flight", "top", "front entries"))))
    if f:
        np.savez(f, V=BV, T=BT)
    return BV, BT


# ---------------- guards ----------------
def guard_mesh(w, edges, fills, fill_cell):
    """Invisible walls along the edges (state, di, dj) a player must not walk off, and floor under the finishes that
    had none: (vertices, triangles, metres of wall, m2 of floor). A wall stands where the body's middle would be one
    cell on, so the body still reaches the last place it can stand."""
    c = w.cell
    runs = defaultdict(list)                    # (axis, plane, side) -> [(along, z)]
    for s, di, dj in edges:
        x, y = w.xy(w.ij[s])
        if di:
            runs[(0, round(x + di * c, 3))].append((y, w.z[s]))
        else:
            runs[(1, round(y + dj * c, 3))].append((x, w.z[s]))
    V, T, metres = [], [], 0.0

    def wall(axis, plane, a0, a1, z0, z1):
        n = len(V)
        for a, z in ((a0, z0), (a1, z0), (a1, z1), (a0, z1)):
            V.append((plane, a, z) if axis == 0 else (a, plane, z))
        T.extend([(n, n + 1, n + 2), (n, n + 2, n + 3), (n, n + 2, n + 1), (n, n + 3, n + 2)])   # solid from both sides

    for (axis, plane), cells in runs.items():
        cells.sort()
        i = 0
        while i < len(cells):
            j = i
            while j + 1 < len(cells) and cells[j + 1][0] - cells[j][0] < c * 1.01 and abs(cells[j + 1][1] - cells[i][1]) < 0.6:
                j += 1
            zs = [q[1] for q in cells[i:j + 1]]
            wall(axis, plane, cells[i][0] - c / 2 - 0.17, cells[j][0] + c / 2 + 0.17, min(zs) - GUARD_DOWN, max(zs) + GUARD_UP)
            metres += cells[j][0] - cells[i][0] + c
            i = j + 1
    h = fill_cell / 2 + 0.01
    for x, y, z, _gap in fills:
        n = len(V)
        V.extend([(x - h, y - h, z), (x + h, y - h, z), (x + h, y + h, z), (x - h, y + h, z)])
        T.extend([(n, n + 1, n + 2), (n, n + 2, n + 3)])
        T.extend([(n, n + 2, n + 1), (n, n + 3, n + 2)])
    return np.array(V, float).reshape(-1, 3), np.array(T, np.int32).reshape(-1, 3), metres, len(fills) * fill_cell ** 2


def write_guards(V, T, info):
    import bpy  # type: ignore
    import build_floor_assets as bfa
    import build_suite_assets as suites
    if "WalkGuard" not in bfa.M:
        bfa.SLOTS.append("WalkGuard")
        bfa.M["WalkGuard"] = len(bfa.SLOTS) - 1
    m = bfa.Mesh()
    m.add(V, T, "WalkGuard")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob, tris = bfa.to_blender("SM_Walk_Guards", m)
    GUARDS.parent.mkdir(parents=True, exist_ok=True)
    suites.bfa_export(ob, GUARDS)
    info = {"note": "Invisible, solid: guard walls along every edge a player could walk off into a place with no way "
                    "back, and floor under the finishes that had none (pipeline/venues/walk_check.py --guards; "
                    "unreal/Scripts/make_walkable.py places it). Venue metres.",
            "file": "Walk/SM_Walk_Guards.fbx", "tris": int(tris), **info}
    GUARD_DATA.write_text(json.dumps(info, indent=1) + "\n")


# ---------------- starts ----------------
def starts(floor_z):
    """Named places the build puts people: [(name, x, y, z)]."""
    out = [("floor", 35.0, 0.0, floor_z), ("floor front", -40.0, 20.0, floor_z)]
    f = CONTENT / "circulation.json"
    if f.exists():
        circ = json.load(open(f))
        bs = circ.get("backstage")
        if bs:
            out.append(("dressing room", *bs["artist_start"]["at_m"]))
            out.append(("stage mark", *bs["stage_mark"]["at_m"]))
        for t in circ.get("towers", []):
            for key in ("concourse_door_m", "deck_landing_m", "lower_door_m"):
                if t.get(key):
                    out.append((f"tower {t['id']} {key[:-2].replace('_', ' ')}", *t[key]))
    f = SRC / "Concourse/concourse_manifest.json"
    if f.exists():
        for k, p in enumerate(json.load(open(f)).get("people", [])[::25]):
            out.append((f"concourse {k}", p[0], p[1], p[2]))
    return out


def suite_points():
    """Per suite: the places that must join up: [(suite id, {name: (x, y, z)})]."""
    import build_suite_assets as bsa
    seats = json.load(open(VENUE / "seats.json"))
    out = []
    for lv in bsa.bays(seats):
        cuts, z = lv["cuts"], lv["floor_z"]
        for i in range(len(cuts) - 1):
            s0, s1 = float(cuts[i]), float(cuts[i + 1])
            W, sm = s1 - s0, (s0 + s1) / 2
            aisle = sm + W / 2 - 1.59 - bsa.AISLE_W / 2
            back = bsa.GLASS_OUT + bsa.ROOM_D
            pts = {"corridor": bsa.at(lv, sm, back + bsa.CORR_D / 2)[0],
                   "room, by the suite door": bsa.at(lv, s1 - 1.325, back - 1.0)[0],
                   "room, by the glass": bsa.at(lv, aisle, bsa.GLASS_OUT + 1.6)[0],
                   "balcony": bsa.at(lv, aisle, 2.5)[0],
                   "rail gap": bsa.at(lv, s0 + bsa.RAIL_GAP / 2, 0.8)[0]}
            out.append((f"L{lv['level']} bay {i + 1}", {k: (float(p[0]), float(p[1]), z) for k, p in pts.items()}))
    return out


# ---------------- maps ----------------
def draw_maps(w, comp_kind, voids, ledges, ghosts, path):
    from PIL import Image, ImageDraw
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    bands = [(-5, 6, "floor_and_backstage"), (6, 20, "lower_bowl"), (20, 28.4, "200_level_and_suites_4"),
             (28.4, 32.0, "suites_5"), (32.0, 36.5, "main_concourse"), (36.5, 60, "300_level_and_up")]
    ij = np.array(w.ij)
    zs = np.array(w.z)
    i0, j0 = ij.min(0)
    i1, j1 = ij.max(0)
    sc = max(1, int(round(0.25 / w.cell * 2)))                  # pixels per cell
    col = {"home": (190, 190, 190), "reached by a drop": (120, 170, 235), "trap": (235, 60, 200)}
    for lo, hi, name in bands:
        m = (zs >= lo) & (zs < hi)
        if not m.any():
            continue
        im = Image.new("RGB", ((i1 - i0 + 1) * sc, (j1 - j0 + 1) * sc), (16, 16, 20))
        px = im.load()
        for s in np.nonzero(m)[0]:
            c = col[comp_kind[s]]
            x, y = (ij[s, 0] - i0) * sc, (j1 - ij[s, 1]) * sc
            for a in range(sc):
                for b in range(sc):
                    px[x + a, y + b] = c
        d = ImageDraw.Draw(im)

        def dot(p, colour, r):
            if lo <= p[2] < hi:
                x, y = (p[0] / w.cell - i0) * sc, (j1 - p[1] / w.cell) * sc
                d.ellipse([x - r, y - r, x + r, y + r], fill=colour)
        for p in ghosts:
            dot(p, (70, 200, 120), 1)
        for p in ledges:
            dot(p, (255, 170, 30), 1)
        for p in voids:
            dot(p, (255, 40, 40), 2)
        im.save(path / f"walk_{name}.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cell", type=float, default=0.3)
    ap.add_argument("--suites", action="store_true", help="walk every suite on its own and list the ones that do not join up")
    ap.add_argument("--only-suites", action="store_true", help="the suite walk without the walk of the whole building")
    ap.add_argument("--maps", default="", help="folder for a map per level")
    ap.add_argument("--out", default="", help="write the report here as JSON")
    ap.add_argument("--cache", default="", help="folder that keeps the assembled building between runs")
    ap.add_argument("--box", type=float, nargs=4, default=list(SITE), help="walk only inside x0 y0 x1 y1 (metres)")
    ap.add_argument("--guards", action="store_true",
                    help="write the invisible guard walls and floor fills the game needs (SM_Walk_Guards.fbx, walk_guards.json)")
    ap.add_argument("--no-bowl-stairs", action="store_true",
                    help="leave out the aisle stairs, flights and rails the game adds in the bowl (sv_walk.py)")
    ap.add_argument("--accept", type=float, nargs="*", default=[],
                    help="x y z triples: dead ends near these places are left open (reached in the game by stairs this check lacks)")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    V, T, GV, GT, floor_z = scene_arrays(a.cache)
    if not a.no_bowl_stairs:
        BV, BT = bowl_stairs(a.cache)
        V, T = np.concatenate([V, BV]), np.concatenate([T, BT + len(V)])
    report = {"cell_m": a.cell, "floor_z_m": floor_z}
    bad = 0

    if a.suites or a.only_suites:
        fails = []
        pts = suite_points()
        t0 = time.time()
        for name, p in pts:
            xs, ys = [q[0] for q in p.values()], [q[1] for q in p.values()]
            box = (min(xs) - 5.0, min(ys) - 5.0, max(xs) + 5.0, max(ys) + 5.0)
            for cell in (0.15, 0.10):               # a skewed end bay can need the finer grid to find its way through
                w = Walker(V, T, cell, box)
                ids = {k: w.seed(*q) for k, q in p.items()}
                missing = [k for k, v in ids.items() if v is None]
                w.flood([v[0] for v in ids.values() if v is not None], log=lambda m: None)
                groups = defaultdict(list)
                for k, v in ids.items():
                    if v is not None:
                        groups[w.find(v[0])].append(k)
                if not missing and len(groups) == 1:
                    break
            if missing or len(groups) > 1:
                fails.append({"suite": name, "cannot stand at": missing, "separate": sorted(groups.values(), key=len)})
        print(f"suites: {len(pts) - len(fails)} of {len(pts)} walk through from the corridor to the seats "
              f"({time.time() - t0:.0f} s)")
        for f in fails[:12]:
            print("  ", f)
        report["suites"] = {"walked": len(pts), "fail": fails}
        bad += len(fails)
        if a.only_suites:
            if a.out:
                Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
            return 1 if bad else 0

    w = Walker(V, T, a.cell, a.box)
    named, first = [], []
    for name, x, y, z in starts(floor_z):
        if not (a.box[0] <= x <= a.box[2] and a.box[1] <= y <= a.box[3]):
            continue
        s = w.seed(x, y, z)
        named.append((name, s[0] if s else None, (x, y, z)))
        if s and s[1]:
            first.append(s[0])
    lost = [n for n, s, _ in named if s is None]
    print(f"starts: {len(named) - len(lost)} of {len(named)} stand on a floor" + (f"; not these: {lost}" if lost else ""))
    w.flood(first)

    # which parts of the building join up
    root = [w.find(s) for s in range(len(w.z))]
    size = defaultdict(int)
    for r in root:
        size[r] += 1
    home = defaultdict(list)
    for name, s, _ in named:
        if s is not None:
            home[root[s]].append(name)
    # a part reached only by dropping in is a trap unless some chain of drops leads back to a start's part
    out_edges = defaultdict(set)
    for s, n, _h in w.drops:
        if root[s] != root[n]:
            out_edges[root[s]].add(root[n])
    ok = set(home)
    grew = True
    while grew:
        grew = False
        for r, outs in out_edges.items():
            if r not in ok and outs & ok:
                ok.add(r)
                grew = True
    kind = ["home" if r in home else "reached by a drop" if r in ok else "trap" for r in root]
    area = a.cell * a.cell
    print(f"parts that join up by walking: {len(home)} hold a start")
    for r, names in sorted(home.items(), key=lambda kv: -size[kv[0]]):
        zs = [w.z[s] for s in range(len(root)) if root[s] == r][:: max(1, size[r] // 2000)]
        print(f"  {size[r] * area:9,.0f} m2, z {min(zs):6.1f} to {max(zs):6.1f}: {', '.join(names[:8])}"
              + (f" and {len(names) - 8} more" if len(names) > 8 else ""))
    traps = defaultdict(list)
    for s, r in enumerate(root):
        if kind[s] == "trap":
            traps[r].append(s)
    trap_rows = []
    for r, ss in sorted(traps.items(), key=lambda kv: -len(kv[1])):
        x = np.mean([w.ij[s][0] for s in ss]) * a.cell
        y = np.mean([w.ij[s][1] for s in ss]) * a.cell
        z = float(np.mean([w.z[s] for s in ss]))
        trap_rows.append({"at_m": [round(float(x), 1), round(float(y), 1), round(z, 1)], "area_m2": round(len(ss) * area, 1)})
    accept = [a.accept[i:i + 3] for i in range(0, len(a.accept) - 2, 3)]
    into = defaultdict(list)                  # trap root -> [(state, di, dj, height)]
    for s, n, h in w.drops:
        if kind[s] != "trap" and kind[n] == "trap":
            into[root[n]].append((s, w.ij[n][0] - w.ij[s][0], w.ij[n][1] - w.ij[s][1], h))
    open_roots = set()
    for t, (r, ss) in zip(trap_rows, sorted(traps.items(), key=lambda kv: -len(kv[1]))):
        e = into.get(r, [])
        t["ways_in_m"] = round(len(e) * a.cell, 1)
        t["drop_m"] = [round(min(q[3] for q in e), 1), round(max(q[3] for q in e), 1)] if e else None
        t["from_z_m"] = [round(min(w.z[q[0]] for q in e), 1), round(max(w.z[q[0]] for q in e), 1)] if e else None
        zs = [w.z[q] for q in ss]
        t["z_m"] = [round(min(zs), 1), round(max(zs), 1)]
        if any(abs(t["at_m"][0] - p[0]) < 12 and abs(t["at_m"][1] - p[1]) < 12 and abs(t["at_m"][2] - p[2]) < 4 for p in accept):
            t["left_open"] = True
            open_roots.add(r)
    print(f"traps (a drop lands there and no way leads back to a start): {len(trap_rows)}")
    for t in trap_rows[:40]:
        print("  ", t)
    guard_edges = [(q[0], q[1], q[2]) for r, e in into.items() if r not in open_roots for q in e] + list(w.voids)

    def at(s, di=0, dj=0):
        return ((w.ij[s][0] + di) * a.cell, (w.ij[s][1] + dj) * a.cell, w.z[s])
    voids = [(*at(s, di, dj), FALL_MAX) for s, di, dj in w.voids]
    ledges = [(*at(s), h) for s, n, h in w.drops if h >= LEDGE]
    vc, lc = clusters(voids), clusters(ledges)
    print(f"falls into nothing: {len(voids)} edge cells in {len(vc)} places")
    for c in vc[:40]:
        print(f"   at ({c[0]:7.1f}, {c[1]:7.1f}, {c[2]:5.1f}): {c[3] * a.cell:5.1f} m of edge")
    print(f"drops of {LEDGE} m or more: {len(ledges)} edge cells in {len(lc)} places")
    for c in lc[:60]:
        print(f"   at ({c[0]:7.1f}, {c[1]:7.1f}, {c[2]:5.1f}): {c[3] * a.cell:5.1f} m of edge, drop {c[4]:.1f} to {c[5]:.1f} m")
    fill_cell = 0.5
    ghosts = looks_only_floors(w, GV, GT, fill_cell)
    cuts = json.load(open(CONTENT / "circulation.json")).get("cuts", []) if (CONTENT / "circulation.json").exists() else []
    wells = [c for c in cuts if c["z"][1] - c["z"][0] > 5.0]

    def in_well(p):
        for c in wells:
            o, n = np.array(c["origin"]), np.array(c["out"])
            d = np.array(p[:2]) - o
            u, v = float(d @ n), float(d @ np.array([-n[1], n[0]]))
            if c["u"][0] - 0.6 < u < c["u"][1] + 0.6 and c["v"][0] - 0.6 < v < c["v"][1] + 0.6 and c["z"][0] < p[2] < c["z"][1] + 0.5:
                return True
        return False
    over_wells = [p for p in ghosts if in_well(p)]
    ghosts = [p for p in ghosts if not in_well(p)]
    gc = clusters(ghosts, 12.0)
    print(f"floor that is looks only with no solid floor under it: {len(ghosts) * fill_cell ** 2:.0f} m2 in {len(gc)} places"
          f" (and {len(over_wells) * fill_cell ** 2:.0f} m2 of finish over stair wells and elevator shafts, which must stay open)")
    for c in gc[:30]:
        print(f"   at ({c[0]:7.1f}, {c[1]:7.1f}, {c[2]:5.1f}): {c[3] * fill_cell ** 2:5.1f} m2, nothing solid for {c[4]:.1f} to {c[5]:.1f} m below")
    print(f"too steep to walk: {w.steep:,} steps turned back")
    print(f"standing places on a floor that faces down: {w.under:,} ({w.under * area:,.0f} m2): the game's collision must be two-sided")
    GV_, GT_, metres, fill_m2 = guard_mesh(w, guard_edges, ghosts, fill_cell)
    print(f"guards: {metres:,.0f} m of invisible wall along {len(guard_edges):,} edge cells, {fill_m2:.0f} m2 of floor fill"
          f" ({len(GT_):,} triangles)")
    if a.guards:
        write_guards(GV_, GT_, {"wall_m": round(metres), "fill_m2": round(fill_m2), "cell_m": a.cell,
                                "dead_ends_closed": len([t for t in trap_rows if not t.get("left_open")]),
                                "dead_ends_left_open": [t["at_m"] for t in trap_rows if t.get("left_open")]})
        print(f"guards: wrote {GUARDS.relative_to(REPO)} and {GUARD_DATA.relative_to(REPO)}")
    report.update({
        "places": len(w.z), "starts_not_standing": lost,
        "joined_parts": [{"area_m2": round(size[r] * area), "starts": n} for r, n in sorted(home.items(), key=lambda kv: -size[kv[0]])],
        "traps": trap_rows,
        "falls_into_nothing": [{"at_m": [round(c[0], 1), round(c[1], 1), round(c[2], 1)], "edge_m": round(c[3] * a.cell, 1)} for c in vc],
        "drops": [{"at_m": [round(c[0], 1), round(c[1], 1), round(c[2], 1)], "edge_m": round(c[3] * a.cell, 1),
                   "drop_m": [round(c[4], 1), round(c[5], 1)]} for c in lc],
        "looks_only_floor": [{"at_m": [round(c[0], 1), round(c[1], 1), round(c[2], 1)], "area_m2": c[3]} for c in gc]})
    if a.maps:
        draw_maps(w, kind, voids, ledges, ghosts, a.maps)
        print(f"maps: {a.maps}")
    if a.out:
        Path(a.out).write_text(json.dumps(report, indent=1) + "\n")
    return 1 if (bad or lost) else 0


if __name__ == "__main__":
    sys.exit(main())
