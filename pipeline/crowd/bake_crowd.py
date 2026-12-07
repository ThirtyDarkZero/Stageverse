"""Bake the stadium crowd, moving with Rob's Mixamo crowd moves, to vertex animation textures (VAT) so Unreal 5.3 can
draw 100,000+ of them as instanced static meshes (no Nanite, no skeletal meshes).

Who is in it (Rob, 2026-12-06):
  - the men: City Sample fans dressed for a night out (shirts, knits, slacks, dark denim, dress shoes), each with a
    photo-scanned head;
  - the women: every one on the figure of our dancers, with a photo-scanned head, in a concert outfit (women.py).
    The dancers' rigged models are passed with --figures and stay out of the repo, like the Mixamo moves.

For each fan variant it writes, into unreal/SourceArt/Crowd/Baked/:
  SM_Crowd_<id>_LOD0..2.fbx  the fan in the rest pose (Unreal: 1 unit = 1 cm, facing +Y). UV channel 1 holds each
                             vertex's VAT address (U = column, V = row within a frame), LOD1/2 borrow their nearest
                             LOD0 vertex's address so every LOD shares one pair of textures.
  T_Crowd_<id>_Pos.exr       RGB = offset from the rest pose in Unreal cm (half float), one block of rows per frame.
  T_Crowd_<id>_Nrm.png       RGB = vertex normal * 0.5 + 0.5 in Unreal space, same layout.
and crowd_bake.json: the clips (start frame, frames, seconds, energy band), every variant's files, material slots
(each slot's name and its role for colouring) and rest bounds (Unreal checks its axes against them).

Clips are laid out the same in every variant, so one material reads any of them: frame k of clip c sits at rows
(start_c + k) * R .. (start_c + k) * R + R - 1, R = rows per frame. Bands: 0 calm (walk-in, ballads), 1 groove,
2 cheer, 3 peak (drops, big hits); the crowd material picks a clip from the show's energy.

Run with a Python that has bpy (Blender as a module):
    python pipeline/crowd/bake_crowd.py --moves <folder of Mixamo FBX> --figures <folder with the dancers' d1_rig.fbx,
        d2_rig.fbx> --work /tmp/crowd_work [--only M01 F03] [--preview DIR]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector, kdtree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import women  # noqa: E402  (the crowd women: dancers' figures in concert outfits)

REPO = HERE.parents[1]
MOTION = REPO / "pipeline/motion"
CS = REPO / "unreal/SourceArt/Crowd/CitySample"
SCANS = REPO / "unreal/SourceArt/Crowd/Scanned3DPeoplePack"
OUT = REPO / "unreal/SourceArt/Crowd/Baked"
W = 2048              # VAT width (vertices per row)
FPS = 15              # baked frames per second (the material blends between frames)
LODS = (3500, 1100, 350)  # target vertices per LOD

# Mixamo file stem -> (clip, energy band). The bake keeps this order.
CLIPS = {
    "Happy": ("Happy", 0), "crowd Dancing": ("Sway", 0),
    "Clapping 1": ("Clap", 1), "Dancing 2": ("Bop", 1),
    "Cheering 2": ("CheerB", 2), "Excited": ("Excited", 2),
    "Cheering 1": ("ArmsUp", 3), "Joyful Jump": ("Jump", 3),
}
# Left out: "Standing Cheering 1/2" (the same file twice) and "Fist Pump" spend half their length crouched, which
# reads as fans sitting on air in the stands.

# The men (City Sample): id, body, top, bottom, shoes. A night out: button-downs, open shirts over a tee, roll
# necks and knits, slacks and long dark jeans, loafers and oxfords.
VARIANTS = [
    ("M01", "m_tal_nrw", "buttonDown", "slacks_belt", "loafers"),
    ("M02", "m_tal_nrw", "buttonOpen", "jeansLong", "oxfords"),
    ("M03", "m_tal_ovw", "buttonDown", "jeansLong_belt", "loafers"),
    ("M04", "m_tal_ovw", "turtleneck", "slacks", "oxfords"),
    ("M05", "m_tal_unw", "buttonDown", "slacks", "loafers"),
    ("M06", "m_tal_unw", "buttonOpen", "jeansLong_belt", "loafers"),
    ("M07", "m_tal_nrw", "turtleneck", "slacks_belt", "oxfords"),
    ("M08", "m_tal_ovw", "crewneck", "slacks", "loafers"),
]
# scanned people (Scanned 3D People pack), whose heads the fans wear: first name -> sex
SCANNED = {"sophia": "f", "claudia": "f", "carla": "f", "manuel": "m", "nathan": "m", "eric": "m"}
# hair shells, used only when no scanned heads are available (test bakes)
HELMETS = {"m": ["Hair_S_CurlyFade_Helmet_LOD5", "Hair_S_AfroFade_Helmet_LOD5", "Hair_S_HairLoss_Helmet_LOD5",
                 "Hair_M_SideSweptFringe_Mesh_LOD5"],
           "f": ["Hair_S_LowPonytail_Helmet_LOD5", "Hair_M_BobCurly_Helmet_LOD5", "Hair_S_Updo_Helmet_LOD5",
                 "Hair_S_Coil_Helmet_LOD5", "Hair_S_Pixie_Mesh_LOD5", "Hair_S_PulledBack_Helmet_LOD5"]}
ROLES = (("w_top", "wtop"), ("w_bottom", "wbottom"), ("w_denim", "wdenim"), ("w_outer", "wouter"), ("w_shoes", "wshoes"),
         ("socks", "socks"), ("belt", "belt"), ("body", "skin"), ("hair", "hair"), ("beard", "hair"),
         ("mustache", "hair"), ("rp_", "scan"), ("loafers", "shoes"), ("oxfords", "shoes"), ("flats", "shoes"),
         ("jeans", "bottom"), ("slacks", "bottom"), ("skirt", "bottom"), ("jacket", "outer"), ("buttonopen", "outer"))


# Where a head meets a bare neck (the women): a plane under the jaw, just under the chin and rising to the nape,
# given from the tip of the chin. The scanned head is kept above it, the body's own neck below it.
JAW_SLOPE = 0.35


def jaw_plane(chin):
    """(point, normal up) of the plane under the jaw of a head whose chin is at chin (front is -Y)."""
    return Vector((chin.x, chin.y + 0.02, chin.z - 0.016)), Vector((0.0, -JAW_SLOPE, 1.0)).normalized()


def chin_tip(points, x, neck):
    """The chin, read off the front profile of the centre line from under the base of the neck up: where the
    profile first runs 3 cm forward of the hollow of the throat is the underside of the chin. Returns the point
    1.2 cm above that, as far forward as the chin gets."""
    step, z0 = 0.006, neck.z - 0.03
    front = {}
    for p in points:
        if z0 <= p.z < z0 + 0.20 and abs(p.x - x) < 0.02 and p.y < neck.y:
            k = int((p.z - z0) / step)
            front[k] = min(front.get(k, 1e9), p.y)
    ks = sorted(front)
    if len(ks) < 8:
        raise RuntimeError("no chin found")
    throat = max(front[k] for k in ks if k * step < 0.09)
    under = next((k for k in ks if front[k] < throat - 0.03), None)
    if under is None:
        raise RuntimeError("no chin found")
    return Vector((x, min(front[k] for k in ks if under <= k <= under + 5), z0 + under * step + 0.012))


def run(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(map(str, cmd[:3]))} failed:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return r.stdout


def role_of(slot):
    s = slot.lower()
    for key, role in ROLES:
        if key in s:
            return role
    return "top"


# ---------------- clips ----------------
def prepare_clips(moves: Path, work: Path, rigs: dict[str, Path]) -> dict[str, dict[str, Path]]:
    """Mixamo FBX -> pose landmarks (once) -> each body rig's clip FBX (cached in work)."""
    files = {p.stem: p for p in moves.rglob("*.fbx")}
    out: dict[str, dict[str, Path]] = {}
    for stem, (clip, _band) in CLIPS.items():
        if stem not in files:
            raise SystemExit(f"missing Mixamo move: {stem}.fbx in {moves}")
        poses = work / f"crowd_{clip}.json"
        if not poses.exists():
            print(run([sys.executable, "-I", MOTION / "glb_anim_to_fbx.py", "--glb", files[stem], "--fbx",
                       work / f"crowd_{clip}_raw.fbx", "--poses", poses, "--sidecar", work / "crowd_clips.json",
                       "--kind", "idle", "--in-place", "--loop"]).strip().splitlines()[-1])
        for body, rig in rigs.items():
            fbx = work / f"A_{body}_{clip}.fbx"
            if not fbx.exists():
                run([sys.executable, "-I", MOTION / "retarget_meshy.py", "--map", "ue", "--rig", rig, "--poses", poses,
                     "--out", fbx, "--name", clip, "--loop-frames", "8"])
            out.setdefault(body, {})[clip] = fbx
        print(f"clip {clip}: {len(rigs)} rigs")
    return out


