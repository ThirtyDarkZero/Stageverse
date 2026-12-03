"""Put a Meshy-rigged performer (Arizona Rae) on the UE4 mannequin skeleton the player and the scanned people use.

Why: the Meshy auto-rig has 24 bones and no fingers, and the old landmark retarget could only aim bones, so spins
lost the head's twist (her head ended up facing backwards) and hands were mitts. On the mannequin skeleton she gets
fingers, the same bone layout as every fan, the player and the scanned dancers, and real rotation-based mocap
(pipeline/motion/retarget_rot.py) plays on her exactly as recorded.

How:
- Bone layout: the template rig's bones (a scanned person, UE4 mannequin names and roll conventions, plus its face
  bones) are moved onto her joints. Body joints come from her Meshy bones; each hand (fingers) is the template's hand
  fitted to her hand mesh (length, direction and palm plane from the vertices her Meshy rig gives the hand); the
  face bones ride along with the head. Each bone keeps the template's twist and is swung to aim where hers do.
- Skin: her Meshy weights carried over bone for bone (Spine02 -> spine_01 ...). The hand weight is shared between
  the palm and the 15 finger bones by distance to each finger, so fingers curl; elbows and knees are smoothed a little.
- Export: FBX with embedded textures, armature at scale 1 (same settings as glb_to_fbx.py), facing Blender -Y.

    python pipeline/characters/rig_ue4.py --meshy SK_ArizonaRae.fbx --template rp_sophia_rigged_003_ue4.fbx \
        --out SK_ArizonaRae_UE4.fbx [--preview sheet.png]
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix, Vector  # type: ignore

# UE4 bone -> Meshy joint whose head it sits on
JOINT = {"pelvis": "Hips", "spine_01": "Spine02", "spine_02": "Spine01", "spine_03": "Spine", "neck_01": "neck",
         "head": "Head", "clavicle_l": "LeftShoulder", "upperarm_l": "LeftArm", "lowerarm_l": "LeftForeArm",
         "hand_l": "LeftHand", "clavicle_r": "RightShoulder", "upperarm_r": "RightArm", "lowerarm_r": "RightForeArm",
         "hand_r": "RightHand", "thigh_l": "LeftUpLeg", "calf_l": "LeftLeg", "foot_l": "LeftFoot", "ball_l": "LeftToeBase",
         "thigh_r": "RightUpLeg", "calf_r": "RightLeg", "foot_r": "RightFoot", "ball_r": "RightToeBase"}
# Meshy vertex group -> UE4 bone
WEIGHT = {"Hips": "pelvis", "Spine02": "spine_01", "Spine01": "spine_02", "Spine": "spine_03", "neck": "neck_01",
          "Head": "head", "head_end": "head", "headfront": "head", "LeftShoulder": "clavicle_l", "LeftArm": "upperarm_l",
          "LeftForeArm": "lowerarm_l", "LeftHand": "hand_l", "RightShoulder": "clavicle_r", "RightArm": "upperarm_r",
          "RightForeArm": "lowerarm_r", "RightHand": "hand_r", "LeftUpLeg": "thigh_l", "LeftLeg": "calf_l",
          "LeftFoot": "foot_l", "LeftToeBase": "ball_l", "RightUpLeg": "thigh_r", "RightLeg": "calf_r",
          "RightFoot": "foot_r", "RightToeBase": "ball_r"}
# the joint each bone aims at (for the swing that lines the template bone up with her limb)
AIM = {"pelvis": "spine_01", "spine_01": "spine_02", "spine_02": "spine_03", "spine_03": "neck_01", "neck_01": "head",
       "head": "head_end", "clavicle_l": "upperarm_l", "upperarm_l": "lowerarm_l", "lowerarm_l": "hand_l",
       "clavicle_r": "upperarm_r", "upperarm_r": "lowerarm_r", "lowerarm_r": "hand_r", "thigh_l": "calf_l",
       "calf_l": "foot_l", "foot_l": "ball_l", "thigh_r": "calf_r", "calf_r": "foot_r", "foot_r": "ball_r"}
FINGERS = ("thumb", "index", "middle", "ring", "pinky")


def load(path: Path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    meshes = [o for o in new if o.type == "MESH"]
    return arm, meshes, new


def subtree(bone):
    out = [bone]
    for c in bone.children:
        out += subtree(c)
    return out


def hand_frame(verts: np.ndarray, wrist: Vector, toward: Vector):
    """(length, direction, palm normal) of a hand from its vertices: the direction is the wrist -> far end of the
    hand, the palm normal the hand's thinnest axis (signed to point the same way as `toward`)."""
    d = verts - np.array(wrist)
    axis0 = d.mean(0)
    axis0 /= np.linalg.norm(axis0)
    proj = d @ axis0
    far = d[proj > np.percentile(proj, 90)].mean(0)
    direc = Vector(far).normalized()
    length = float(np.percentile(proj, 99.5))
    c = d - d.mean(0)
    w, v = np.linalg.eigh(c.T @ c)
    n = Vector(v[:, 0])
    n = (n - direc * n.dot(direc)).normalized()
    if n.dot(toward) < 0:
        n = -n
    return length, direc, n


