"""Show night outside the stadium (Blender, bpy + numpy): entry gates, vendors and the tour's trucks on the plaza.

The plaza round the building is open, level ground at the main concourse level with lawns beyond it. This finds
room on it (open plaza, nothing overhead for 9 m, no lawn, clear of the sponsor's monuments) and lays out:

  gates     A to F at the north, north-east, east, south-east, south and north-west: the widest gate that fits
            (8, 6 or 4 lanes) as near the building as there is room; exterior_kit.gate
  vendors   between the gates, inside the gate line: a merch booth with a food truck either side and standing
            tables, facing the arriving crowd
  compound  behind the stage end: six tour trailers with their tractors and two sleeper coaches, nose out, fenced
            off as artist and crew only

Writes unreal/SourceArt/Production/<stageKit>/SM_Prod_ExtGates.fbx, SM_Prod_ExtVendors.fbx, SM_Prod_ExtTrucks.fbx
(venue frame, metres) and exterior_manifest.json (the parts, where the floodlights' lamps are), and the plan
content/venues/stadium_main/exterior.json. Unreal: build_production.py --steps exterior.

    bpyenv/bin/python -I pipeline/production/build_exterior_assets.py [--cache <folder>]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "pipeline/obsidian"))
import build_floor_assets as bfa  # noqa: E402
import exterior_kit as ek  # noqa: E402
from build_floor_assets import Mesh  # noqa: E402

VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
GATES = (90.0, 45.0, 0.0, 315.0, 270.0, 135.0)       # A to F, degrees round the building from the audience end
VENDORS = (67.5, 22.5, 337.5, 292.5, 112.5)
COMPOUND = 180.0                                        # behind the stage


def part_triangles(part):
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(VENUE / f"SM_Stadium_Main_{part}.fbx"))
    T = []
    for o in bpy.data.objects:
        if o.type != "MESH":
            continue
        me = o.data
        me.calc_loop_triangles()
        mw = np.array(o.matrix_world)
        nv = len(me.vertices)
        v = np.empty(nv * 3)
        me.vertices.foreach_get("co", v)
        v = (np.c_[v.reshape(-1, 3), np.ones(nv)] @ mw.T)[:, :3]
        t = np.empty(len(me.loop_triangles) * 3, np.int64)
        me.loop_triangles.foreach_get("vertices", t)
        T.append(v[t.reshape(-1, 3)])
    return np.concatenate(T)


class Lawn:
    """The planted areas round the plaza on a 1 m grid."""

    def __init__(self, T):
        lo = np.floor(T[:, :, :2].reshape(-1, 2).min(0)).astype(int) - 2
        hi = np.ceil(T[:, :, :2].reshape(-1, 2).max(0)).astype(int) + 2
        self.lo = lo
        self.g = np.zeros(hi - lo, bool)
        for a, b, c in T[:, :, :2]:
            x0, y0 = np.floor(np.minimum(np.minimum(a, b), c)).astype(int) - lo
            x1, y1 = np.ceil(np.maximum(np.maximum(a, b), c)).astype(int) - lo + 1
            X, Y = np.meshgrid(np.arange(x0, x1) + lo[0] + 0.5, np.arange(y0, y1) + lo[1] + 0.5, indexing="ij")
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-9:
                continue
            w0 = ((b[1] - c[1]) * (X - c[0]) + (c[0] - b[0]) * (Y - c[1])) / d
            w1 = ((c[1] - a[1]) * (X - c[0]) + (a[0] - c[0]) * (Y - c[1])) / d
            self.g[x0:x1, y0:y1] |= (w0 >= -0.02) & (w1 >= -0.02) & (w0 + w1 <= 1.02)

    def __call__(self, x, y, margin=1.5):
        for dx, dy in ((0, 0), (margin, 0), (-margin, 0), (0, margin), (0, -margin)):
            i, j = int(math.floor(x + dx)) - self.lo[0], int(math.floor(y + dy)) - self.lo[1]
            if 0 <= i < self.g.shape[0] and 0 <= j < self.g.shape[1] and self.g[i, j]:
                return True
        return False


class Site:
    def __init__(self, space, lawn, floor_z, keep_out):
        self.sp, self.lawn, self.z, self.keep = space, lawn, floor_z, keep_out

    def open(self, x, y):
        fl = self.sp.floor_below(x, y, self.z + 0.3)
        if fl is None or abs(fl - self.z) > 0.12 or not self.sp.clear(x, y, self.z + 0.15, self.z + 9.0):
            return False
        if self.lawn(x, y):
            return False
        return all(math.hypot(x - kx, y - ky) > kr for kx, ky, kr in self.keep)

    def room(self, c, th, u0, u1, v0, v1, step=1.5):
        t = math.radians(th)
        e, f = np.array([math.cos(t), math.sin(t)]), np.array([-math.sin(t), math.cos(t)])
        for u in np.arange(u0, u1 + 1e-6, step):
            for v in np.arange(v0, v1 + 1e-6, step):
                p = c + e * u + f * v
                if not self.open(float(p[0]), float(p[1])):
                    return False
        return True

    def find(self, th0, r0, r1, box, swing=(0, -4, 4, -8, 8, -12, 12)):
        """The nearest place to the building, at or near angle th0, where the box (u0, u1, v0, v1) has room."""
        for r in np.arange(r0, r1, 2.0):
            for d in swing:
                th = th0 + d
                c = np.array([r * math.cos(math.radians(th)), r * math.sin(math.radians(th))])
                if self.room(c, th, *box):
                    return float(r), float(th % 360), c
        return None


def local(c, th, u, v, yaw=0.0, z=0.0):
    """A placement (x, y, z, yaw) for something at (u, v) in the frame of a site at c turned to th."""
    t = math.radians(th)
    return (float(c[0] + math.cos(t) * u - math.sin(t) * v), float(c[1] + math.sin(t) * u + math.cos(t) * v), z, th + yaw)


def lay_out(site):
    z = site.z
    plan = {"units": "metres, venue frame (stage at -x); theta in degrees from +x", "floor_z_m": z, "gates": [],
            "vendors": [], "compound": None}
    gates, vendors, trucks, lamps = Mesh(), Mesh(), Mesh(), []

    def lamp_at(c, th, pts):
        for u, v, h in pts:
            x, y, _, _ = local(c, th, u, v)
            ax, ay, _, _ = local(c, th, u - 6.0, v)
            lamps.append({"pos": [round(x, 2), round(y, 2), round(z + h, 2)], "aim": [round(ax, 2), round(ay, 2), round(z + 0.5, 2)]})

    for k, th0 in enumerate(GATES):
        best = None                       # a narrower gate near the building beats a wide one out past the lawns
        for n in (8, 6, 4):
            hw = n * ek.LANE / 2
            hit = site.find(th0, 204.0, 300.0, (-5.5, 16.5, -hw - 16.5, hw + 16.5))
            if hit and (best is None or hit[0] - 5.0 * n < best[0][0] - 5.0 * best[1]):
                best = (hit, n)
        if not best:
            print(f"gate {'ABCDEF'[k]}: no room near {th0:.0f} deg")
            continue
        got, lanes = best
        hw = lanes * ek.LANE / 2
        r, th, c = got
        g, lp = ek.gate(Mesh, lanes, k)
        gates.merge(g, [(float(c[0]), float(c[1]), z, th)])
        lamp_at(c, th, lp)
        site.keep.append((float(c[0]), float(c[1]), hw + 26.0))
        plan["gates"].append({"id": "ABCDEF"[k], "theta_deg": round(th, 1), "r_m": round(r, 1), "lanes": lanes,
                              "at_m": [round(float(c[0]), 2), round(float(c[1]), 2)]})
        print(f"gate {'ABCDEF'[k]}: {lanes} lanes at {th:.0f} deg, {r:.0f} m out")

    table = ek.high_table(Mesh)
    booth, booth_lamps = ek.merch_booth(Mesh)
    for n, th0 in enumerate(VENDORS):
        got = site.find(th0, 200.0, 250.0, (-3.5, 9.0, -15.0, 15.0), swing=(0, -3, 3, -6, 6, -9, 9))
        if not got:
            print(f"vendors: no room near {th0:.1f} deg")
            continue
        r, th, c = got
        vendors.merge(booth, [local(c, th, 0.0, 0.0, 0.0, z)])
        lamp_at(c, th, booth_lamps)
        for s in (-1, 1):
            ft, _ = ek.food_truck(Mesh, n + (s > 0))
            vendors.merge(ft, [local(c, th, 0.0, s * 9.6 - 0.9, 0.0, z)])
        vendors.merge(table, [local(c, th, 6.0 + (j % 2) * 1.4, -11.0 + 3.1 * j, 0.0, z) for j in range(8)])
        site.keep.append((float(c[0]), float(c[1]), 20.0))
        plan["vendors"].append({"theta_deg": round(th, 1), "r_m": round(r, 1), "at_m": [round(float(c[0]), 2), round(float(c[1]), 2)],
                                "has": ["merch booth", "food truck", "food truck", "8 standing tables"]})
        print(f"vendors at {th:.0f} deg, {r:.0f} m out")

    got = site.find(COMPOUND, 212.0, 300.0, (-13.0, 16.0, -23.0, 23.0), swing=(0, -5, 5, -10, 10, -15, 15, -20, 20))
    if got:
        r, th, c = got
        rig, bus = ek.trailer(Mesh), ek.tour_bus(Mesh)
        trucks.merge(rig, [local(c, th, -2.6, -10.75 + 4.3 * j, 0.0, z) for j in range(6)])
        trucks.merge(bus, [local(c, th, -3.6, s * 16.8, 0.0, z) for s in (-1, 1)])
        trucks.merge(ek.crew_fence(Mesh, 20), [local(c, th, 14.5, 0.0, 0.0, z)])
        for s in (-1, 1):
            trucks.merge(ek.crew_fence(Mesh, 12), [local(c, th, 1.0, s * 22.5, s * 90.0, z)])
        plan["compound"] = {"theta_deg": round(th, 1), "r_m": round(r, 1), "at_m": [round(float(c[0]), 2), round(float(c[1]), 2)],
                            "has": ["6 tour trailers with tractors", "2 sleeper coaches", "crew-only fence"]}
        print(f"truck compound at {th:.0f} deg, {r:.0f} m out")
    else:
        print("truck compound: no room behind the stage end")
    plan["lamps"] = lamps
    return plan, {"SM_Prod_ExtGates": gates, "SM_Prod_ExtVendors": vendors, "SM_Prod_ExtTrucks": trucks}


def site_data(cache):
    """The venue's surfaces and the planted areas (slow to read: kept in --cache between runs)."""
    import build_obsidian_branding as ob
    f = Path(cache) / "exterior_site.npz" if cache else None
    if f and f.exists():
        d = np.load(f)
        return d["T"], d["land"], ob.FLOOR6
    T, _ = ob.venue_triangles()
    land = np.concatenate([part_triangles("Landscape"), part_triangles("LandscapeFeatures")])
    if f:
        f.parent.mkdir(parents=True, exist_ok=True)
        np.savez(f, T=T, land=land)
    return T, land, ob.FLOOR6