# ---------------- scene helpers ----------------
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_fbx(path: Path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path), ignore_leaf_bones=False)
    return [o for o in bpy.data.objects if o not in before]


def main_armature(objs):
    arms = [o for o in objs if o.type == "ARMATURE"]
    return max(arms, key=lambda o: len(o.data.bones)) if arms else None


def bind(mesh_obj, arm):
    for m in mesh_obj.modifiers:
        if m.type == "ARMATURE":
            m.object = arm
    if not any(m.type == "ARMATURE" for m in mesh_obj.modifiers):
        mod = mesh_obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm


def keep_world(o, parent):
    mw = o.matrix_world.copy()
    o.parent = parent
    o.matrix_world = mw


def drop(objs):
    for o in objs:
        if o.name in bpy.data.objects:
            bpy.data.objects.remove(o, do_unlink=True)


def bone_world(arm, name):
    return arm.matrix_world @ arm.data.bones[name].head_local


def drop_stitching(o):
    """Some shirts carry thousands of loose stitch cards (a few vertices each): at crowd detail they cannot be
    thinned and starve the rest of the mesh, so they go."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(o.data)
    left, small = set(bm.verts), []
    while left:
        todo, part = [left.pop()], []
        while todo:
            v = todo.pop()
            part.append(v)
            for e in v.link_edges:
                w = e.other_vert(v)
                if w in left:
                    left.discard(w)
                    todo.append(w)
        if len(part) < 30:
            small.append(part)
    if len(small) > 100:
        bmesh.ops.delete(bm, geom=[v for part in small for v in part], context="VERTS")
        bm.to_mesh(o.data)
        print(f"  {o.name}: {len(small)} loose stitch cards dropped")
    bm.free()


def add_piece(path: Path, arm):
    objs = import_fbx(path)
    meshes = [o for o in objs if o.type == "MESH"]
    for o in meshes:
        keep_world(o, None)
        bind(o, arm)
        drop_stitching(o)
    drop([o for o in objs if o.type != "MESH"])
    return meshes


def rigid(o, arm, bone):
    """A static piece (hair shell) that follows one bone."""
    keep_world(o, None)
    vg = o.vertex_groups.new(name=bone)
    vg.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
    bind(o, arm)


def scanned_head(path: Path, arm, chin=None):
    """The head and neck of a scanned person, moved onto this fan's head bone, following head/neck_01.
    chin (bare shoulders: the women) = where the tip of the chin goes: then only the head is taken, cut under the
    jaw and closed there with skin, and set chin to chin; the scan's neck and collar stay behind."""
    collar = chin is None
    objs = import_fbx(path)
    src = main_armature(objs)
    meshes = [o for o in objs if o.type == "MESH"]
    if not src or not meshes:
        drop(objs)
        raise RuntimeError(f"{path.name}: no rigged mesh")
    m = max(meshes, key=lambda o: len(o.data.vertices))
    src_head = src.matrix_world @ src.data.bones["head"].head_local
    neck = src.matrix_world @ src.data.bones["neck_01"].head_local
    keep_world(m, None)
    drop([o for o in objs if o is not m])
    # everything above a cut just over the neck bone (face, ears, hair; the shirt collar stays below). Cutting by
    # height, not by bone weights: the scans weight parts of the face to other bones.
    mw = m.matrix_world
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(m.data)
    if collar:
        def wanted(p):
            if p.z >= neck.z + 0.05:                    # the head, face and jaw
                return (p.xy - src_head.xy).length < 0.25
            if p.z < neck.z - 0.05:
                return False
            t = (p.z - neck.z) / max(src_head.z - neck.z, 1e-6)
            axis = neck.xy.lerp(src_head.xy, max(0.0, min(1.0, t)))
            return (p.xy - axis).length < 0.075            # the neck, not the collar or the shoulders around it
        keep = {v.index for v in m.data.vertices if wanted(mw @ v.co)}
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index not in keep], context="VERTS")
    else:
        # bare shoulders: the head alone, cut cleanly along the jaw plane
        bm.transform(mw)
        m.matrix_world.identity()
        tip = chin_tip([v.co for v in bm.verts], src_head.x, neck)
        co, no = jaw_plane(tip)
        bmesh.ops.bisect_plane(bm, geom=list(bm.verts) + list(bm.edges) + list(bm.faces), dist=1e-5, plane_co=co,
                               plane_no=no, clear_inner=True, clear_outer=False)
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if (v.co.xy - src_head.xy).length >= 0.25], context="VERTS")
        # what the cut left besides the head (tips of the collar and the shoulders) goes: pieces that end below the ears
        left, low = set(bm.verts), []
        while left:
            todo, part = [left.pop()], []
            while todo:
                v = todo.pop()
                part.append(v)
                for e in v.link_edges:
                    o = e.other_vert(v)
                    if o in left:
                        left.discard(o)
                        todo.append(o)
            if max((v.co - co).dot(no) for v in part) < 0.03:      # a sliver along the cut
                low += part
        bmesh.ops.delete(bm, geom=low, context="VERTS")
        # close the cut under the jaw with a skin-coloured face (slot 1, added below)
        mid = Vector((tip.x, tip.y + 0.085))
        on = [v for v in bm.verts if abs((v.co - co).dot(no)) < 1e-4 and (v.co.xy - mid).length < 0.095]
        bmesh.ops.remove_doubles(bm, verts=on, dist=2e-4)
        rim = [e for e in bm.edges if e.is_boundary and all(abs((v.co - co).dot(no)) < 1e-4 and (v.co.xy - mid).length < 0.095
                                                            for v in e.verts)]
        cap = []
        if rim:
            hub = bm.verts.new(sum((v.co for e in rim for v in e.verts), Vector()) / (2 * len(rim)))
            uvl = bm.loops.layers.uv.verify()
            for e in rim:
                f = bm.faces.new((e.verts[0], e.verts[1], hub))
                f.normal_update()
                if f.normal.z > 0:
                    f.normal_flip()
                f.material_index = 1
                for lp in f.loops:      # a flat UV map of its own (Unreal warns on faces without one)
                    lp[uvl].uv = (0.5 + (lp.vert.co.x - hub.co.x) * 2.0, 0.5 + (lp.vert.co.y - hub.co.y) * 2.0)
                cap.append(f)
        print(f"  head {path.stem}: cut under the jaw, {len(rim)} rim edges closed with {len(cap)} faces")
        src_head = tip          # from here on the head is placed by its chin
    if not collar:
        m.data.materials.append(bpy.data.materials.get("Body") or bpy.data.materials.new("Body"))
    bm.to_mesh(m.data)
    bm.free()
    # scanned rig head bone -> this fan's head bone (the scans and City Sample are both real-scale people)
    off = (bone_world(arm, "head") if collar else chin) - src_head
    m.data.transform(m.matrix_world)
    m.matrix_world.identity()
    m.data.transform(Matrix.Translation(off))
    hcs, ncs = bone_world(arm, "head"), bone_world(arm, "neck_01")
    for g in list(m.vertex_groups):
        m.vertex_groups.remove(g)
    gh, gn = m.vertex_groups.new(name="head"), m.vertex_groups.new(name="neck_01")
    lower = 0.0
    if collar:
        # stretch the neck so the scan's neck base lands on this fan's neck base (the City Sample necks are longer)
        k = (hcs.z - ncs.z) / max(src_head.z - neck.z, 1e-6)
        if k > 1.35:   # past that a neck looks drawn out: sit the head lower instead
            lower = (hcs.z - ncs.z) - 1.35 * (src_head.z - neck.z)
            k = 1.35
        print(f"  head {path.stem}: neck stretch x{k:.2f}, head lowered {lower * 100:.1f} cm")
        top = hcs.z - lower
        for v in m.data.vertices:
            v.co.z -= lower
            if v.co.z < top:
                t = (top - v.co.z) * k
                f = min(1.0, (top - v.co.z) / max(src_head.z - neck.z, 1e-6))
                v.co.z = top - t
                v.co.x += (ncs.x - hcs.x) * f - (neck.x - src_head.x) * f
                v.co.y += (ncs.y - hcs.y) * f - (neck.y - src_head.y) * f
        hz = hcs.z
        for v in m.data.vertices:   # below the head bone the neck bends with neck_01, above it the head is rigid
            t = min(1.0, max(0.0, (v.co.z - (hz - 0.06)) / 0.06))
            gh.add([v.index], t, "REPLACE")
            if t < 1.0:
                gn.add([v.index], 1.0 - t, "REPLACE")
    else:
        gh.add(list(range(len(m.data.vertices))), 1.0, "REPLACE")    # the whole head moves as one with the jaw
    for mod in list(m.modifiers):
        m.modifiers.remove(mod)
    bind(m, arm)
    m["skin_rgb"] = skin_tone(m, path, hcs.z - lower) if collar else skin_tone(m, path, hcs.z, face=chin)
    return m


