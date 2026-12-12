"""Rotation retarget: Mixamo (or Meshy-rig) animation -> a UE4-mannequin rig (Arizona Rae, the scanned dancers).

Replaces the landmark route (glb_anim_to_fbx --poses -> retarget_meshy) for anything that already has a skeleton:
that route rebuilt bones from joint positions, which loses the twist about each bone, so in spins her head came out
facing backwards and wrists and fingers could not turn. Here every bone copies the source bone's rotation:

    target_world(f) = source_world(f) * source_rest^-1 * D * target_rest

D lines the target's rest limb up with the source's rest limb (Mixamo rests in a T-pose, the UE4 rigs in an A-pose),
so at the source rest pose the target is in the same T-pose. Spine, neck, head and feet keep their own rest (D = 1),
so her heels keep their pitch. Hips height is scaled by leg length so the feet stay on the floor; horizontal travel
is taken out (and recorded) so the show moves her along the stage path.

    python pipeline/motion/retarget_rot.py --rig SK_ArizonaRae_UE4.fbx --src "Hip Hop Dancing 2.fbx" --out A.fbx \
        [--npz cache.npz] [--trim 1 600]

As a module (bpy): load_rig(), retarget() -> Clip, write_fbx(rig, clip, path).
"""
from __future__ import annotations

import argparse
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix, Quaternion, Vector  # type: ignore

FINGERS = {"Thumb": "thumb", "Index": "index", "Middle": "middle", "Ring": "ring", "Pinky": "pinky"}
BODY_MIXAMO = {"Hips": "pelvis", "Spine": "spine_01", "Spine1": "spine_02", "Spine2": "spine_03", "Neck": "neck_01",
               "Head": "head"}
BODY_MESHY = {"Hips": "pelvis", "Spine02": "spine_01", "Spine01": "spine_02", "Spine": "spine_03", "neck": "neck_01",
              "Head": "head"}
LIMBS = {"Shoulder": "clavicle", "Arm": "upperarm", "ForeArm": "lowerarm", "Hand": "hand", "UpLeg": "thigh",
         "Leg": "calf", "Foot": "foot", "ToeBase": "ball"}
# target bone -> the target joint it points at (for the rest alignment D)
AIM = {"clavicle": "upperarm", "upperarm": "lowerarm", "lowerarm": "hand", "hand": "middle_01", "thigh": "calf",
       "calf": "foot"}
NO_ALIGN = {"pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "foot_l", "foot_r", "ball_l", "ball_r"}


def source_map(names) -> dict:
    """source bone name -> UE4 bone name, for Mixamo ("mixamorig:" prefix allowed), Meshy or UE4-mannequin rigs
    (the scanned people's clips, A_Dancer_*.fbx: same names, so the map is the identity)."""
    if "pelvis" in names and "thigh_l" in names:
        ue = set(BODY_MIXAMO.values()) | {f"{v}_{s}" for v in LIMBS.values() for s in "lr"} | \
            {f"{v}_0{i}_{s}" for v in FINGERS.values() for i in (1, 2, 3) for s in "lr"}
        return {n: n for n in names if n in ue}
    plain = {re.sub(r"^mixamorig\d*:", "", n): n for n in names}
    body = BODY_MIXAMO if "Spine1" in plain else BODY_MESHY
    out = {}
    for k, ue in body.items():
        if k in plain:
            out[plain[k]] = ue
    for side, s in (("Left", "l"), ("Right", "r")):
        for k, ue in LIMBS.items():
            if side + k in plain:
                out[plain[side + k]] = f"{ue}_{s}"
        for k, ue in FINGERS.items():
            for i in (1, 2, 3):
                if f"{side}Hand{k}{i}" in plain:
                    out[plain[f"{side}Hand{k}{i}"]] = f"{ue}_0{i}_{s}"
    return out


@dataclass
class Rig:
    arm: object
    names: list
    parent: list            # index of parent or -1
    rest: list              # armature-space rest 4x4
    rel: list               # parent-rest^-1 @ rest (4x4)
    world3: Matrix          # armature object rotation (world)
    meshes: list = field(default_factory=list)


@dataclass
class Clip:
    fps: float
    quat: np.ndarray        # (F, B, 4) pose-bone basis quaternions (w, x, y, z)
    loc: np.ndarray         # (F, 3) pelvis basis location
    speed_mps: float = 0.0
    stride_m: float = 0.0
    hips_z: np.ndarray | None = None   # world hips height per frame (beat analysis)


def import_fbx(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path))
    return [o for o in bpy.data.objects if o not in before]


