"""Builds SM_Obsidian_V8.fbx (the car) into unreal/SourceArt/Obsidian/ (Blender, bpy). See obsidian_car.py.

    python pipeline/obsidian/build_obsidian_car.py [--preview out.png]
"""
import argparse
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import blender_util as bu  # noqa: E402
import obsidian_car as car  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Obsidian"

LOOK = {"CarPaint": dict(color=(0.012, 0.012, 0.014), rough=0.18, metal=0.55, coat=1.0),
        "CarCarbon": dict(color=(0.02, 0.02, 0.022), rough=0.35, metal=0.2),
        "CarGlass": dict(color=(0.01, 0.012, 0.015), rough=0.02, alpha=0.45),
        "CarGold": dict(color=(0.78, 0.58, 0.30), rough=0.25, metal=1.0),
        "CarBronze": dict(color=(0.50, 0.36, 0.22), rough=0.35, metal=1.0),
        "CarIntake": dict(color=(0.004, 0.004, 0.005), rough=0.5),
        "CarHeadLED": dict(color=(1, 1, 1), emit=25.0, emit_color=(0.85, 0.92, 1.0)),
        "CarTailLED": dict(color=(1, 0.05, 0.02), emit=25.0),
        "CarTyre": dict(color=(0.008, 0.008, 0.008), rough=0.9),
        "CarRim": dict(color=(0.025, 0.025, 0.027), rough=0.35, metal=0.4),
        "CarBrakeDisc": dict(color=(0.4, 0.4, 0.42), rough=0.4, metal=1.0),
        "CarCaliper": dict(color=(0.72, 0.52, 0.26), rough=0.3, metal=0.8),
        "CarWell": dict(color=(0.01, 0.01, 0.01), rough=0.9),
        "CarLeather": dict(color=(0.42, 0.25, 0.13), rough=0.55),
        "CarInterior": dict(color=(0.015, 0.015, 0.016), rough=0.6),
        "CarBadge": dict(color=(0.85, 0.65, 0.33), rough=0.2, metal=1.0)}


def build_car():
    import bpy  # type: ignore
    m = car.build()
    body = bu.to_object("ObsidianBody", m["body"])
    well = bpy.data.materials.get("CarWell") or bpy.data.materials.new("CarWell")
    cutters = []
    for x, y, r, yin in m["arches"]:
        for sgn in (1, -1):
            bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=r, depth=1.2 - yin, location=(x, sgn * (yin + (1.2 - yin) / 2), r - 0.035 + 0.0),
                                                rotation=(math.pi / 2, 0, 0))
            c = bpy.context.active_object
            c.data.materials.append(well)
            cutters.append(c)
    for c in cutters:
        mod = body.modifiers.new("arch", "BOOLEAN")
        mod.operation = "DIFFERENCE"
        mod.object = c
        mod.solver = "EXACT"
        mod.material_mode = "TRANSFER"
        bu.activate(body)
        bpy.ops.object.modifier_apply(modifier=mod.name)
    for c in cutters:
        bpy.data.objects.remove(c, do_unlink=True)
    parts = bu.to_object("ObsidianParts", m["parts"], merge=0.0)
    bu.smooth(body, 32.0)
    bu.smooth(parts, 40.0)
    bu.activate(body)
    parts.select_set(True)
    bpy.ops.object.join()
    body.name = body.data.name = "SM_Obsidian_V8"
    return body


def preview(ob, path):
    import bpy  # type: ignore
    sc = bpy.context.scene
    bu.look(LOOK)
    bpy.ops.mesh.primitive_plane_add(size=40, location=(0, 0, 0))
    fl = bpy.context.active_object
    fm = bpy.data.materials.new("Floor")
    fl.data.materials.append(fm)
    bu.look({"Floor": dict(color=(0.02, 0.02, 0.02), rough=0.12)})
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 32
    sc.render.resolution_x, sc.render.resolution_y = 1400, 788
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.02, 0.02, 0.025, 1)
    bu.light("AREA", "top", (0, 0, 4.5), 3000, size=5)
    bu.light("AREA", "kickL", (0, 5, 1.5), 900, size=4, rot=(math.radians(-90), 0, 0), color=(1, 0.85, 0.6))
    bu.light("AREA", "kickR", (2, -5, 1.5), 900, size=4, rot=(math.radians(90), 0, 0), color=(0.8, 0.9, 1.0))
    for k, (eye, tgt, lens) in enumerate([((5.2, -4.2, 1.3), (0, 0, 0.5), 40), ((-5.0, 4.0, 1.4), (0, 0, 0.55), 40),
                                          ((0.0, -7.0, 0.7), (0, 0, 0.5), 45)]):
        sc.camera = bu.camera(f"c{k}", eye, tgt, lens)
        sc.render.filepath = path.replace(".png", f"_{k}.png")
        bpy.ops.render.render(write_still=True)


def main():
    import bpy  # type: ignore
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default="")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    bpy.ops.wm.read_factory_settings(use_empty=True)
    ob = build_car()
    OUT.mkdir(parents=True, exist_ok=True)
    bu.export(ob, OUT / "SM_Obsidian_V8.fbx")
    d = ob.dimensions
    print(f"SM_Obsidian_V8: {bu.tris(ob):,} triangles, {d.x:.3f} x {d.y:.3f} x {d.z:.3f} m, "
          f"slots {[m.name for m in ob.data.materials]}")
    if a.preview:
        preview(ob, a.preview)


if __name__ == "__main__":
    main()
