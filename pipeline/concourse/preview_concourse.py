"""Check renders of the concourse fit-out inside the stadium model (Blender, Cycles on CPU).

Puts the kit where the manifest says, with the looks from the manifest's material table, the manifest's lights and
fans from the baked crowd (one calm frame each) on the people spots, and shoots eye-level views at night.

  /tmp/claude-0/bpyenv/bin/python3.11 -I pipeline/concourse/preview_concourse.py -- out.png [--shots bar,grill] [--samples 48]

SV_VENUE_BLEND=<file.blend> reuses a saved import of the venue (the FBX import of the whole building takes a while).
"""
import argparse
import json
import math
import os
import random
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "obsidian"))
import blender_util as bu  # noqa: E402

KIT = REPO / "unreal/SourceArt/Concourse"
VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
CROWD = REPO / "unreal/SourceArt/Crowd/Baked"
VENUE_LOOK = {"Glass": dict(color=(0.25, 0.4, 0.5), rough=0.05, alpha=0.25), "White": dict(color=(0.78, 0.78, 0.76), rough=0.5),
              "Balak": dict(color=(0.03, 0.03, 0.03), rough=0.6), "Gray": dict(color=(0.36, 0.36, 0.37), rough=0.8),
              "Clading": dict(color=(0.5, 0.5, 0.53), rough=0.4, metal=0.6)}


def lin(c):
    return tuple(((v / 255) / 12.92 if v / 255 < 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4) for v in c)


def load_venue():
    import bpy  # type: ignore
    blend = os.environ.get("SV_VENUE_BLEND", "")
    if blend and os.path.exists(blend):
        bpy.ops.wm.open_mainfile(filepath=blend)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        for f in sorted(VENUE.glob("SM_Stadium_Main_*.fbx")):
            if f.stem[16:] not in ("Seats", "Bowl"):
                bpy.ops.import_scene.fbx(filepath=str(f))
        bpy.ops.import_scene.fbx(filepath=str(VENUE / "Suites/SM_Stadium_Main_Bowl_Suites.fbx"))
    for m in bpy.data.materials:
        spec = dict(color=(0.42, 0.40, 0.38), rough=0.8)
        for k, v in VENUE_LOOK.items():
            if k in m.name:
                spec = v
        bu.look({m.name: spec})


def import_one(path):
    import bpy  # type: ignore
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path))
    new = [o for o in set(bpy.data.objects) - before if o.type == "MESH"]
    return new[0] if new else None


def apply_looks(mats):
    """The manifest's material table -> Cycles looks. Glow strengths are scaled so screens and lamps balance the lights."""
    import bpy  # type: ignore
    looks = {}
    for name, m in mats.items():
        k = m["kind"]
        if k == "flat":
            looks[name] = dict(color=lin(m["color"]), rough=m["rough"], metal=m["metal"])
        elif k == "glow":
            looks[name] = dict(color=lin(m["color"]), emit=m["strength"] * 1.5)
        elif k == "glass":
            looks[name] = dict(color=lin(m["color"]), rough=0.03, alpha=m["opacity"])
        elif k == "tex":
            looks[name] = dict(color=(1, 1, 1), rough=m["rough"], metal=m["metal"], image=str(KIT / f"{m['tex']}.png"))
        elif k in ("screen", "led"):
            looks[name] = dict(color=(1, 1, 1), emit=m["strength"] * 1.6, image=str(KIT / f"{m['tex']}.png"), emit_image=True)
        elif k == "print":
            looks[name] = dict(color=(1, 1, 1), rough=m["rough"], emit=m["strength"], image=str(KIT / f"{m['tex']}.png"),
                               emit_image=True)
    bu.look(looks)
    for name, m in mats.items():                      # tiling textures: 1 UV = 1 m on the mesh
        if m["kind"] != "tex":
            continue
        for mat in bpy.data.materials:
            if not mat.name.startswith(name):
                continue
            nt = mat.node_tree
            tex = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
            if tex is None:
                continue
            uv, mp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
            s = 1.0 / m["tile_m"]
            mp.inputs["Scale"].default_value = (s, s, s)
            nt.links.new(uv.outputs["UV"], mp.inputs["Vector"])
            nt.links.new(mp.outputs["Vector"], tex.inputs["Vector"])