def load_rig(path) -> Rig:
    new = import_fbx(path)
    arm = next(o for o in new if o.type == "ARMATURE")
    bones = list(arm.data.bones)
    idx = {b.name: i for i, b in enumerate(bones)}
    parent = [idx[b.parent.name] if b.parent else -1 for b in bones]
    rest = [b.matrix_local.copy() for b in bones]
    rel = [(rest[parent[i]].inverted() @ rest[i]) if parent[i] >= 0 else rest[i].copy() for i in range(len(bones))]
    w3 = arm.matrix_world.to_3x3().normalized()
    return Rig(arm, [b.name for b in bones], parent, rest, rel, w3, [o for o in new if o.type == "MESH"])


def fcurves(act):
    if hasattr(act, "layers") and act.layers:
        return [fc for layer in act.layers for strip in layer.strips for cb in strip.channelbags for fc in cb.fcurves]
    return list(act.fcurves)


def mic_frame(rig: Rig, side="r"):
    """(grille point and mic axis in the hand bone's rest frame, mouth point in the head bone's rest frame), all
    armature space, for a mic held as pipeline/band/hyper_mic.hold puts it: axis pinky -> index knuckle, grille
    about 11 cm past the grip, the grip a little into the palm."""
    ix = {n: i for i, n in enumerate(rig.names)}
    need = [f"hand_{side}", "head", "foot_l", "ball_l"] + [f"{f}_01_{side}" for f in ("index", "middle", "ring", "pinky")]
    if any(n not in ix for n in need):
        return None
    pw = rig.arm.matrix_world
    W = lambda n: pw @ rig.rest[ix[n]].translation  # noqa: E731
    kn = [W(f"{f}_01_{side}") for f in ("index", "middle", "ring", "pinky")]
    km = sum(kn, Vector()) / 4
    hand = W(f"hand_{side}")
    across = (kn[0] - kn[3]).normalized()
    centre = km + (hand - km) * 0.25
    grille = centre + across * 0.11
    fwd = W("ball_l") - W("foot_l")
    fwd.z = 0
    fwd.normalize()
    mouth = W("head") + fwd * 0.10 + Vector((0, 0, 0.035))
    inv = pw.inverted()
    Hi = rig.rest[ix[f"hand_{side}"]].inverted()
    Ki = rig.rest[ix["head"]].inverted()
    return {"hand": ix[f"hand_{side}"], "head": ix["head"], "centre": Hi @ (inv @ centre),
            "grille": Hi @ (inv @ grille), "mouth": Ki @ (inv @ mouth)}


def aim_mic(rig: Rig, quat, hands, parents, heads, mf, fps, near=0.32, full=0.14, max_deg=75.0):
    """When the mic comes up to his face (grille within `near` m of the mouth), turn the hand about the grip so the
    grille points into the mouth, fully by `full` m. GEM-X reads the wrist's roll poorly: Rob's own video shows a
    fist under the mouth with the mic rising out of it into his lips; the retarget had it sticking out sideways
    past his cheek (Rob, 2026-12-09: "hes also holding the mic wrong"). The weight is smoothed over time."""
    pw = rig.arm.matrix_world
    w3 = pw.to_3x3().normalized()
    w3i = w3.inverted()
    F = len(hands)
    wts, deltas = np.zeros(F), [None] * F
    for f in range(F):
        H, K = hands[f], heads[f]
        c, g, m = pw @ (H @ mf["centre"]), pw @ (H @ mf["grille"]), pw @ (K @ mf["mouth"])
        d = (g - m).length
        t = min(1.0, max(0.0, (near - d) / (near - full)))
        wts[f] = t * t * (3 - 2 * t)
        q = (g - c).rotation_difference(m - c)
        if math.degrees(q.angle) > max_deg:
            q = Quaternion(q.axis, math.radians(max_deg))
        deltas[f] = q
    r = max(1, int(round(0.08 * fps)))
    k = np.exp(-0.5 * (np.arange(-2 * r, 2 * r + 1) / r) ** 2)
    k /= k.sum()
    wts = np.convolve(np.pad(wts, 2 * r, mode="edge"), k, mode="valid")
    hi = mf["hand"]
    n = 0
    for f in range(F):
        if wts[f] < 1e-3:
            continue
        H = hands[f]
        c_arm = H @ mf["centre"]
        dq = Quaternion().slerp(deltas[f], float(wts[f]))
        Rw = dq.to_matrix()
        Ra = (w3i @ Rw @ w3).to_4x4()
        T = Matrix.Translation(c_arm) @ Ra @ Matrix.Translation(-c_arm)
        Hn = T @ H
        basis = parents[f].inverted() @ Hn
        q = basis.to_quaternion()
        if np.dot(q[:], quat[f, hi]) < 0:
            q = -q
        quat[f, hi] = (q.w, q.x, q.y, q.z)
        n += 1
    return n


