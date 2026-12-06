"""Dress a scanned person as a fan in Thirty Dark Zero merch and write the texture Unreal puts on them.

    python pipeline/band/build_fan.py -- --person rp_nathan_rigged_003_ue4 --outfit golf \
        [--out unreal/SourceArt/Fan] [--preview /tmp/fan.png]

Writes T_Fan_<Outfit>.png (the person's own 4K texture repainted in the outfit; alpha = skin). In Unreal,
build_video.py imports it and gives the scanned person's mesh the M_SV_Person skin/fabric look with it, so no new
mesh is needed: the fan is the same scanned person in different clothes.

Outfits (kit_texture.py): golf = the TDZ Golf Club polo set (black polo, black joggers); fc = the TDZ FC home kit.
--preview renders the dressed person front and back.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy  # type: ignore
from mathutils import Vector  # type: ignore

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
from build_band import PEOPLE, load_person, person_texture  # noqa: E402
import kit_texture  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--person", default="rp_nathan_rigged_003_ue4")
    ap.add_argument("--outfit", default="golf", choices=("golf", "fc"))
    ap.add_argument("--out", type=Path, default=REPO / "unreal/SourceArt/Fan")
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--samples", type=int, default=24)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    a.out.mkdir(parents=True, exist_ok=True)
    arm, meshes, roots, new = load_person(a.person)
    png = a.out / f"T_Fan_{a.outfit.capitalize()}.png"
    src = PEOPLE / "Textures" / f"{a.person.replace('_ue4', '')}_dif.png"
    if not png.exists() or not a.preview:
        kit_texture.make(arm, meshes, src, png, outfit=a.outfit)
    if a.preview:
        m = person_texture(a.person, meshes, png)
        for nd in m.node_tree.nodes:  # alpha is the skin mask, not coverage: keep the colour under it
            if nd.type == "TEX_IMAGE":
                nd.image.alpha_mode = "CHANNEL_PACKED"
        render(a, meshes)


def render(a, meshes):
    sc = bpy.context.scene
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1)
    sc.view_settings.view_transform = "AgX"
    zs = [(o.matrix_world @ Vector(c)).z for o in meshes for c in o.bound_box]
    mid = (min(zs) + max(zs)) / 2
    for loc, en in (((2.5, -4, 3), 900), ((-3, -2, 2.5), 400), ((0, 4, 3), 600)):
        L = bpy.data.lights.new("k", "AREA")
        L.energy, L.size = en, 2
        lo = bpy.data.objects.new("k", L)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, mid)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)
    sc.render.engine = "CYCLES"
    sc.cycles.samples = a.samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 700, 1000
    outs = []
    for k, eye in (("front", (0.6, -4.2, mid + 0.2)), ("back", (-0.6, 4.2, mid + 0.2))):
        cam = bpy.data.objects.new(k, bpy.data.cameras.new(k))
        sc.collection.objects.link(cam)
        cam.location = eye
        cam.rotation_euler = (Vector((0, 0, mid)) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = 50
        sc.camera = cam
        sc.render.filepath = str(a.preview.with_name(a.preview.stem + f"_{k}.png"))
        bpy.ops.render.render(write_still=True)
        outs.append(sc.render.filepath)
    print("PREVIEW", outs)


if __name__ == "__main__":
    main()