def fans(rng, count=10):
    """A few fans from the baked crowd, each frozen on a calm frame, with crowd-palette clothes."""
    import bpy  # type: ignore
    bake = json.load(open(CROWD / "crowd_bake.json"))
    clips = [c for c in bake["clips"] if c["band"] == 0]
    tops = [(0.01, 0.01, 0.011), (0.75, 0.75, 0.73), (0.2, 0.2, 0.21), (0.4, 0.02, 0.03), (0.012, 0.02, 0.07),
            (0.6, 0.3, 0.42), (0.55, 0.4, 0.08), (0.7, 0.05, 0.25), (0.05, 0.16, 0.3)]
    bottoms = [(0.03, 0.05, 0.11), (0.05, 0.08, 0.15), (0.012, 0.012, 0.014), (0.22, 0.18, 0.11), (0.1, 0.1, 0.11)]
    out = []
    vs = [v for v in bake["variants"] if v["id"][0] in "FM"]
    rng.shuffle(vs)
    for v in vs[:count]:
        ob = import_one(CROWD / v["lods"][1]["file"])
        me = ob.data
        img = bpy.data.images.load(str(CROWD / v["pos"]))
        img.colorspace_settings.name = "Non-Color"
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)[::-1]                # row 0 = top
        bpy.data.images.remove(img)
        uv = np.empty(len(me.loops) * 2, np.float32)
        me.uv_layers["VAT"].data.foreach_get("uv", uv)
        uv = uv.reshape(-1, 2)
        lv = np.empty(len(me.loops), np.int64)
        me.loops.foreach_get("vertex_index", lv)
        col, row = np.zeros(len(me.vertices), np.int64), np.zeros(len(me.vertices), np.int64)
        col[lv], row[lv] = np.round(uv[:, 0]).astype(np.int64), np.round(1 - uv[:, 1]).astype(np.int64)
        c = rng.choice(clips)
        k = c["start"] + rng.randrange(c["frames"])
        off = px[k * v["rowsPerFrame"] + row, col, :3] / 100.0
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3) + np.stack([off[:, 0], -off[:, 1], off[:, 2]], 1)
        me.vertices.foreach_set("co", co.ravel())
        me.update()
        roles = {s["name"]: s["role"] for s in v["slots"]}
        for i, slot in enumerate(ob.material_slots):
            role = roles.get(slot.material.name.split(".")[0], "top") if slot.material else "top"
            skin = tuple(0.5 * min(1.0, x * 2.2) + 0.5 * k for x, k in zip(v["skinRGB"], (0.45, 0.30, 0.24)))
            colr = {"skin": skin, "scan": skin,
                    "hair": (0.02, 0.012, 0.008), "shoes": (0.5, 0.5, 0.5), "bottom": rng.choice(bottoms),
                    "outer": (0.05, 0.08, 0.14)}.get(role) or rng.choice(tops)
            m = bpy.data.materials.new(f"Fan_{v['id']}_{i}")
            m.use_nodes = True
            b = m.node_tree.nodes["Principled BSDF"]
            b.inputs["Base Color"].default_value = (*colr, 1)
            b.inputs["Roughness"].default_value = 0.75
            slot.material = m
        for p in me.polygons:
            p.use_smooth = True
        ob.hide_render = True
        out.append(ob)
    return out


def instance(src, name, pos, yaw_deg, scale=1.0):
    import bpy  # type: ignore
    o = bpy.data.objects.new(name, src.data)
    o.location = pos
    o.rotation_euler = (0, 0, math.radians(yaw_deg))
    o.scale = (src.scale[0] * scale,) * 3
    bpy.context.scene.collection.objects.link(o)
    return o


def local(p, dx, dy, dz):
    """A point in a placement's own frame (+x out from the wall, +y along it) -> venue."""
    a = math.radians(p["yaw_deg"])
    x, y, z = p["pos_m"]
    return (x + dx * math.cos(a) - dy * math.sin(a), y + dx * math.sin(a) + dy * math.cos(a), z + dz)


