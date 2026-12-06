"""Make the video's fan from the Hyper3D (Rodin Gen-2.5 High) model: a man in a relaxed black TDZ Golf polo and
black joggers that really fit, rigged by Rodin on the UE4-mannequin skeleton.

    python pipeline/band/build_fan_model.py -- [--src unreal/SourceArt/Fan/Source/Fan_Golf_Rodin.fbx] \
        [--tex unreal/SourceArt/Fan/Source/Fan_Golf_Rodin_diffuse.png] [--out unreal/SourceArt/Fan] \
        [--preview /tmp/fan_model.png]

Blender does the rest, with the store's own artwork:
  - scales him to 1.80 m, feet on the floor, root bone at the origin (he faces -Y like the scanned people, so the
    video's yaw maths is unchanged);
  - repaints the Rodin texture: the made-up chest print comes off and the real ones go on, projected from the
    product photos (content/band/kit/golf): the GOLF CLUB arch on the chest, TIME TO GOLF on the back;
  - retargets the fan's moves (the dancers' clips A_Dancer_<Clip>.fbx, rotation retarget) onto his own skeleton.

Writes SK_Fan_Golf.fbx (mesh + skeleton), T_Fan_Golf_Model.png and A_Fan_<Clip>.fbx. build_video.py imports them
when the video brief's fan block names "mesh" (content/video/preshow_dj.json).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Vector  # type: ignore
from PIL import Image

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "pipeline/motion"))
import retarget_rot as rr  # noqa: E402

DANCER_ANIMS = REPO / "unreal/SourceArt/Characters/Dancers/Anims"
KIT = REPO / "content/band/kit/golf"
CLIPS = ("IdleBreathe", "Walk", "ExcitedHype", "FistPump", "JoyJump", "HappyBounce")
HEIGHT = 1.80
# the product photos (500 px): collar top row, centre column, metres per pixel on him, and the print's box
PRINTS = {
    "front": {"photo": "polo_front.png", "cx": 250.0, "top": 90.0, "k": 0.0021, "box": (178, 168, 322, 412)},
    "back": {"photo": "polo_back.png", "cx": 250.0, "top": 90.0, "k": 0.0021, "box": (182, 140, 318, 292)},
}


def normalize(src):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(src))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next(o for o in bpy.data.objects if o.type == "MESH")
    zs = [(mesh.matrix_world @ v.co).z for v in mesh.data.vertices]
    s = HEIGHT / (max(zs) - min(zs))
    pel = arm.matrix_world @ arm.data.bones["pelvis"].head_local
    arm.scale = [c * s for c in arm.scale]
    arm.location = (arm.location - Vector((pel.x, pel.y, min(zs)))) * s
    bpy.context.view_layer.update()
    for o in (arm, mesh):
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.mode_set(mode="EDIT")
    root = arm.data.edit_bones["root"]
    root.head, root.tail = (0, 0, 0), (0, 0.25, 0)
    bpy.ops.object.mode_set(mode="OBJECT")
    zs = [(mesh.matrix_world @ v.co).z for v in mesh.data.vertices]
    print(f"fan: {max(zs) - min(zs):.3f} m tall, feet at {min(zs):.3f}")
    reweight(arm, mesh)
    return arm, mesh


def reweight(arm, mesh):
    """Rodin skins him to every bone, the root and the IK bones too (a whole patch of the polo front on ik_hand_r,
    thighs up to the chest). Nothing animates those in Unreal, so that cloth stayed behind when he moved. Skin him
    again with Blender's bone-heat weights on the body bones only."""
    for b in arm.data.bones:
        b.use_deform = not (b.name == "root" or b.name.startswith("ik_"))
    mesh.vertex_groups.clear()
    for m in list(mesh.modifiers):
        if m.type == "ARMATURE":
            mesh.modifiers.remove(m)
    mw = mesh.matrix_world.copy()
    mesh.parent = None
    mesh.matrix_world = mw
    bpy.ops.object.select_all(action="DESELECT")
    mesh.select_set(True)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
    empty = sum(1 for v in mesh.data.vertices if not v.groups)
    print(f"fan: re-skinned on {len(mesh.vertex_groups)} body bones, {empty} vertices left unweighted")