def skin_tone(m, path: Path, below_z, face=None):
    """Linear RGB of the scan's neck skin (median of its texture under the neck vertices), for the fan's hands.
    face = the head joint: read the face instead (cheeks to brow), for a body that shows a lot of skin."""
    tex = SCANS / "Textures" / (path.stem.replace("_ue4", "") + "_dif.png")
    uv = m.data.uv_layers[0] if m.data.uv_layers else None
    if not tex.exists() or uv is None:
        return [0.45, 0.3, 0.22]
    img = bpy.data.images.load(str(tex))
    w, h = img.size
    px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)
    bpy.data.images.remove(img)
    if face is None:
        neck = {v.index for v in m.data.vertices if v.co.z < below_z - 0.03}
    else:   # face = the chin: the forehead above it (the cheeks and mouth sit over dense inner geometry: teeth, eyes)
        neck = {v.index for v in m.data.vertices
                if face.z + 0.125 < v.co.z < face.z + 0.165 and v.co.y < face.y + 0.03 and abs(v.co.x - face.x) < 0.04}
    samples = [px[min(h - 1, int(l.uv[1] * h)), min(w - 1, int(l.uv[0] * w)), :3]
               for lp, l in zip(m.data.loops, uv.data) if lp.vertex_index in neck]
    if len(samples) < 10:
        print(f"  {path.stem}: only {len(samples)} skin samples, default tone")
        return [0.45, 0.3, 0.22]
    srgb = np.median(np.array(samples), 0)
    if face is not None:
        print(f"  {path.stem}: face tone from {len(samples)} samples, sRGB {[round(float(c), 2) for c in srgb]}")
    lin = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)
    return [round(float(c), 4) for c in lin]


