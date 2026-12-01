"""Turn an animated, rigged GLB (e.g. a Meshy mocap clip on Arizona Rae's rig) or a Mixamo FBX into an Unreal
animation FBX (and, with --poses, joint landmarks that retarget_meshy.py puts on Arizona Rae's own rig).

Mixamo FBX (Format FBX Binary, any skin setting): the "mixamorig:" bone prefix is dropped, so its humanoid bone
names match the Meshy rig's (Hips, Spine, LeftArm, LeftForeArm, LeftUpLeg, LeftToeBase ...).

- Imports the GLB, keeps the armature (drops meshes), turns it to face Blender -Y like glb_to_fbx.py,
  and measures the clip: length, frames, and for locomotion how far the hips travel per loop.
- --in-place strips the horizontal hips travel (keeps the vertical bob and sway around the mean) so the
  show's Level Sequence can move her on the stage path; the stride it removed is written to the
  clips sidecar so build_show.py can play the clip at the speed that matches the ground she covers.
- Exports FBX in metres with the armature at scale 1 (FBX_SCALE_ALL), same as retarget_meshy.py, so
  apply_dance.py / build_show.py import it with convert_scene_unit False + import_uniform_scale 100.

    python pipeline/motion/glb_anim_to_fbx.py --glb walk.glb --fbx A_ArizonaRae_StageWalk.fbx --in-place \\
        --sidecar unreal/SourceArt/Characters/ArizonaRae/Anims/clips.json [--preview sheet.png]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import bpy  # type: ignore
from mathutils import Vector  # type: ignore


def fcurves(act):
    """All F-curves of an action (Blender 4.4+ layered actions keep them in channelbags)."""
    if hasattr(act, "layers") and act.layers:
        return [fc for layer in act.layers for strip in layer.strips for cb in strip.channelbags for fc in cb.fcurves]
    return list(act.fcurves)


# MediaPipe Pose landmark id -> (bone, "head"|"tail") on the Meshy rig
LANDMARKS = {
    0: ("headfront", "head"),
    11: ("LeftArm", "head"), 12: ("RightArm", "head"), 13: ("LeftForeArm", "head"), 14: ("RightForeArm", "head"),
    15: ("LeftHand", "head"), 16: ("RightHand", "head"), 17: ("LeftHand", "tail"), 18: ("RightHand", "tail"),
    19: ("LeftHand", "tail"), 20: ("RightHand", "tail"),
    23: ("LeftUpLeg", "head"), 24: ("RightUpLeg", "head"), 25: ("LeftLeg", "head"), 26: ("RightLeg", "head"),
    27: ("LeftFoot", "head"), 28: ("RightFoot", "head"), 31: ("LeftToeBase", "head"), 32: ("RightToeBase", "head"),
}


def write_poses(path, arm, scn, f0, f1, fps):
    """track_dancer.py-style JSON: per frame 33 world landmarks in MediaPipe axes (x right, y down, z to camera)."""
    head = arm.pose.bones["Head"]
    frames = []
    for f in range(f0, f1 + 1):
        scn.frame_set(f)
        mw = arm.matrix_world
        w = [[0.0, 0.0, 0.0] for _ in range(33)]
        def put(i, v):
            w[i] = [v.x, -v.z, v.y]  # Blender (x, y, z) -> MediaPipe (x, -z, y); retarget maps it back
        for i, (bn, end) in LANDMARKS.items():
            if bn not in arm.pose.bones and bn == "headfront":   # Mixamo has no face-front bone: top of the head
                bn, end = "Head", "tail"
            pb = arm.pose.bones[bn]
            put(i, mw @ (pb.head if end == "head" else pb.tail))
        # ears: either side of the head, along the head bone's sideways axis, a little above its base
        hm = mw @ head.matrix
        side = hm.to_3x3().col[0].normalized()
        up = hm.to_3x3().col[1].normalized()
        base = mw @ head.head + up * 0.06
        if side.x < 0:  # make "left" the character's left (+X when facing -Y)
            side = -side
        put(7, base + side * 0.075)
        put(8, base - side * 0.075)
        frames.append({"ok": True, "world": w})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fps": fps, "source": "mocap", "frames": frames}))
    print(f"  poses -> {path} ({len(frames)} frames)")


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", required=True, type=Path)
    ap.add_argument("--fbx", required=True, type=Path, help="output FBX (raw rig) / its stem names the clip in the sidecar")
    ap.add_argument("--poses", type=Path, help="also write the loop as pose landmarks (track_dancer.py JSON) for retarget_meshy.py")
    ap.add_argument("--in-place", action="store_true", help="strip horizontal hips travel (locomotion clips)")
    ap.add_argument("--sidecar", type=Path, help="clips.json to record length/stride in")
    ap.add_argument("--kind", default="dance", help="walk | turn | idle | dance (written to the sidecar)")
    ap.add_argument("--loop", action="store_true", help="cut the cleanest loop out of the steady part of the clip")
    ap.add_argument("--range", type=int, nargs=2, help="use only these frames")
    a = ap.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    if a.glb.suffix.lower() == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(a.glb), automatic_bone_orientation=False, ignore_leaf_bones=True)
    else:
        bpy.ops.import_scene.gltf(filepath=str(a.glb))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    for b in arm.data.bones:  # Mixamo: "mixamorig:LeftArm" -> "LeftArm" (the animation follows the rename)
        b.name = re.sub(r"^mixamorig\d*:", "", b.name)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    scn = bpy.context.scene
    act = arm.animation_data.action if arm.animation_data else None
    if not act:
        raise SystemExit(f"no animation in {a.glb}")
    f0, f1 = (int(round(v)) for v in act.frame_range)
    fps = scn.render.fps / scn.render.fps_base
    hips = arm.pose.bones.get("Hips") or arm.pose.bones[0]
    for o in meshes:
        bpy.data.objects.remove(o, do_unlink=True)
    meshes = []
    # glTF from Meshy is in cm under an armature scaled 0.01: bake that scale into the rest pose AND the
    # location keys (pose-space translations are in the unscaled units), so the clip is in metres at scale 1
    s = arm.matrix_world.to_scale().x
    if abs(s - 1.0) > 1e-4:
        for fc in fcurves(act):
            if fc.data_path.endswith(".location"):
                for kp in fc.keyframe_points:
                    kp.co.y *= s
                    kp.handle_left.y *= s
                    kp.handle_right.y *= s
        bpy.context.view_layer.objects.active = arm
        arm.select_set(True)
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    def hips_world(f):
        scn.frame_set(f)
        return arm.matrix_world @ hips.head

    feet = [arm.pose.bones[n] for n in ("LeftFoot", "RightFoot") if n in arm.pose.bones]

    def sample(f):
        scn.frame_set(f)
        pose = [c for pb in arm.pose.bones for c in pb.matrix_basis.to_quaternion()]
        fw = [arm.matrix_world @ pb.head for pb in feet]
        return pose, (arm.matrix_world @ hips.head).copy(), [v.copy() for v in fw]

    S = {f: sample(f) for f in range(f0, f1 + 1)}

    def ground_speed(fa, fb):
        """Speed the body covers over the ground: hips velocity minus the planted (lowest) foot's velocity."""
        sp = []
        for f in range(fa, fb):
            (_, h0, ft0), (_, h1, ft1) = S[f], S[f + 1]
            k = min(range(len(ft0)), key=lambda i: ft0[i].z) if ft0 else None
            v = (h1 - h0) - ((ft1[k] - ft0[k]) if k is not None else Vector())
            v.z = 0
            sp.append(v.length * fps)
        sp.sort()
        return sp[len(sp) // 2] if sp else 0.0

    if a.range:
        f0, f1 = a.range
    elif a.loop:
        # steady part: frames whose ground speed is near the clip's typical moving speed (drops start/stop)
        def pose_d(fa, fb):
            pa, pb_ = S[fa][0], S[fb][0]
            return sum(min((x - y) ** 2, (x + y) ** 2) for x, y in zip(pa, pb_))
        best = None
        for fa in range(f0, f1 - 30):
            for fb in range(fa + 30, min(f1, fa + 120) + 1):
                d = pose_d(fa, fb) + 0.02 * abs((S[fb][1].z - S[fa][1].z))
                score = d - 0.0005 * (fb - fa)  # prefer longer loops when equally clean
                if best is None or score < best[0]:
                    best = (score, fa, fb, d)
        _, f0, f1, d = best
        print(f"  loop: frames {f0}-{f1} ({(f1 - f0) / fps:.2f} s), pose mismatch {d:.4f}")
    act.use_frame_range = True
    act.frame_start, act.frame_end = f0, f1
    scn.frame_start, scn.frame_end = f0, f1
    natural = ground_speed(f0, f1) if a.kind == "walk" else 0.0

    # which way does she face/travel? use the mesh front at rest and the hips travel
    start, end = hips_world(f0), hips_world(f1)
    travel = end - start
    travel.z = 0
    print(f"CLIP {a.glb.name}: frames {f0}-{f1} at {fps:g} fps ({(f1 - f0) / fps:.2f} s), hips travel {travel.length:.2f} m")

    stride = 0.0
    if a.in_place:
        stride = travel.length if travel.length > 0.05 else 0.0
        if not stride:
            travel = Vector((0, 0, 0))
        # remove the straight-line travel from the hips location keys (in pose space)
        fcs = [fc for fc in fcurves(act) if fc.data_path == f'pose.bones["{hips.name}"].location']
        n = f1 - f0
        rest_inv = (arm.matrix_world @ hips.bone.matrix_local).to_3x3().inverted()
        per_frame = rest_inv @ (travel / max(n, 1))
        rest_xy = arm.matrix_world @ hips.bone.head_local
        off = start - rest_xy  # also centre the loop over the rest position
        off.z = 0
        off0 = rest_inv @ off
        for fc in fcs:
            for kp in fc.keyframe_points:
                d = per_frame[fc.array_index] * (kp.co.x - f0) + off0[fc.array_index]
                kp.co.y -= d
                kp.handle_left.y -= d
                kp.handle_right.y -= d
        print(f"  in place (centred {off.length:.2f} m): removed {stride:.2f} m per loop ({stride / max((f1 - f0) / fps, 1e-3):.2f} m/s)")
    if natural:
        print(f"  ground speed {natural:.2f} m/s")

    if a.poses:  # joint positions -> MediaPipe-style world landmarks, so retarget_meshy.py puts it on her own rig
        write_poses(a.poses, arm, scn, f0, f1, fps)
    a.fbx.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.fbx(filepath=str(a.fbx), use_selection=False, apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
                             object_types={"ARMATURE"}, add_leaf_bones=False, bake_anim=True, bake_anim_use_all_actions=False,
                             bake_anim_use_nla_strips=False, bake_anim_force_startend_keying=True, bake_anim_simplify_factor=0.0,
                             primary_bone_axis="Y", secondary_bone_axis="X")
    print(f"FBX -> {a.fbx}")
    if a.sidecar:
        side = json.loads(a.sidecar.read_text()) if a.sidecar.exists() else {}
        side[a.fbx.stem] = {"kind": a.kind, "seconds": round((f1 - f0) / fps, 3), "fps": fps, "frames": [f0, f1],
                            "stride_m": round(stride, 3), "speed_mps": round((stride / max((f1 - f0) / fps, 1e-3)) if stride else natural, 3),
                            "source": a.glb.name}
        a.sidecar.write_text(json.dumps(side, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