def basis(direc: Vector, normal: Vector) -> Matrix:
    x = direc.normalized()
    z = (normal - x * normal.dot(x)).normalized()
    return Matrix((x, z.cross(x), z)).transposed()


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--meshy", required=True, type=Path)
    ap.add_argument("--template", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--name", default="SK_ArizonaRae")
    ap.add_argument("--preview", type=Path)
    a = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    marm, mmeshes, _ = load(a.meshy)
    tarm, tmeshes, tnew = load(a.template)
    mesh = max(mmeshes, key=lambda o: len(o.data.vertices))
    MB = {b.name: marm.matrix_world @ b.head_local for b in marm.data.bones}
    TW = tarm.matrix_world
    trest = {b.name: TW @ b.matrix_local for b in tarm.data.bones}   # world rest matrices (rotation + head)
    for k in trest:
        trest[k] = Matrix.LocRotScale(trest[k].translation, trest[k].to_quaternion(), None)
    tparent = {b.name: (b.parent.name if b.parent else None) for b in tarm.data.bones}
    tsub = {b.name: [c.name for c in subtree(b)] for b in tarm.data.bones}

    # ---- where every bone goes (world head position) ----
    pos = {}
    for ue, ms in JOINT.items():
        pos[ue] = MB[ms].copy()
    # head_end on her head top (Meshy head_end sits a little above the skull); the template keeps its proportion
    tl = (trest["head_end"].translation - trest["head"].translation).length
    ml = (MB["head_end"] - MB["Head"]).length
    pos["head_end"] = MB["Head"] + (MB["head_end"] - MB["Head"]).normalized() * min(ml, tl * 1.05)
    for side in "lr":
        for tw, a_, b_ in (("upperarm_twist_01", "upperarm", "lowerarm"), ("lowerarm_twist_01", "lowerarm", "hand")):
            t0, t1 = trest[f"{a_}_{side}"].translation, trest[f"{b_}_{side}"].translation
            f = (trest[f"{tw}_{side}"].translation - t0).dot(t1 - t0) / max((t1 - t0).length_squared, 1e-9)
            pos[f"{tw}_{side}"] = pos[f"{a_}_{side}"].lerp(pos[f"{b_}_{side}"], f)
    for side in "lr":
        if f"ik_foot_{side}" in trest:
            pos[f"ik_foot_{side}"] = pos[f"foot_{side}"]

    # rotations: template rest rotation swung onto her limb direction
    rot = {}
    for ue in pos:
        R = trest[ue].to_3x3()
        if ue in AIM and AIM[ue] in pos:
            td = trest[AIM[ue]].translation - trest[ue].translation
            md = pos[AIM[ue]] - pos[ue]
            if td.length > 1e-6 and md.length > 1e-6:
                R = td.rotation_difference(md).to_matrix() @ R
        rot[ue] = R

    # hands: fit the template hand (all finger bones) to her hand mesh
    vg = {g.name: g.index for g in mesh.vertex_groups}
    V = np.array([mesh.matrix_world @ v.co for v in mesh.data.vertices])
    def gw(name):
        out = np.zeros(len(V))
        gi = vg.get(name)
        if gi is None:
            return out
        for v in mesh.data.vertices:
            for g in v.groups:
                if g.group == gi:
                    out[v.index] = g.weight
        return out
    hand_w = {s: gw("LeftHand" if s == "l" else "RightHand") for s in "lr"}
    tmesh = max(tmeshes, key=lambda o: len(o.data.vertices))
    TV = np.array([tmesh.matrix_world @ v.co for v in tmesh.data.vertices])
    tvg = {g.name: g.index for g in tmesh.vertex_groups}
    def tgw(names):
        idx = {tvg[n] for n in names if n in tvg}
        out = np.zeros(len(TV))
        for v in tmesh.data.vertices:
            for g in v.groups:
                if g.group in idx:
                    out[v.index] += g.weight
        return out
    for s in "lr":
        hb = f"hand_{s}"
        fingers_t = [n for n in tsub[hb] if n != hb]
        mverts = V[hand_w[s] > 0.5]
        tverts = TV[tgw([hb] + fingers_t) > 0.5]
        fwd = Vector((0, -1, 0))  # palms in the A-pose face the thighs; the thumb side faces front (-Y)
        side_in = Vector((1 if s == "r" else -1, 0, 0))
        ml_, md_, mn_ = hand_frame(mverts, pos[hb], side_in)
        tl_, td_, tn_ = hand_frame(tverts, trest[hb].translation, side_in)
        sc = ml_ / max(tl_, 1e-6)
        M = basis(md_, mn_) @ basis(td_, tn_).transposed()
        print(f"hand_{s}: her hand {ml_:.3f} m, template {tl_:.3f} m, scale {sc:.2f}, {len(mverts)} verts")
        for n in fingers_t:
            off = trest[n].translation - trest[hb].translation
            pos[n] = pos[hb] + M @ (off * sc)
            rot[n] = M @ trest[n].to_3x3()
        rot[hb] = M @ trest[hb].to_3x3()
    # face bones ride with the head (scaled to her head size)
    hsc = (pos["head_end"] - pos["head"]).length / max((trest["head_end"].translation - trest["head"].translation).length, 1e-6)
    Mh = rot["head"] @ trest["head"].to_3x3().transposed()
    for n in tsub["head"]:
        if n not in pos:
            pos[n] = pos["head"] + Mh @ ((trest[n].translation - trest["head"].translation) * hsc)
            rot[n] = Mh @ trest[n].to_3x3()
    missing = [b.name for b in tarm.data.bones if b.name not in pos]
    for n in missing:  # anything else (root, ik bones...): keep relative to its parent
        p = tparent[n]
        if p and p in pos:
            Mp = rot[p] @ trest[p].to_3x3().transposed()
            pos[n] = pos[p] + Mp @ (trest[n].translation - trest[p].translation)
            rot[n] = Mp @ trest[n].to_3x3()
        else:
            pos[n] = trest[n].translation.copy()
            rot[n] = trest[n].to_3x3()

    # ---- build the new armature (the template's, edited in place) ----
    lengths = {b.name: b.length for b in tarm.data.bones}
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = tarm
    tarm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    inv = TW.inverted()
    eb = tarm.data.edit_bones
    for b in eb:
        b.use_connect = False
    for b in eb:
        n = b.name
        m = (inv @ Matrix.LocRotScale(pos[n], rot[n].to_quaternion(), None))
        L = lengths[n] * (hsc if n in tsub["head"] else 1.0)
        b.matrix = m.normalized()
        b.length = max(L, 0.002)
    bpy.ops.object.mode_set(mode="OBJECT")

    # ---- skin her mesh to it ----
    for o in tnew:
        if o.type == "MESH":
            bpy.data.objects.remove(o)
    W = {}  # ue bone -> weights
    for ms, ue in WEIGHT.items():
        W[ue] = W.get(ue, 0) + gw(ms)
    for s in "lr":
        hb = f"hand_{s}"
        h = W[hb]
        idx = np.flatnonzero(h > 0)
        P = V[idx]
        # distance of each hand vertex to every finger chain segment and to the palm (hand -> finger roots)
        segs = {}
        for fn in FINGERS:
            chain = [f"{fn}_0{i}_{s}" for i in (1, 2, 3)] + [f"{fn}_end_{s}"]
            for j in range(3):
                segs[chain[j]] = (np.array(pos[chain[j]]), np.array(pos[chain[j + 1]]))
        roots = np.mean([np.array(pos[f"{fn}_01_{s}"]) for fn in FINGERS[1:]], 0)
        segs[hb] = (np.array(pos[hb]), roots)
        names = list(segs)
        D = np.stack([seg_dist(P, *segs[n]) for n in names], 1)
        inf = 1.0 / np.maximum(D, 0.004) ** 4
        inf /= inf.sum(1, keepdims=True)
        W[hb] = np.zeros(len(V))
        for k, n in enumerate(names):
            W[n] = W.get(n, np.zeros(len(V)))
            W[n][idx] += h[idx] * inf[:, k]
    fix_parts(mesh, V, W, pos)
    for g in list(mesh.vertex_groups):
        mesh.vertex_groups.remove(g)
    tot = sum(W.values())
    tot[tot == 0] = 1
    for n, w in W.items():
        g = mesh.vertex_groups.new(name=n)
        nz = np.flatnonzero(w > 1e-4)
        for i in nz:
            g.add([int(i)], float(w[i] / tot[i]), "REPLACE")
    # smooth the joints a little (Meshy weights are hard at elbows and knees)
    bpy.context.view_layer.objects.active = mesh
    for o in bpy.context.selected_objects:
        o.select_set(False)
    mesh.select_set(True)
    for n in ("lowerarm_l", "lowerarm_r", "calf_l", "calf_r", "upperarm_l", "upperarm_r", "thigh_l", "thigh_r", "neck_01"):
        mesh.vertex_groups.active_index = mesh.vertex_groups[n].index
        bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
        bpy.ops.object.vertex_group_smooth(group_select_mode="ACTIVE", factor=0.5, repeat=2, expand=0.0)
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
    weld_weights(mesh)
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)

    mods = [m for m in mesh.modifiers if m.type == "ARMATURE"]
    for m in mods:
        m.object = tarm
    if not mods:
        mesh.modifiers.new("Armature", "ARMATURE").object = tarm
    mesh.parent = tarm
    mesh.matrix_parent_inverse = tarm.matrix_world.inverted()
    bpy.data.objects.remove(marm)
    mesh.name = a.name
    tarm.name = "root"
    tarm.data.name = a.name + "_Skeleton"
    print(f"bones {len(tarm.data.bones)}, groups {len(mesh.vertex_groups)}")

    a.out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.fbx(filepath=str(a.out), use_selection=False, apply_unit_scale=True,
                             apply_scale_options="FBX_SCALE_ALL", object_types={"ARMATURE", "MESH"},
                             add_leaf_bones=False, bake_anim=False, path_mode="COPY", embed_textures=True,
                             primary_bone_axis="Y", secondary_bone_axis="X", mesh_smooth_type="FACE")
    print(f"FBX -> {a.out}")


