"""Stage-lit preview stills of a performer FBX (Blender, Cycles), shaded like Unreal's realism pass (sv_band.person_look):
skin with subsurface scattering and a soft sheen, matte cloth, the Hyper3D normal map, pave diamonds on the M_Jewel_* slots and the watch as M_SV_Accessory has them.

    python pipeline/band/preview_person.py -- <SK_<Name>_UE4.fbx> <Anims dir> <out prefix> [Clip:frame ...]

Writes <out>_front.png, <out>_back.png, <out>_face.png and one still per Clip:frame (e.g. HipHopFull:90), <out>_chest.png and <out>_wrist.png when he wears jewellery or a watch, plus
<out>_sheet.png with them side by side.
"""
from __future__ import annotations

import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Vector  # type: ignore
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "motion"))
import hyper_jewellery as hj  # noqa: E402
import hyper_people as hp  # noqa: E402
import retarget_rot as rr  # noqa: E402


def skin_shading(mat):
    """Albedo -> skin mask (hyper_people.skin_alpha) -> subsurface weight and roughness, as M_SV_Person does."""
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    tex = next((n for n in nt.nodes if n.type == "TEX_IMAGE" and n.image
                and n.image.colorspace_settings.name != "Non-Color"), None)
    if bsdf is None:
        return
    if "watch" in mat.name.lower():  # carbon case and rubber strap, as M_SV_Accessory's watch instance
        bsdf.inputs["Metallic"].default_value = 0.0
        bsdf.inputs["Roughness"].default_value = 0.35
        return
    if "jewel" in mat.name.lower():
        if tex is None:
            bsdf.inputs["Base Color"].default_value = (0.92, 0.92, 0.95, 1)
        hj.ice(mat)
        return
    if tex is None:
        return
    im = tex.image
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    rgb = px.reshape(h, w, 4)[..., :3]
    srgb = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * np.power(np.clip(rgb, 0, 1), 1 / 2.4) - 0.055)
    mask = hp.skin_alpha(srgb * 255).astype(np.float32) / 255
    mask = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).resize((w // 4, h // 4))
                      .resize((w, h), Image.BILINEAR), np.float32) / 255
    mi = bpy.data.images.new(f"{mat.name}_skin", w, h)
    mi.colorspace_settings.name = "Non-Color"
    mi.pixels.foreach_set(np.dstack([mask, mask, mask, np.ones_like(mask)]).ravel())
    mt = nt.nodes.new("ShaderNodeTexImage")
    mt.image = mi
    for s in ("Subsurface Weight", "Subsurface"):
        if s in bsdf.inputs:
            nt.links.new(mt.outputs["Color"], bsdf.inputs[s])
            break
    if "Subsurface Radius" in bsdf.inputs:
        bsdf.inputs["Subsurface Radius"].default_value = (1.0, 0.35, 0.2)
    if "Subsurface Scale" in bsdf.inputs:
        bsdf.inputs["Subsurface Scale"].default_value = 0.012
    mr = nt.nodes.new("ShaderNodeMapRange")
    nt.links.new(mt.outputs["Color"], mr.inputs["Value"])
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.8, 0.45
    nt.links.new(mr.outputs["Result"], bsdf.inputs["Roughness"])


def stage(sc):
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.012, 0.012, 0.018, 1)
    for loc, en, col, size in (((2.2, -3.2, 3.6), 1400, (1.0, 0.92, 0.82), 1.6),   # key: warm follow spot
                               ((-2.6, -2.2, 2.0), 350, (0.8, 0.85, 1.0), 2.5),    # fill
                               ((-2.0, 2.8, 3.0), 1600, (0.95, 0.2, 0.75), 1.0),   # rim: magenta wash
                               ((2.4, 2.6, 2.6), 1300, (0.2, 0.55, 1.0), 1.0),     # rim: blue wash
                               ((1.2, -3.0, 2.4), 300, (1.0, 1.0, 1.0), 0.03)):    # a hard beam light: stone glints
        lt = bpy.data.lights.new("k", "AREA")
        lt.energy, lt.size, lt.color = en, size, col
        o = bpy.data.objects.new("k", lt)
        o.location = loc
        o.rotation_euler = (Vector((0, 0, 1.1)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(o)
    floor = bpy.data.meshes.new("floor")
    floor.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    fo = bpy.data.objects.new("floor", floor)
    fm = bpy.data.materials.new("floor")
    fm.use_nodes = True
    fb = fm.node_tree.nodes["Principled BSDF"]
    fb.inputs["Base Color"].default_value = (0.02, 0.02, 0.022, 1)
    fb.inputs["Roughness"].default_value = 0.25
    floor.materials.append(fm)
    sc.collection.objects.link(fo)
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 64
    sc.cycles.use_denoising = True
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    fbx, anims, out = argv[0], Path(argv[1]), argv[2]
    shots = [a.split(":") for a in argv[3:]]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = rr.load_rig(fbx)
    for m in bpy.data.materials:
        if m.use_nodes:
            skin_shading(m)
    sc = bpy.context.scene
    stage(sc)
    arm = rig.arm
    acts = {}
    for clip, _ in shots:
        f = next(anims.glob(f"A_*_{clip}.fbx"))
        acts[clip] = rr.apply_clip(rig, rr.retarget(rig, f, in_place=False), clip)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    head = (arm.matrix_world @ arm.data.bones["head"].head_local).z
    frames = [("front", None, 1, (0.5, -4.0, 1.15), (0, 0, 0.95), 50),
              ("back", None, 1, (-0.5, 4.0, 1.15), (0, 0, 0.95), 50),
              ("face", None, 1, (0.25, -1.2, head + 0.06), (0, 0, head - 0.02), 85)]
    if any("jewel" in m.name.lower() for m in bpy.data.materials):
        frames.append(("chest", None, 1, (0.1, -0.85, head - 0.12), (0, 0, head - 0.24), 70))
    if "M_Watch" in bpy.data.materials:  # the left wrist, from the back of the hand (dial side)
        mw = arm.matrix_world
        el, wr, th = (np.array(mw @ arm.data.bones[b].head_local) for b in ("lowerarm_l", "hand_l", "thumb_01_l"))
        a = (wr - el) / np.linalg.norm(wr - el)
        t = th - wr - a * ((th - wr) @ a)
        dors = -np.cross(a, t / np.linalg.norm(t))
        at = wr - a * 0.03
        eye = at + dors * 0.32 + a * 0.08 + np.array([0, 0, 0.06])
        frames.append(("wrist", None, 1, tuple(eye), tuple(at), 85))
    frames += [(c.lower(), c, int(fr), (0.6, -4.2, 1.1), None, 50) for c, fr in shots]
    paths = []
    for label, clip, fr, eye, tgt, lens in frames:
        if clip:
            arm.animation_data.action = acts[clip]
            if getattr(acts[clip], "slots", None):
                arm.animation_data.action_slot = acts[clip].slots[0]
        elif arm.animation_data:
            arm.animation_data.action = None
            for pb in arm.pose.bones:
                pb.matrix_basis.identity()
        sc.frame_set(fr)
        hips = arm.matrix_world @ arm.pose.bones["pelvis"].head
        t = Vector(tgt) if tgt else Vector((hips.x, hips.y, 0.95))
        e = Vector(eye) + (Vector((hips.x, hips.y, 0)) if clip else Vector())
        cam.location = e
        cam.rotation_euler = (t - e).to_track_quat("-Z", "Y").to_euler()
        cam.data.lens = lens
        sc.render.resolution_x, sc.render.resolution_y = (800, 800) if label in ("face", "chest", "wrist") else (600, 1000)
        sc.render.filepath = f"{out}_{label}.png"
        bpy.ops.render.render(write_still=True)
        paths.append(sc.render.filepath)
    ims = [Image.open(p).convert("RGB") for p in paths]
    ims = [i.resize((int(i.width * 1000 / i.height), 1000)) for i in ims]
    sheet = Image.new("RGB", (sum(i.width for i in ims), 1000))
    x = 0
    for i in ims:
        sheet.paste(i, (x, 0))
        x += i.width
    sheet.save(f"{out}_sheet.png")
    print(f"preview: {out}_sheet.png")


if __name__ == "__main__":
    main()
