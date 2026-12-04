"""SOMA skeleton animation (.npz from gemx_to_npz.py) -> an animated Blender armature with Mixamo bone names, so
pipeline/motion/retarget_rot.retarget() can put it on Arizona Rae's or the dancers' UE4 rig like any Mixamo clip.

SOMA is Y-up, metres, rest = T-pose. Blender is Z-up. Each bone gets the SOMA joint's world rotation change from
its rest (so bone roll does not matter) and the SOMA joint position.
"""
from __future__ import annotations

from pathlib import Path

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix  # type: ignore

# SOMA joint -> Mixamo name (what retarget_rot.source_map reads). SOMA fingers have a metacarpal (1) before the
# three phalanges, so Index2..4 are UE4 index_01..03; the thumb has no metacarpal joint.
RENAME = {"Hips": "Hips", "Spine1": "Spine", "Spine2": "Spine1", "Chest": "Spine2", "Neck1": "Neck", "Head": "Head"}
for side in ("Left", "Right"):
    RENAME.update({f"{side}Shoulder": f"{side}Shoulder", f"{side}Arm": f"{side}Arm",
                   f"{side}ForeArm": f"{side}ForeArm", f"{side}Hand": f"{side}Hand",
                   f"{side}Leg": f"{side}UpLeg", f"{side}Shin": f"{side}Leg", f"{side}Foot": f"{side}Foot",
                   f"{side}ToeBase": f"{side}ToeBase"})
    for i in (1, 2, 3):
        RENAME[f"{side}HandThumb{i}"] = f"{side}HandThumb{i}"
    for f in ("Index", "Middle", "Ring", "Pinky"):
        for i in (2, 3, 4):
            RENAME[f"{side}Hand{f}{i}"] = f"{side}Hand{f}{i - 1}"

C = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], dtype=np.float64)  # Y-up -> Z-up


def load(npz: Path):
    d = np.load(npz)
    return (list(map(str, d["names"])), d["parents"].astype(int).tolist(), float(d["fps"]),
            d["world"].astype(np.float64), d["rest"].astype(np.float64))


def face_audience(world: np.ndarray, names: list) -> np.ndarray:
    """Turn the capture about the vertical so the dancer faces the audience (-Y in Blender, like the Mixamo moves)
    on average: GEM-X's world frame keeps gravity but its heading is arbitrary. Class videos face the mirror/camera,
    so her average facing is the front."""
    li, ri = names.index("LeftLeg"), names.index("RightLeg")
    lr = (world[:, li, :3, 3] - world[:, ri, :3, 3]) @ C.T  # Blender coords, per frame
    fwd = np.cross(lr, np.array([0.0, 0.0, 1.0]))
    fwd = fwd.mean(0)
    yaw = np.arctan2(fwd[0], -fwd[1])  # angle from -Y
    c, s = np.cos(-yaw), np.sin(-yaw)
    Rb = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
    Ry = C.T @ Rb @ C  # the same turn in SOMA's Y-up frame
    out = world.copy()
    out[:, :, :3, :3] = np.einsum("ij,fkjl->fkil", Ry, world[:, :, :3, :3])
    out[:, :, :3, 3] = world[:, :, :3, 3] @ Ry.T
    return out