def shots(man):
    """name -> (eye, target, lens mm)."""
    P = man["placements"]

    def first(mesh, k=0):
        got = [p for p in P if p["mesh"] == mesh]
        return got[min(k, len(got) - 1)] if got else None

    out = {}
    for name, mesh, k, eye, tgt, lens in (
            ("bar", "SM_CC_Bar", 0, (13.0, -13.0, 1.7), (1.5, 0.0, 2.6), 20),
            ("bar_close", "SM_CC_Bar", 1, (9.0, 3.0, 1.65), (1.0, -3.0, 2.0), 22),
            ("grill", "SM_CC_Concession_grill", 0, (11.0, -9.0, 1.7), (1.0, 1.0, 2.6), 20),
            ("tacos", "SM_CC_Concession_tacos", 1, (10.0, 8.0, 1.7), (1.0, -1.0, 2.6), 20),
            ("long", "SM_CC_Concession_pizza", 0, (9.0, -34.0, 1.75), (7.0, 20.0, 3.4), 18),
            ("restroom", "SM_CC_Restroom", 0, (10.0, -8.0, 1.7), (1.0, 0.0, 2.2), 22),
            ("high", "SM_CC_Concession_brews", 0, (15.0, -22.0, 7.5), (2.0, 6.0, 1.5), 18)):
        p = first(mesh, k)
        if p:
            out[name] = (local(p, *eye), local(p, *tgt), lens)
    L3 = [p for p in P if abs(p["pos_m"][2] - 38.7) < 2.0]
    if L3:
        p = L3[len(L3) // 2]
        x, y, z = p["pos_m"]
        r, th = math.hypot(x, y), math.atan2(y, x)
        out["deck300"] = (((r + 5) * math.cos(th - 0.09), (r + 5) * math.sin(th - 0.09), 38.7 + 1.7),
                          ((r - 2) * math.cos(th + 0.05), (r - 2) * math.sin(th + 0.05), 38.7 + 1.9), 18)
    L4 = [p for p in P if p["mesh"].startswith("SM_CC_Kiosk") and abs(p["pos_m"][2] - 48.52) < 1.0]
    if L4:
        x, y, z = L4[0]["pos_m"]
        r, th = math.hypot(x, y), math.atan2(y, x)
        out["level400"] = (((r + 3) * math.cos(th - 0.07), (r + 3) * math.sin(th - 0.07), z + 1.7),
                           (r * math.cos(th + 0.02), r * math.sin(th + 0.02), z + 1.6), 18)
    return out


def render(path, only=None, samples=48, size=(1600, 900)):
    import bpy  # type: ignore
    man = json.load(open(KIT / "concourse_manifest.json"))
    load_venue()
    rng = random.Random(7)
    src = {}
    for part in man["parts"]:
        ob = import_one(KIT / part["file"])
        name = part["file"][:-4]
        if part["frame"] == "venue":
            ob.name = name
        else:
            ob.hide_render = True
            src[name] = ob
    for i, p in enumerate(man["placements"]):
        instance(src[p["mesh"]], f"P{i}_{p['mesh']}", p["pos_m"], p["yaw_deg"])
    apply_looks(man["materials"])
    fan = fans(rng)
    for i, (x, y, z, yaw) in enumerate(man["people"]):
        # the fan mesh faces +Y (Blender -Y after the Unreal flip in its bake: it is exported facing -Y here)
        instance(rng.choice(fan), f"Fan{i}", (x, y, z), yaw + 90.0, rng.uniform(0.95, 1.05))
    for i, L in enumerate(man["lights"]):
        bu.light("POINT", f"L{i}", tuple(L["pos_m"]), L["cd"] * 0.9, size=0.3, color=tuple(c / 255 for c in L["color"]))
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 4
    sc.render.resolution_x, sc.render.resolution_y = size
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -1.6
    w = bpy.data.worlds.new("night")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.03, 0.045, 0.10, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    todo = shots(man)
    done = []
    for name, (eye, tgt, lens) in todo.items():
        if only and name not in only:
            continue
        sc.camera = bu.camera(f"cam_{name}", eye, tgt, lens)
        sc.camera.data.clip_start, sc.camera.data.clip_end = 0.1, 3000
        sc.render.filepath = path.replace(".png", f"_{name}.png")
        bpy.ops.render.render(write_still=True)
        done.append(sc.render.filepath)
    print("PREVIEW " + " ".join(done))
    return done


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--shots", default="")
    ap.add_argument("--samples", type=int, default=48)
    ap.add_argument("--small", action="store_true")
    ap.add_argument("--hd", action="store_true")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    render(a.out, set(a.shots.split(",")) if a.shots else None, a.samples, (960, 540) if a.small else (1600, 900) if a.hd else (1280, 720))