def retarget(rig: Rig, src_path, trim=None, in_place=True, planted=False, mic=None) -> Clip:
    """src_path: an FBX path, or an animated armature object already in the scene (e.g. from pipeline/mocap).
    planted: the performer's feet never leave the floor (Rob's own captures): every frame the lower foot (ankle or
    ball, against its rest height) is set on the floor, so different proportions can never lift him off it.
    mic: "r" or "l", the hand holding a mic (hyper_mic): it is aimed into the mouth when he sings (aim_mic)."""
    new = import_fbx(src_path) if isinstance(src_path, (str, Path)) else [src_path]
    sarm = next(o for o in new if o.type == "ARMATURE")
    for o in new:
        if o is not sarm and o.type == "MESH":
            bpy.data.objects.remove(o)
    ad = sarm.animation_data
    act = ad.action
    if getattr(act, "slots", None) and not ad.action_slot:
        ad.action_slot = act.slots[0]
    for fc in list(fcurves(act)):  # object-level curves (FBX node scale) would fight the armature scale
        if not fc.data_path.startswith("pose.bones"):
            try:
                fc.id_data.fcurves.remove(fc)
            except Exception:
                pass
    f0, f1 = (int(round(x)) for x in act.frame_range)
    if trim:
        f0, f1 = max(f0, trim[0]), min(f1, trim[1])
    scn = bpy.context.scene
    fps = scn.render.fps / scn.render.fps_base
    smap = source_map([b.name for b in sarm.data.bones])
    tidx = {n: i for i, n in enumerate(rig.names)}
    pairs = [(s, smap[s]) for s in smap if smap[s] in tidx]
    SW = sarm.matrix_world
    SW3 = SW.to_3x3().normalized()
    srest = {s: (SW3 @ sarm.data.bones[s].matrix_local.to_3x3()).normalized() for s, _ in pairs}
    trest_w = [rig.world3 @ r.to_3x3() for r in rig.rest]
    s_of = {t: s for s, t in pairs}

    def shead(s):
        return SW @ sarm.data.bones[s].head_local

    def thead(t):
        return rig.arm.matrix_world @ rig.rest[tidx[t]].translation

    # rest alignment D per target bone (world rotation)
    D = {}
    for s, t in pairs:
        if t in NO_ALIGN:
            D[t] = Matrix.Identity(3)
            continue
        base, side = (t.rsplit("_", 1) + [""])[:2]
        if re.match(r"(thumb|index|middle|ring|pinky)_0[123]", t):
            fn, i = t.split("_")[0], int(t.split("_")[1])
            child = f"{fn}_0{i + 1}_{side}" if i < 3 else None
        else:
            child = f"{AIM[base]}_{side}" if base in AIM else None
        if child and child in s_of and child in tidx:
            sd = shead(s_of[child]) - shead(s)
            td = thead(child) - thead(t)
        elif re.match(r"(thumb|index|middle|ring|pinky)_03", t):  # last phalanx: line up with the one before
            prev = t.replace("_03_", "_02_")
            sd = shead(s) - shead(s_of[prev]) if prev in s_of else Vector()
            td = thead(t) - thead(prev)
        else:
            sd = td = Vector()
        D[t] = td.rotation_difference(sd).to_matrix() if sd.length > 1e-6 and td.length > 1e-6 else Matrix.Identity(3)

    # hips height scale: leg length ratio (hip joint -> ankle)
    def leg(head_fn, a, b):
        return (head_fn(a) - head_fn(b)).length
    Ls = leg(shead, s_of["thigh_l"], s_of["foot_l"])
    Lt = leg(thead, "thigh_l", "foot_l")
    k = Lt / max(Ls, 1e-6)
    s_hips = s_of["pelvis"]
    s_foot0 = shead(s_of["foot_l"]).z
    t_foot0 = thead("foot_l").z
    t_hips0 = thead("pelvis")
    Rinv = rig.world3.inverted()
    t_rest_z = {n: thead(n).z for n in ("foot_l", "ball_l", "foot_r", "ball_r") if n in tidx}
    planted = planted and len(t_rest_z) == 4

    F = f1 - f0 + 1
    B = len(rig.names)
    quat = np.zeros((F, B, 4))
    loc = np.zeros((F, 3))
    hips_w = np.zeros((F, 3))
    order = list(range(B))  # bones are stored parents-first by Blender
    mf = mic_frame(rig, mic) if mic else None
    mic_hands, mic_parents, mic_heads = [], [], []
    spb = sarm.pose.bones
    for fi, f in enumerate(range(f0, f1 + 1)):
        scn.frame_set(f)
        hw = SW @ spb[s_hips].head
        hips_w[fi] = (k * hw.x, k * hw.y, t_foot0 + k * (hw.z - s_foot0))
        want = {}
        for s, t in pairs:
            Sw = (SW3 @ spb[s].matrix.to_3x3()).normalized()
            want[tidx[t]] = Rinv @ (Sw @ srest[s].transposed() @ D[t] @ trest_w[tidx[t]])
        s_ank = min((SW @ spb[s_of[n]].head).z for n in ("foot_l", "foot_r"))
        pose = [None] * B
        for i in order:
            p = rig.parent[i]
            parent_pose = pose[p] if p >= 0 else Matrix.Identity(4)
            nat = parent_pose @ rig.rel[i]
            if i in want:
                R = want[i]
                m = R.to_4x4()
                m.translation = nat.translation
            else:
                m = nat
            pose[i] = m
            basis = (parent_pose @ rig.rel[i]).inverted() @ m
            q = basis.to_quaternion()
            quat[fi, i] = (q.w, q.x, q.y, q.z)
        if mf:
            hi, hp_ = mf["hand"], rig.parent[mf["hand"]]
            mic_hands.append(pose[hi].copy())
            mic_parents.append(pose[hp_] @ rig.rel[hi])
            mic_heads.append(pose[mf["head"]].copy())
        # feet: her lower ankle at the same height above her rest ankle as the source's (scaled), so she neither
        # floats nor sinks when her proportions bend the legs differently
        pw = rig.arm.matrix_world
        t_ank = min((pw @ pose[tidx[n]].translation).z for n in ("foot_l", "foot_r"))
        t_pel = (pw @ pose[tidx["pelvis"]].translation).z
        hips_w[fi, 2] = (t_foot0 + k * (s_ank - s_foot0)) - t_ank + t_pel  # FK above ran with the pelvis at rest
        if planted:
            t_low = min(min((pw @ pose[tidx[n]].translation).z - t_rest_z[n] for n in pair)
                        for pair in (("foot_l", "ball_l"), ("foot_r", "ball_r")))
            hips_w[fi, 2] = t_pel - t_low
    if mf:
        print(f"mic: aimed into the mouth on {aim_mic(rig, quat, mic_hands, mic_parents, mic_heads, mf, fps)} frames")
    # hemisphere-continuous quaternions
    for i in range(B):
        for fi in range(1, F):
            if np.dot(quat[fi, i], quat[fi - 1, i]) < 0:
                quat[fi, i] *= -1
    # horizontal travel: hips path relative to the target's rest hips; strip the start->end drift
    travel = hips_w[-1, :2] - hips_w[0, :2]
    dur = (F - 1) / fps
    stride = float(np.linalg.norm(travel))
    hp = hips_w.copy()
    if in_place:
        ramp = np.linspace(0, 1, F)[:, None]
        hp[:, :2] = hips_w[:, :2] - hips_w[0, :2] - ramp * travel
        hp[:, :2] -= hp[:, :2].mean(0)
    hp[:, :2] += np.array(t_hips0[:2])
    # pelvis basis translation from the wanted world (armature) position
    pi = tidx["pelvis"]
    p = rig.parent[pi]
    parent_rest = Matrix.Identity(4) if p < 0 else rig.rest[p]  # a parent of the pelvis (if any) stays at rest
    to_arm = rig.arm.matrix_world.inverted()
    for fi in range(F):
        want_arm = (parent_rest @ rig.rel[pi]) @ Quaternion(quat[fi, pi]).to_matrix().to_4x4()
        want_arm.translation = to_arm @ Vector(hp[fi])
        loc[fi] = ((parent_rest @ rig.rel[pi]).inverted() @ want_arm).translation
    bpy.data.objects.remove(sarm)
    return Clip(fps, quat, loc, stride / dur if in_place and stride > 0.05 else 0.0,
                stride if in_place and stride > 0.05 else 0.0, hips_w[:, 2].copy())