def build(npz: Path, name="SOMA_src"):
    """Create the animated armature in the current scene; returns the armature object."""
    names, parents, fps, world, rest = load(npz)
    F, J = world.shape[:2]
    world = face_audience(world, names)
    keep = [j for j in range(J) if names[j] != "Root"]
    bname = {j: RENAME.get(names[j], "soma_" + names[j]) for j in keep}
    children = {j: [k for k in keep if parents[k] == j and k != j] for j in keep}
    pos0 = {j: C @ rest[j, :3, 3] for j in keep}
    # SOMA's rest pose has the hips at the origin while the capture is grounded (floor at z = 0): stand the rest
    # skeleton on the floor too, so retarget_rot's foot-height matching compares like with like
    floor = min(p[2] for j, p in pos0.items() if names[j].endswith(("ToeEnd", "ToeBase", "Foot")))
    for j in keep:
        pos0[j] = pos0[j] - np.array([0, 0, floor])

    arm_data = bpy.data.armatures.new(name)
    arm = bpy.data.objects.new(name, arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    eb = {}
    for j in keep:  # parents come before children in SOMA order
        b = arm_data.edit_bones.new(bname[j])
        b.head = pos0[j]
        kids = children[j]
        if kids:
            # aim at the main child, not a side branch (shoulders off the chest, eyes off the head, fingers)
            want = {"Hips": "Spine1", "Chest": "Neck1", "Head": "HeadEnd"}.get(names[j])
            if names[j].endswith("Hand"):
                want = names[j] + "Middle1"
            main = next((k for k in kids if names[k] == want), kids[0])
            tail = pos0[main]
        else:
            p = parents[j]
            tail = pos0[j] + (pos0[j] - pos0[p]) * 0.5 if p in pos0 else pos0[j] + np.array([0, 0, 0.1])
        if np.linalg.norm(tail - pos0[j]) < 1e-3:
            tail = pos0[j] + np.array([0, 0, 0.05])
        b.tail = tail
        p = parents[j]
        if p in eb:
            b.parent = eb[p]
        eb[j] = b
    bpy.ops.object.mode_set(mode="OBJECT")

    bones = arm_data.bones
    Rl = {j: np.array(bones[bname[j]].matrix_local) for j in keep}
    # desired armature-space pose matrices
    M = np.zeros((F, J, 4, 4))
    for j in keep:
        r0 = rest[j, :3, :3]
        for f in range(F):
            delta = C @ world[f, j, :3, :3] @ r0.T @ C.T
            m = np.eye(4)
            m[:3, :3] = delta @ Rl[j][:3, :3]
            m[:3, 3] = C @ world[f, j, :3, 3]
            M[f, j] = m
    act = bpy.data.actions.new(name)
    ad = arm.animation_data_create()
    ad.action = act
    frames = np.arange(1, F + 1, dtype=np.float64)

    def fill(path, idx, vals):
        fc = act.fcurve_ensure_for_datablock(arm, path, index=idx) if hasattr(act, "fcurve_ensure_for_datablock") \
            else act.fcurves.new(path, index=idx)
        fc.keyframe_points.add(F)
        co = np.empty(2 * F)
        co[0::2], co[1::2] = frames, vals
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", [2] * F)
        fc.update()

    for j in keep:
        pb = arm.pose.bones[bname[j]]
        pb.rotation_mode = "QUATERNION"
        p = parents[j] if parents[j] in Rl else None
        local_rest = Rl[j] if p is None else np.linalg.inv(Rl[p]) @ Rl[j]
        q = np.zeros((F, 4))
        loc = np.zeros((F, 3))
        for f in range(F):
            parent_pose = np.eye(4) if p is None else M[f, p]
            basis = np.linalg.inv(local_rest) @ np.linalg.inv(parent_pose) @ M[f, j]
            qq = Matrix(basis[:3, :3].tolist()).to_quaternion()
            q[f] = (qq.w, qq.x, qq.y, qq.z)
            loc[f] = basis[:3, 3]
        for f in range(1, F):
            if np.dot(q[f], q[f - 1]) < 0:
                q[f] *= -1
        path = f'pose.bones["{pb.name}"]'
        for c in range(4):
            fill(path + ".rotation_quaternion", c, q[:, c])
        if p is None:
            for c in range(3):
                fill(path + ".location", c, loc[:, c])
    scn = bpy.context.scene
    scn.render.fps = int(round(fps))
    scn.render.fps_base = scn.render.fps / fps
    scn.frame_start, scn.frame_end = 1, F
    return arm