def join(meshes, arm):
    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        # every piece keeps its first UV map only, named alike so the join lines them up
        while len(o.data.uv_layers) > 1:
            o.data.uv_layers.remove(o.data.uv_layers[-1])
        if o.data.uv_layers:
            o.data.uv_layers[0].name = "UVMap"
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.join()
    ob = bpy.context.view_layer.objects.active
    merge_slots(ob)
    arm_mods = [m for m in ob.modifiers if m.type == "ARMATURE"]
    for m in arm_mods[1:]:
        ob.modifiers.remove(m)
    return ob


def merge_slots(ob):
    """One slot per pack material: MI_loafers and MI_loafers.001 become one slot named MI_loafers."""
    me = ob.data
    base = [re.sub(r"\.\d{3}$", "", s.material.name) if s.material else f"slot{i}" for i, s in enumerate(ob.material_slots)]
    first = {}
    for i, b in enumerate(base):
        first.setdefault(b, i)
    keep = sorted(first.values())
    new_index = {old: k for k, old in enumerate(keep)}
    remap = np.array([new_index[first[b]] for b in base], np.int32)
    mi = np.empty(len(me.polygons), np.int32)
    me.polygons.foreach_get("material_index", mi)
    mats = [ob.material_slots[i].material for i in keep]
    me.materials.clear()          # (this resets every face to slot 0, so the faces are set after)
    for b, m in zip([base[i] for i in keep], mats):
        if m is None:
            m = bpy.data.materials.new(b)
        m.name = b
        me.materials.append(m)
    me.polygons.foreach_set("material_index", remap[mi])
    me.update()


