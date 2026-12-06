"""The band's real touring gear, made with Hyper3D (Rodin Gen-2.5 High) and placed in Blender.

What touring pop bands and DJs carry (Rob 2026-12-05: "find out what equipment is used on tours"), modelled from
text with every brand name and logo left off (Rob's call: logos off):
  DJ      a 16-inch pro laptop on a stand (DJ software on screen), two flagship media-player decks, a 2-channel
          battle mixer
  Keys    a red 88-key stage piano below, a black 61-key workstation synth above
  Drums   a black lacquer touring kit with bronze cymbals, and a sample pad on the hi-hat side
  Guitar  a single-cut S-style electric (Guitar) and a gold-top carved-top (Lead), a vintage 2x12 combo behind each,
          an amp-modeller unit at their feet (silent stages)
  Bass    a P-style bass, a tube head on an 8x10 cabinet

    python pipeline/band/hyper_gear.py -- --prep <folder of the raw Rodin .glb files>

--prep shrinks the raw downloads (500k triangles, 2K textures each) to the repo copies in
unreal/SourceArt/Band/Source/Gear/<name>.glb (decimated, 1K textures). build_band.py then calls place() for each
piece: scaled to its real size, turned so its controls face the player, and given a material named Tex_<name>
whose textures go next to the FBX as T_Gear_<name>.png (and T_Gear_<name>_E.png where it glows: screens, LEDs).
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import bpy  # type: ignore
from mathutils import Matrix, Vector  # type: ignore

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "unreal/SourceArt/Band/Source/Gear"

# name: (axis to size, real size in metres, turn 180 so its face points at the player (+y), triangles kept)
# the raw models face -y (the way they were rendered): drum kits and amps face the audience already
GEAR = {
    "laptop_stand": ("x", 0.40, True, 30000),
    "dj_deck": ("x", 0.33, True, 30000),
    "dj_mixer": ("x", 0.50, True, 30000),
    "stage_piano": ("x", 1.30, True, 40000),
    "synth": ("x", 0.95, True, 30000),
    "drum_kit": ("x", 1.60, False, 80000),
    "sample_pad": ("x", 0.36, True, 15000),
    "guitar_s": ("z", 0.99, False, 25000),
    "guitar_lp": ("z", 1.00, False, 25000),
    "bass": ("z", 1.16, False, 25000),
    "modeller": ("x", 0.29, True, 15000),
    "combo_amp": ("x", 0.65, False, 25000),
    "bass_stack": ("z", 1.55, False, 30000),
}


def _meshes(new):
    return [o for o in new if o.type == "MESH"]


def _import(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    return [o for o in bpy.data.objects if o not in before]


def prep(raw: Path, out: Path = SRC, tex=1024):
    """Raw Rodin glb -> compact repo glb (decimated, textures at `tex` px)."""
    out.mkdir(parents=True, exist_ok=True)
    for name, (_, _, _, tris) in GEAR.items():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        new = _import(raw / f"{name}.glb")
        ms = _meshes(new)
        n0 = sum(len(m.data.polygons) for m in ms)
        for m in ms:
            d = m.modifiers.new("dec", "DECIMATE")
            d.ratio = min(1.0, tris / max(n0, 1))
            bpy.context.view_layer.objects.active = m
            bpy.ops.object.modifier_apply(modifier=d.name)
        for img in bpy.data.images:
            if img.size[0] > tex:
                img.scale(tex, tex)
                img.pack()
        for o in bpy.context.view_layer.objects:
            o.select_set(o in ms)
        bpy.ops.export_scene.gltf(filepath=str(out / f"{name}.glb"), use_selection=True, export_format="GLB",
                                  export_image_format="JPEG", export_jpeg_quality=90)
        n1 = sum(len(m.data.polygons) for m in ms)
        print(f"gear: {name} {n0:,} -> {n1:,} triangles -> {out / (name + '.glb')}")


def place(name, M=Matrix.Identity(4), at=(0.0, 0.0, 0.0), anchor="bottom", turn=0.0, size=None, tilt=0.0):
    """Load one piece, size it, turn it to face the player, and put its anchor point (bottom centre, or "centre")
    at `at` in the player frame, then through M. tilt leans its face back (degrees about x, a pad on a drum mount).
    Returns one joined object with the material Tex_<name>."""
    axis, real, flip, _ = GEAR[name]
    new = _import(SRC / f"{name}.glb")
    ms = _meshes(new)
    for o in new:
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    bpy.ops.object.select_all(action="DESELECT")
    for m in ms:
        m.select_set(True)
    bpy.context.view_layer.objects.active = ms[0]
    if len(ms) > 1:
        bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    ob.parent = None
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    pts = [Vector(c) for c in ob.bound_box]
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    k = (size or real) / (hi - lo)["xyz".index(axis)]
    c = (lo + hi) / 2
    pivot = Vector((c.x, c.y, lo.z if anchor == "bottom" else c.z))
    R = Matrix.Rotation(math.radians((180.0 if flip else 0.0) + turn), 4, "Z") @ \
        Matrix.Rotation(math.radians(-tilt), 4, "X")
    ob.data.transform(M @ Matrix.Translation(at) @ R @ Matrix.Scale(k, 4) @ Matrix.Translation(-pivot))
    ob.name = f"Gear_{name}"
    mat = bpy.data.materials.get(f"Tex_{name}")  # a second copy (the other deck) shares the first one's material
    if mat is None:
        mat = ob.data.materials[0] if ob.data.materials else bpy.data.materials.new("x")
        mat.name = f"Tex_{name}"
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    return ob


# the pieces with screens, LEDs and lit pads: their emission map is the bright, coloured part of the albedo
GLOWS = {"laptop_stand", "dj_deck", "dj_mixer", "synth", "sample_pad", "modeller"}


def _pixels(img):
    """Blender image -> uint8 RGB array, top row first."""
    import numpy as np
    w, h = img.size
    a = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)[::-1, :, :3]
    if img.colorspace_settings.name == "sRGB":  # pixels are linear floats for sRGB images: back to 8-bit sRGB
        a = np.where(a <= 0.0031308, a * 12.92, 1.055 * np.power(np.clip(a, 0, 1), 1 / 2.4) - 0.055)
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def textures(out: Path, names):
    """Write T_Gear_<name>.png (base colour) and T_Gear_<name>_E.png (emission: the model's own emission map, or
    for screens and LEDs the bright saturated part of the albedo) for Unreal."""
    import numpy as np
    from PIL import Image
    out.mkdir(parents=True, exist_ok=True)
    for name in sorted(set(names)):
        m = bpy.data.materials.get(f"Tex_{name}")
        if not m or not m.use_nodes:
            continue
        bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if not bsdf:
            continue
        rgb = {}
        for sock, suffix in (("Base Color", ""), ("Emission Color", "_E")):
            link = next((lk for lk in m.node_tree.links if lk.to_socket == bsdf.inputs[sock]), None)
            node = link.from_node if link else None
            while node is not None and node.type != "TEX_IMAGE" and node.inputs and node.inputs[0].links:
                node = node.inputs[0].links[0].from_node
            if node is None or node.type != "TEX_IMAGE" or not node.image:
                continue
            rgb[suffix] = _pixels(node.image)
        if "" not in rgb:
            continue
        if "_E" not in rgb and name in GLOWS:
            x = rgb[""].astype(np.float32) / 255
            mx, mn = x.max(-1), x.min(-1)
            sat = (mx - mn) / np.maximum(mx, 1e-3)
            k = np.clip((sat - 0.35) / 0.2, 0, 1) * np.clip((mx - 0.35) / 0.2, 0, 1)
            rgb["_E"] = (x * k[..., None] * 255).astype(np.uint8)
        for suffix, a in rgb.items():
            Image.fromarray(a, "RGB").save(out / f"T_Gear_{name}{suffix}.png")
            print(f"gear: T_Gear_{name}{suffix}.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prep", type=Path, required=True)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    prep(ap.parse_args(argv).prep)


if __name__ == "__main__":
    main()