def apply_clip(rig: Rig, clip: Clip, name="Anim"):
    """Key the clip onto the rig's armature (fast: F-curves filled with foreach_set)."""
    arm = rig.arm
    ad = arm.animation_data_create()
    act = bpy.data.actions.new(name)
    ad.action = act
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    F = len(clip.quat)
    frames = np.arange(1, F + 1, dtype=np.float64)
    def fill(path, idx, vals):
        fc = act.fcurve_ensure_for_datablock(arm, path, index=idx) if hasattr(act, "fcurve_ensure_for_datablock") \
            else act.fcurves.new(path, index=idx)
        fc.keyframe_points.add(F)
        co = np.empty(2 * F)
        co[0::2], co[1::2] = frames, vals
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", [2] * F)  # LINEAR
        fc.update()
    for i, n in enumerate(rig.names):
        pth = f'pose.bones["{n}"]'
        for c in range(4):
            fill(pth + ".rotation_quaternion", c, clip.quat[:, i, c])
        if n == "pelvis":
            for c in range(3):
                fill(pth + ".location", c, clip.loc[:, c])
    scn = bpy.context.scene
    scn.render.fps = int(round(clip.fps))
    scn.render.fps_base = scn.render.fps / clip.fps
    scn.frame_start, scn.frame_end = 1, F
    return act