def texels(mesh, W, H, keep):
    """Rasterise the UV triangles kept by keep(centroid, normal): texel rows, cols, 3D positions and normals."""
    me = mesh.data
    me.calc_loop_triangles()
    uv = np.zeros(len(me.loops) * 2)
    me.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    co = np.zeros(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    M = np.array(mesh.matrix_world)
    co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    lt = me.loop_triangles
    tv = np.zeros(len(lt) * 3, dtype=np.int64)
    tl = np.zeros(len(lt) * 3, dtype=np.int64)
    lt.foreach_get("vertices", tv)
    lt.foreach_get("loops", tl)
    tv, tl = tv.reshape(-1, 3), tl.reshape(-1, 3)
    P = co[tv]
    n = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    sel = np.nonzero(keep(P.mean(1), n))[0]
    rows, cols, pos, nor = [], [], [], []
    for t in sel:
        q = uv[tl[t]] * (W, H)
        q[:, 1] = H - q[:, 1]
        c0, r0 = np.floor(q.min(0)).astype(int)
        c1, r1 = np.ceil(q.max(0)).astype(int)
        cc, rr_ = np.meshgrid(np.arange(c0, c1 + 1), np.arange(r0, r1 + 1))
        pts = np.stack([cc.ravel() + 0.5, rr_.ravel() + 0.5], 1)
        a, b, c = q
        d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(d) < 1e-12:
            continue
        w0 = ((b[1] - c[1]) * (pts[:, 0] - c[0]) + (c[0] - b[0]) * (pts[:, 1] - c[1])) / d
        w1 = ((c[1] - a[1]) * (pts[:, 0] - c[0]) + (a[0] - c[0]) * (pts[:, 1] - c[1])) / d
        w2 = 1 - w0 - w1
        ins = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not ins.any():
            continue
        w = np.stack([w0, w1, w2], 1)[ins]
        rows.append(rr_.ravel()[ins])
        cols.append(cc.ravel()[ins])
        pos.append(w @ P[t])
        nor.append(np.repeat(n[t][None], ins.sum(), 0))
    rows, cols = np.concatenate(rows), np.concatenate(cols)
    ok = (rows >= 0) & (rows < H) & (cols >= 0) & (cols < W)
    return rows[ok], cols[ok], np.concatenate(pos)[ok], np.concatenate(nor)[ok]


def paint(arm, mesh, tex_in, png_out):
    img = np.asarray(Image.open(tex_in).convert("RGB")).astype(np.float32)
    H, W = img.shape[:2]
    head = lambda b: (arm.matrix_world @ arm.data.bones[b].head_local)  # noqa: E731
    collar = head("neck_01").z
    pelvis = head("pelvis").z
    for side, sign in (("front", -1.0), ("back", 1.0)):
        cfg = PRINTS[side]
        keep = lambda c, n: (n[:, 1] * sign > 0.3) & (c[:, 2] > pelvis - 0.15) & (c[:, 2] < collar + 0.02) \
            & (np.abs(c[:, 0]) < 0.3)  # noqa: E731
        r, c, p, _ = texels(mesh, W, H, keep)
        px = img[r, c]
        lum = px.mean(1)
        fabric = np.median(px[lum < 60], 0) if (lum < 60).any() else np.array([30.0, 30.0, 30.0])
        # the made-up print off: anything brighter or more coloured than the fabric goes back to fabric
        sat = px.max(1) - px.min(1)
        chest = (p[:, 2] > pelvis + 0.02) & (p[:, 2] < collar - 0.06) & (np.abs(p[:, 0]) < 0.22)
        off = chest & ((lum > fabric.mean() + 25) | (sat > 30))
        img[r[off], c[off]] = fabric + (lum[off, None] - lum[off].mean()) * 0.05
        # the real print on, projected straight from the product photo (front seen from -Y, back from +Y)
        ph = np.asarray(Image.open(KIT / cfg["photo"]).convert("RGB")).astype(np.float32)
        x0, y0, x1, y1 = cfg["box"]
        ring = np.concatenate([ph[y0 - 6:y0 - 2, x0:x1], ph[y0:y1, x0 - 6:x0 - 2], ph[y0:y1, x1 + 2:x1 + 6]], None)
        shirt = np.median(ring.reshape(-1, 3), 0)  # the photo's shirt just around the print
        u = cfg["cx"] - sign * p[:, 0] / cfg["k"]
        v = cfg["top"] + (collar - p[:, 2]) / cfg["k"]
        inb = (u >= x0) & (u < x1) & (v >= y0) & (v < y1)
        ui, vi = u[inb].astype(int), v[inb].astype(int)
        src = ph[vi, ui]
        a = np.clip((np.abs(src - shirt).max(1) - 14) / 26, 0, 1)[:, None]
        rr_, cc = r[inb], c[inb]
        img[rr_, cc] = img[rr_, cc] * (1 - a) + src * a
        print(f"fan: {side} print on {int((a > 0.5).sum())} texels, {int(off.sum())} texels of the old print cleared")
    png_out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(png_out)
    return png_out


def look(mesh, png, normal=None):
    m = bpy.data.materials.new("Fan")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = bpy.data.images.load(str(png))
    nt.links.new(t.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.8
    if normal and Path(normal).exists():
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = bpy.data.images.load(str(normal))
        tn.image.colorspace_settings.name = "Non-Color"
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    mesh.data.materials.clear()
    mesh.data.materials.append(m)


def export_sk(arm, mesh, path):
    for o in bpy.context.view_layer.objects:
        o.select_set(o in (arm, mesh))
    mesh.name = "SK_Fan_Golf"
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True,
                             apply_scale_options="FBX_SCALE_ALL", object_types={"ARMATURE", "MESH"},
                             add_leaf_bones=False, bake_anim=False, path_mode="STRIP", embed_textures=False,
                             primary_bone_axis="Y", secondary_bone_axis="X")


def render(a, png, frames):
    """frames: [(label, clip or None, frame, camera side)]"""
    import math
    sc = bpy.context.scene
    w = bpy.data.worlds.new("w")
    sc.world = w
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.05, 0.05, 0.06, 1)
    sc.view_settings.view_transform = "AgX"
    for loc, en in (((2.5, -4, 3), 900), ((-3, -2, 2.5), 400), ((0, 4, 3), 600)):
        L = bpy.data.lights.new("k", "AREA")
        L.energy, L.size = en, 2
        lo = bpy.data.objects.new("k", L)
        lo.location = loc
        lo.rotation_euler = (Vector((0, 0, 1.0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
        sc.collection.objects.link(lo)
    sc.render.engine = "CYCLES"
    sc.cycles.samples = a.samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x, sc.render.resolution_y = 600, 1000
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    cam.data.lens = 50
    sc.camera = cam
    outs = []
    for label, act, f, side in frames:
        arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
        if act:
            arm.animation_data_create().action = act
            if getattr(act, "slots", None):
                arm.animation_data.action_slot = act.slots[0]
        elif arm.animation_data:
            arm.animation_data.action = None
            for pb in arm.pose.bones:
                pb.matrix_basis.identity()
        sc.frame_set(f)
        eye = Vector((0.6 * side, -4.2 * side, 1.1))
        cam.location = eye
        cam.rotation_euler = (Vector((0, 0, 0.95)) - eye).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = str(png.with_name(png.stem + f"_{label}.png"))
        bpy.ops.render.render(write_still=True)
        outs.append(sc.render.filepath)
    print("PREVIEW", outs, math.pi)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, default=REPO / "unreal/SourceArt/Fan/Source/Fan_Golf_Rodin.fbx")
    ap.add_argument("--tex", type=Path, default=REPO / "unreal/SourceArt/Fan/Source/Fan_Golf_Rodin_diffuse.png")
    ap.add_argument("--normal", type=Path, default=REPO / "unreal/SourceArt/Fan/Source/Fan_Golf_Rodin_normal.png")
    ap.add_argument("--out", type=Path, default=REPO / "unreal/SourceArt/Fan")
    ap.add_argument("--clips", nargs="*", default=list(CLIPS))
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--samples", type=int, default=24)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    arm, mesh = normalize(a.src)
    png = paint(arm, mesh, a.tex, a.out / "T_Fan_Golf_Model.png")
    sk = a.out / "SK_Fan_Golf.fbx"
    export_sk(arm, mesh, sk)
    # the moves, on his own skeleton (a fresh scene per clip: the rig as Unreal will see it)
    acts = {}
    for c in a.clips:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = rr.load_rig(sk)
        clip = rr.retarget(rig, DANCER_ANIMS / f"A_Dancer_{c}.fbx")
        rr.write_fbx(rig, clip, a.out / f"A_Fan_{c}.fbx", name=f"A_Fan_{c}")
        print(f"fan: A_Fan_{c} {len(clip.quat)} frames")
    if a.preview:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        rig = rr.load_rig(sk)
        look(rig.meshes[0], png, a.normal)
        for c in ("FistPump", "Walk"):
            if c in a.clips:
                acts[c] = rr.apply_clip(rig, rr.retarget(rig, DANCER_ANIMS / f"A_Dancer_{c}.fbx"), c)
        frames = [("front", None, 1, 1), ("back", None, 1, -1)]
        if "FistPump" in acts:
            frames.append(("fistpump", acts["FistPump"], 14, 1))
        if "Walk" in acts:
            frames.append(("walk", acts["Walk"], 10, 1))
        render(a, a.preview, frames)


if __name__ == "__main__":
    main()