def fix_parts(mesh, V, W, pos):
    """Meshy's auto-weights bleed between the bell sleeves and the waist/hips (they touch in the A-pose and the mesh is
    one fused surface), so a raised arm left a piece of sleeve on her hip and pulled the waist. Every vertex is put on
    one side: an arm (most of its weight on that arm) or the body. Arm vertices lose their hip/leg/waist weights (the
    shoulder/chest blend high up stays); body vertices lose forearm/hand weights and keep upper-arm weight only around
    the armpit. Copies of a vertex split along a UV seam decide together."""
    names = list(W)
    def side_of(n):
        if re.match(r"(upperarm|lowerarm|hand|thumb|index|middle|ring|pinky)", n):
            return n[-1]
        return "b"
    lab = {n: side_of(n) for n in names}
    co = np.array([v.co for v in mesh.data.vertices])
    _, weld = np.unique(np.round(co / 1e-5).astype(np.int64), axis=0, return_inverse=True)
    weld = weld.ravel()
    score = {}
    for k in "lrb":
        sc = sum((W[n] for n in names if lab[n] == k), np.zeros(len(V)))
        score[k] = (np.bincount(weld, weights=sc) / np.bincount(weld))[weld]
    best = np.array(list("lrb"))[np.argmax(np.stack([score[k] for k in "lrb"], 1), 1)]
    changed = 0
    for s in "lr":
        armpit = pos[f"upperarm_{s}"].z - 0.12
        on_arm = best == s
        for n in names:
            if lab[n] == "b":
                keep_hi = n in (f"clavicle_{s}", "spine_03", "spine_02")
                cut = on_arm & (W[n] > 0) & (~keep_hi | (V[:, 2] < armpit - 0.06))
            elif lab[n] != s:
                cut = on_arm & (W[n] > 0)
            else:
                continue
            changed += int(cut.sum())
            W[n][cut] = 0
        on_body = best == "b"
        for n in names:
            if lab[n] == s:
                cut = on_body & (W[n] > 0) & ((n != f"upperarm_{s}") | (V[:, 2] < armpit))
                changed += int(cut.sum())
                W[n][cut] = 0
    tot = sum(W.values())
    orphan = tot < 1e-6
    if orphan.any():  # a vertex left with nothing: give it the nearest joint on its own side
        pts = {n: np.array(pos[n]) for n in names if n in pos}
        for i in np.flatnonzero(orphan):
            n = min(pts, key=lambda k: np.linalg.norm(V[i] - pts[k]) + (0 if lab.get(k) == best[i] else 1.0))
            W[n][i] = 1.0
    print(f"weights: {int((best == 'l').sum())}/{int((best == 'r').sum())} arm vertices, {changed} arm/body weight "
          f"entries removed, {int(orphan.sum())} re-homed")


def weld_weights(mesh):
    """Vertices split along a UV seam but sitting at the same spot get the same weights (no tearing at seams)."""
    co = np.array([v.co for v in mesh.data.vertices])
    key = np.round(co / 1e-5).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    G = len(mesh.vertex_groups)
    W = np.zeros((len(co), G))
    for v in mesh.data.vertices:
        for g in v.groups:
            W[v.index, g.group] = g.weight
    S = np.zeros((inv.max() + 1, G))
    np.add.at(S, inv, W)
    cnt = np.bincount(inv)
    A = S[inv] / cnt[inv][:, None]
    for gi, g in enumerate(mesh.vertex_groups):
        nz = np.flatnonzero(A[:, gi] > 1e-4)
        g.remove(list(range(len(co))))
        for i in nz:
            g.add([int(i)], float(A[i, gi]), "REPLACE")
    print(f"welded weights: {len(co)} vertices at {inv.max() + 1} spots")


def seg_dist(P, a, b):
    ab = b - a
    t = np.clip(((P - a) @ ab) / max(ab @ ab, 1e-12), 0, 1)
    return np.linalg.norm(P - (a + t[:, None] * ab), axis=1)


if __name__ == "__main__":
    main()