def write_fbx(rig: Rig, clip: Clip, path, name="Anim", with_mesh=False, grip=None):
    """grip: {bone: (w, x, y, z)} held on every frame (a hand closed round a prop, e.g. Rob's mic)."""
    if grip:
        for b, q in grip.items():
            if b in rig.names:
                clip.quat[:, rig.names.index(b)] = q
    apply_clip(rig, clip, name)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for o in bpy.context.view_layer.objects:
        o.select_set(o is rig.arm or (with_mesh and o in rig.meshes))
    bpy.ops.export_scene.fbx(filepath=str(path), use_selection=True, apply_unit_scale=True,
                             apply_scale_options="FBX_SCALE_ALL", object_types={"ARMATURE", "MESH"},
                             add_leaf_bones=False, bake_anim=True, bake_anim_use_all_actions=False,
                             bake_anim_use_nla_strips=False, bake_anim_force_startend_keying=True,
                             bake_anim_simplify_factor=1.0, path_mode="STRIP", embed_textures=False,
                             primary_bone_axis="Y", secondary_bone_axis="X")


def save_npz(clip: Clip, path):
    np.savez_compressed(path, fps=clip.fps, quat=clip.quat.astype(np.float32), loc=clip.loc.astype(np.float32),
                        speed=clip.speed_mps, stride=clip.stride_m, hips_z=clip.hips_z.astype(np.float32))


def load_npz(path) -> Clip:
    d = np.load(path)
    return Clip(float(d["fps"]), d["quat"].astype(np.float64), d["loc"].astype(np.float64), float(d["speed"]),
                float(d["stride"]), d["hips_z"].astype(np.float64))


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--rig", required=True, type=Path)
    ap.add_argument("--src", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--npz", type=Path)
    ap.add_argument("--trim", type=int, nargs=2)
    ap.add_argument("--keep-travel", action="store_true")
    a = ap.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    rig = load_rig(a.rig)
    clip = retarget(rig, a.src, a.trim, not a.keep_travel)
    print(f"CLIP {a.src.name}: {len(clip.quat)} frames at {clip.fps:.2f} fps, travel {clip.stride_m:.2f} m "
          f"({clip.speed_mps:.2f} m/s)")
    if a.npz:
        save_npz(clip, a.npz)
    if a.out:
        write_fbx(rig, clip, a.out, a.out.stem)
        print(f"FBX -> {a.out}")


if __name__ == "__main__":
    main()