def drop_loose(ob):
    """Vertices and edges no face uses. Thinning a mesh of many small pieces (buttons, belt loops, collar tips)
    collapses the smallest of them to bare points; left in, they count toward the target and the body's real faces
    are thinned again and again to make up for them."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def decimate(ob, target):
    drop_loose(ob)
    n = len(ob.data.vertices)
    if n <= target:
        return
    bpy.context.view_layer.objects.active = ob
    for _ in range(6):
        n = len(ob.data.vertices)
        if n <= target * 1.08:
            break
        mod = ob.modifiers.new("Decimate", "DECIMATE")
        mod.ratio = max(0.01, target / n)
        mod.use_collapse_triangulate = True
        while ob.modifiers[0].name != mod.name:
            bpy.ops.object.modifier_move_up(modifier=mod.name)
        bpy.ops.object.modifier_apply(modifier=mod.name)
        drop_loose(ob)


def world_coords(ob, evaluated=True):
    if evaluated:
        dg = bpy.context.evaluated_depsgraph_get()
        e = ob.evaluated_get(dg)
        me = e.to_mesh()
    else:
        me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", co)
    nr = np.empty(n * 3, np.float32)
    me.vertex_normals.foreach_get("vector", nr)
    if evaluated:
        e.to_mesh_clear()
    M = np.array(ob.matrix_world, np.float32)
    co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    R = M[:3, :3] / np.linalg.norm(M[:3, :3], axis=0)
    nr = nr.reshape(-1, 3) @ R.T
    nr /= np.maximum(np.linalg.norm(nr, axis=1, keepdims=True), 1e-8)
    return co, nr


def to_ue(v):
    """Blender world metres -> Unreal cm (the production FBX export convention: -Y forward, Z up)."""
    return np.stack([v[:, 0], -v[:, 1], v[:, 2]], 1)


def load_action(path: Path):
    objs = import_fbx(path)
    arm = main_armature(objs)
    act = arm.animation_data.action if arm and arm.animation_data else None
    drop(objs)
    if act is None:
        raise RuntimeError(f"{path.name}: no animation")
    bags = [cb.fcurves for lay in getattr(act, "layers", []) for st in lay.strips for cb in st.channelbags] or [act.fcurves]
    for fcs in bags:
        for fc in [f for f in fcs if not f.data_path.startswith("pose.bones")]:
            fcs.remove(fc)
    return act


def play(arm, act):
    ad = arm.animation_data_create()
    ad.action = act
    if hasattr(ad, "action_slot") and getattr(act, "slots", None):
        ad.action_slot = act.slots[0]


def save_image(path: Path, px: np.ndarray, exr: bool):
    """px: H x W x 4, row 0 = top of the image (Unreal's V = 0). EXR: half float, raw values; PNG: 8 bit, raw."""
    h, w = px.shape[:2]
    img = bpy.data.images.new(path.stem, w, h, alpha=True, float_buffer=exr)
    img.colorspace_settings.name = "Non-Color"
    img.alpha_mode = "STRAIGHT"
    img.pixels.foreach_set(np.ascontiguousarray(px[::-1]).astype(np.float32).ravel())
    img.update()
    if exr:  # half float, ZIP: written through the render settings (Image.save writes 32-bit RLE)
        scn = bpy.context.scene
        st = scn.render.image_settings
        st.file_format, st.color_depth, st.exr_codec, st.color_mode = "OPEN_EXR", "16", "ZIP", "RGB"
        scn.view_settings.view_transform = "Standard"
        scn.view_settings.look = "None"
        scn.view_settings.exposure, scn.view_settings.gamma = 0.0, 1.0
        img.save_render(str(path), scene=scn)
    else:
        img.filepath_raw = str(path)
        img.file_format = "PNG"
        img.save()
    bpy.data.images.remove(img)
    # read back: a VAT that saved wrong would animate nothing in Unreal
    chk = bpy.data.images.load(str(path))
    got = np.array(chk.pixels[:], np.float32).reshape(h, w, 4)[::-1]
    bpy.data.images.remove(chk)
    err = float(np.abs(got[..., :3] - px[..., :3]).max())
    if err > (0.06 if exr else 0.01):
        raise RuntimeError(f"{path.name}: saved values differ from the bake by {err:.3f}")


def export_mesh(ob, path: Path, uv_addr):
    """Rest-pose mesh (no armature) with the VAT address in a second UV map."""
    me = ob.data
    uv = me.uv_layers.get("VAT") or me.uv_layers.new(name="VAT")
    li = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", li)
    uv.data.foreach_set("uv", uv_addr[li].astype(np.float32).ravel())
    bpy.ops.object.select_all(action="DESELECT")
    ob.select_set(True)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True, axis_forward="-Y", axis_up="Z",
                             mesh_smooth_type="EDGE", add_leaf_bones=False, path_mode="RELATIVE", embed_textures=False,
                             use_mesh_modifiers=False, bake_anim=False)