def main() -> None:
    import bpy  # type: ignore
    import build_obsidian_branding as ob
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(REPO / "content/stages/stadium/stadium_horizon.json"))
    ap.add_argument("--out", default=str(REPO / "unreal/SourceArt/Production"))
    ap.add_argument("--cache", default="")
    a = ap.parse_args()
    kit = json.load(open(a.kit))
    out = Path(a.out) / kit["stageKit"]
    T, land, floor_z = site_data(a.cache)
    keep = []
    sponsor = REPO / "content/sponsor/obsidian.json"
    if sponsor.exists():
        for mo in json.load(open(sponsor)).get("branding", {}).get("monuments", []):
            t = math.radians(mo["theta_deg"])
            keep.append((mo["r_m"] * math.cos(t), mo["r_m"] * math.sin(t), 14.0))
    plan, parts = lay_out(Site(ob.Space(T), Lawn(land), floor_z, keep))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    manifest = {"stageKit": kit["stageKit"], "units": "metres, venue frame", "parts": [], "lamps": plan.pop("lamps")}
    for name, mesh in parts.items():
        f = out / f"{name}.fbx"
        if not mesh.v:
            f.unlink(missing_ok=True)
            continue
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
        ob_, tris = bfa.to_blender(name, mesh)
        ob_.select_set(True)
        bpy.ops.export_scene.fbx(filepath=str(f), use_selection=True, apply_unit_scale=True, axis_forward="-Y", axis_up="Z",
                                 mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False)
        V = mesh.arrays()[0]
        manifest["parts"].append({"file": f.name, "frame": "venue", "tris": int(tris), "slots": [m.name for m in ob_.data.materials],
                                  "bbox_m": [[round(float(v), 2) for v in V.min(0)], [round(float(v), 2) for v in V.max(0)]]})
        print(f"{name}: {tris:,} tris")
    (out / "exterior_manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    dest = REPO / "content/venues/stadium_main/exterior.json"
    dest.write_text(json.dumps(plan, indent=1) + "\n")
    print(f"plan: {len(plan['gates'])} gates, {len(plan['vendors'])} vendor rows, "
          f"{'a truck compound' if plan['compound'] else 'no truck compound'}, {len(manifest['lamps'])} lamps -> {dest}")


if __name__ == "__main__":
    main()