def address(idx):
    """VAT address of vertex idx: U = column, V = row within the frame. Unreal flips V on FBX import, so V is
    stored as 1 - row and reads back as the row."""
    return np.stack([idx % W, 1 - idx // W], 1).astype(np.float32)


# ---------------- variants ----------------
def build_variant(vid, body, top, bottom, shoes, head, hair, clips_by_rig, sex):
    reset()
    objs = import_fbx(CS / ("Male" if sex == "m" else "Female") / f"{body}_body.fbx")
    arm = main_armature(objs)
    meshes = [o for o in objs if o.type == "MESH"]
    keep_world(arm, None)
    for o in meshes:
        keep_world(o, None)
        bind(o, arm)
    drop([o for o in objs if o.type != "MESH" and o is not arm])
    folder = CS / ("Male" if sex == "m" else "Female")
    for piece in (top, bottom, shoes):
        meshes += add_piece(folder / f"{body}_{piece}.fbx", arm)
    skin = None
    if head:
        hm = scanned_head(head, arm)
        skin = list(hm["skin_rgb"])
        print(f"  skin {[round(c, 3) for c in skin]}")
        meshes.append(hm)
    elif hair:
        hobjs = import_fbx(CS / "Hair" / f"{hair}.fbx")
        for o in hobjs:
            if o.type == "MESH":
                rigid(o, arm, "head")
                meshes.append(o)
        drop([o for o in hobjs if o.type != "MESH"])
    ob = join(meshes, arm)
    ob.name = f"SM_Crowd_{vid}"
    if skin:
        ob["skin_rgb"] = skin
    return arm, ob


def bake(vid, arm, ob, clip_files, out: Path, preview: Path | None):
    """Decimate, sample every clip, write LOD meshes and the VAT pair. Returns the variant's manifest row."""
    scn = bpy.context.scene
    decimate(ob, LODS[0])
    # rest pose, world metres
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    rest, rest_n = world_coords(ob)
    arm.data.pose_position = "POSE"
    n = len(rest)
    R = (n + W - 1) // W
    frames, table = [], []
    for clip, path in clip_files.items():
        act = load_action(path)
        play(arm, act)
        f0, f1 = act.frame_range
        src_fps = scn.render.fps / scn.render.fps_base
        step = src_fps / FPS
        ts = np.arange(f0, f1 - 1e-3, step)
        start = len(frames)
        for t in ts:
            scn.frame_set(int(t), subframe=float(t - int(t)))
            co, nr = world_coords(ob)
            frames.append((co - rest, nr))
        table.append({"clip": clip, "start": start, "frames": len(ts), "seconds": round(len(ts) / FPS, 3)})
    H = len(frames) * R
    if H > 8192:
        raise RuntimeError(f"{vid}: {H} rows is over 8192; bake fewer clips or lower FPS")
    pos = np.zeros((H, W, 4), np.float32)
    nrm = np.zeros((H, W, 4), np.float32)
    idx = np.arange(n)
    rows, cols = idx // W, idx % W
    for k, (d, nr) in enumerate(frames):
        pos[k * R + rows, cols, :3] = to_ue(d) * 100.0
        pos[k * R + rows, cols, 3] = 1.0
        nrm[k * R + rows, cols, :3] = to_ue(nr) * 0.5 + 0.5
        nrm[k * R + rows, cols, 3] = 1.0
    save_image(out / f"T_Crowd_{vid}_Pos.exr", pos, True)
    save_image(out / f"T_Crowd_{vid}_Nrm.png", nrm, False)
    # meshes: drop the armature, freeze the rest pose in world metres
    play(arm, bpy.data.actions.new("none"))
    arm.data.pose_position = "REST"
    for m in list(ob.modifiers):
        ob.modifiers.remove(m)
    ob.parent = None
    ob.data.transform(ob.matrix_world)
    ob.matrix_world.identity()
    ue = to_ue(rest) * 100.0
    lods = []
    export_mesh(ob, out / f"SM_Crowd_{vid}_LOD0.fbx", address(idx))
    lods.append({"file": f"SM_Crowd_{vid}_LOD0.fbx", "vertices": n})
    kd = kdtree.KDTree(n)
    for i, p in enumerate(rest):
        kd.insert(Vector(p), i)
    kd.balance()
    for lod, target in enumerate(LODS[1:], 1):
        cp = ob.copy()
        cp.data = ob.data.copy()
        bpy.context.scene.collection.objects.link(cp)
        decimate(cp, target)
        co = np.empty(len(cp.data.vertices) * 3, np.float32)
        cp.data.vertices.foreach_get("co", co)
        near = np.array([kd.find(Vector(p))[1] for p in co.reshape(-1, 3)])
        name = f"SM_Crowd_{vid}_LOD{lod}.fbx"
        export_mesh(cp, out / name, address(near))
        lods.append({"file": name, "vertices": len(cp.data.vertices)})
        bpy.data.objects.remove(cp, do_unlink=True)
    slots = [s.material.name if s.material else f"slot{i}" for i, s in enumerate(ob.material_slots)]
    if preview:
        render_preview(vid, ob, frames, table, rest, preview)
    return {"id": vid, "lods": lods, "pos": f"T_Crowd_{vid}_Pos.exr", "nrm": f"T_Crowd_{vid}_Nrm.png", "rowsPerFrame": R,
            "height": H, "slots": [{"name": s, "role": role_of(s)} for s in slots],
            "boundsUE_cm": [[round(float(v), 1) for v in ue.min(0)], [round(float(v), 1) for v in ue.max(0)]],
            "skinRGB": list(ob["skin_rgb"]) if "skin_rgb" in ob else None, "skinExact": bool(ob.get("skin_exact", False)),
            "maxOffset_cm": round(float(max(np.abs(d).max() for d, _ in frames) * 100.0), 1), "clips": table}


def render_preview(vid, ob, frames, table, rest, folder: Path):
    """One frame from the middle of each clip, rebuilt from the baked offsets (what Unreal will draw)."""
    import bmesh  # noqa: F401
    folder.mkdir(parents=True, exist_ok=True)
    scn = bpy.context.scene
    scn.render.engine = "CYCLES"
    scn.cycles.device = "CPU"
    scn.cycles.samples = 8
    scn.render.resolution_x, scn.render.resolution_y = 220, 400
    scn.render.image_settings.file_format = "PNG"
    scn.render.image_settings.color_management = "FOLLOW_SCENE"
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[1].default_value = 1.2
    scn.world = w
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scn.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2.4
    cam.location = (1.2, -6, 1.05)
    cam.rotation_euler = (math.radians(88), 0, math.radians(11))
    scn.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (math.radians(55), 0, math.radians(-25))
    scn.collection.objects.link(sun)
    for i, s in enumerate(ob.material_slots):
        m = bpy.data.materials.new(f"prev{i}")
        m.diffuse_color = {"skin": (0.62, 0.42, 0.32, 1), "scan": (0.6, 0.45, 0.38, 1), "hair": (0.05, 0.04, 0.03, 1),
                           "bottom": (0.1, 0.16, 0.3, 1), "shoes": (0.05, 0.05, 0.05, 1),
                           "outer": (0.35, 0.33, 0.3, 1), "wtop": (0.8, 0.02, 0.22, 1), "wbottom": (0.02, 0.02, 0.02, 1),
                           "wdenim": (0.16, 0.26, 0.42, 1), "wouter": (0.8, 0.8, 0.78, 1), "wshoes": (0.02, 0.02, 0.02, 1)}.get(role_of(s.material.name if s.material else ""), (0.5, 0.06, 0.06, 1))
        m.use_nodes = True
        m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = m.diffuse_color
        s.material = m
    shots = []
    co0 = np.empty(len(ob.data.vertices) * 3, np.float32)
    ob.data.vertices.foreach_get("co", co0)
    for row in table:
        k = row["start"] + row["frames"] // 2
        ob.data.vertices.foreach_set("co", (rest + frames[k][0]).astype(np.float32).ravel())
        ob.data.update()
        p = folder / f"{vid}_{row['clip']}.png"
        scn.render.filepath = str(p)
        bpy.ops.render.render(write_still=True)
        shots.append(p)
    ob.data.vertices.foreach_set("co", co0)
    print("PREVIEW", vid, " ".join(str(p) for p in shots))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--moves", required=True, type=Path, help="folder with Rob's Mixamo FBX (kept out of the repo)")
    ap.add_argument("--figures", type=Path, help="folder with the dancers' rigged models (kept out of the repo)")
    ap.add_argument("--work", type=Path, default=Path("/tmp/crowd_work"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--preview", type=Path)
    ap.add_argument("--no-scans", action="store_true", help="test bake of the men: hair shells instead of scanned heads")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    a.work.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    people = {} if a.no_scans else {re.match(r"rp_([a-z]+)_", p.name).group(1): p
                                     for p in sorted((SCANS / "People").glob("rp_*_rigged_*.fbx")) if "mobile" not in p.name.lower()}
    heads = {"m": [p for k, p in people.items() if SCANNED.get(k) == "m"], "f": [p for k, p in people.items() if SCANNED.get(k) == "f"]}
    rig_files = {body: CS / "Male" / f"{body}_body.fbx" for _v, body, *_ in VARIANTS}
    clips = {}
    man_path = OUT / "crowd_bake.json"
    man = json.loads(man_path.read_text()) if man_path.exists() and a.only else {"variants": []}
    done = {v["id"]: v for v in man["variants"]}
    jobs = []
    for k, (vid, body, top, bottom, shoes) in enumerate(VARIANTS):
        head = heads["m"][k % len(heads["m"])] if heads["m"] else None
        hair = None if head else HELMETS["m"][k % len(HELMETS["m"])]
        jobs.append((vid, lambda vid=vid, body=body, top=top, bottom=bottom, shoes=shoes, head=head, hair=hair:
                     build_variant(vid, body, top, bottom, shoes, head, hair, clips, "m"), body,
                     {"body": body, "top": top, "bottom": bottom, "shoes": shoes,
                      "head": head.stem if head else None, "hair": hair}))
    me = sys.modules[__name__]
    for k, vid in enumerate(sorted(women.LOOKS)):
        if a.only and vid not in a.only:
            continue
        if not a.figures or not heads["f"]:
            raise SystemExit(f"{vid}: the women need --figures (the dancers' rigged models) and the scanned heads")
        name, _hz, outfit = women.LOOKS[vid]
        head = heads["f"][k % len(heads["f"])]
        rig_files[f"w_{name}"] = a.figures / women.FIGURES[name]
        jobs.append((vid, lambda vid=vid, head=head: women.build(me, vid, a.figures, head), f"w_{name}",
                     {"figure": name, "outfit": [g[0] for g in outfit], "head": head.stem}))
    jobs = [j for j in jobs if not a.only or j[0] in a.only]
    clips = prepare_clips(a.moves, a.work, {j[2]: rig_files[j[2]] for j in jobs})
    for vid, make, rig, info in jobs:
        arm, ob = make()
        row = bake(vid, arm, ob, clips[rig], OUT, a.preview)
        row.update(info)
        done[vid] = row
        print(f"BAKED {vid}: {row['lods'][0]['vertices']} vertices, {row['height']} rows, slots {[s['name'] for s in row['slots']]}")
    old_clips = [{k: v for k, v in c.items() if k != "band"} for c in man.get("clips", [])]
    tables = {json.dumps(v["clips"]) for v in done.values() if "clips" in v} | ({json.dumps(old_clips)} if old_clips else set())
    if len(tables) > 1:
        raise SystemExit("clip layouts differ between variants (the crowd material reads one layout): rebake them all")
    first = {"clips": json.loads(next(iter(tables)))}
    man = {"about": "Baked stadium crowd (pipeline/crowd/bake_crowd.py): VAT offsets in Unreal cm, rest mesh facing +Y.",
           "width": W, "fps": FPS, "bands": {"0": "calm", "1": "groove", "2": "cheer", "3": "peak"},
           "clips": [dict(c, band=CLIPS[next(s for s, v in CLIPS.items() if v[0] == c["clip"])][1]) for c in first["clips"]],
           "variants": [{k: v for k, v in r.items() if k != "clips"} for _, r in sorted(done.items())]}
    man_path.write_text(json.dumps(man, indent=1) + "\n")
    print(f"{len(man['variants'])} variants -> {man_path}")


if __name__ == "__main__":
    main()
