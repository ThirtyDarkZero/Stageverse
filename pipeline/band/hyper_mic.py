"""Rob's handheld microphone and the grip that holds it.

A plain dynamic handheld mic (no brand): matte black handle tapering to the tail, a satin steel ball grille and a thin
gold ring between them, about 162 mm long with a 51 mm grille. It is modelled by revolving a profile (a turned part,
so it stays procedural; see 3d-model-generation in project notes) and is skinned rigidly to his hand.

The grip: his right fingers and thumb curl round the handle. `grip_quats(arm)` works out each finger joint's curl axis
from the rig itself (the axis that brings the finger toward the palm) and returns pose-basis quaternions; retarget_rot
applies them to every frame of his clips (`write_fbx(..., grip=...)`), so the hand stays closed on the mic whatever the
move does with the arm.

    from hyper_mic import hold, grip_quats
    mic = hold(arm, mesh)            # inside prep_rob, before the join
"""
from __future__ import annotations

import math

import bpy  # type: ignore
import numpy as np
from mathutils import Quaternion, Vector  # type: ignore

LENGTH = 0.162
# (z from the tail, radius) in metres: tail cap, tapering handle, gold ring, ball grille
PROFILE = [(0.0, 0.0), (0.0, 0.0115), (0.004, 0.0125), (0.06, 0.0150), (0.098, 0.0175), (0.104, 0.0185),
           (0.106, 0.0205), (0.110, 0.0205)]
BALL_R = 0.0255
BALL_Z = 0.110 + BALL_R * 0.86  # the ball sits on the ring, cut flat underneath
# degrees of curl per joint: knuckle, middle, tip (a firm fist round a 30-36 mm handle)
CURL = {"index": (62, 70, 35), "middle": (68, 72, 35), "ring": (72, 72, 35), "pinky": (76, 70, 35)}
THUMB = (20, 28, 25)
FINGERS = ("index", "middle", "ring", "pinky")


def _mat(name, color, metal, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    return m


def make_mic(seg=48) -> object:
    """The mic along +z, tail at the origin."""
    verts, faces = [], []
    rings = []
    for z, r in PROFILE:
        rings.append(len(verts))
        verts += [(r * math.cos(2 * math.pi * k / seg), r * math.sin(2 * math.pi * k / seg), z) for k in range(seg)]
    body_faces = []
    for i in range(len(PROFILE) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(seg):
            body_faces.append((a + k, a + (k + 1) % seg, b + (k + 1) % seg, b + k))
    nb = len(body_faces)
    # ball grille: a sphere, flattened where it meets the ring
    lat = 20
    start = len(verts)
    for i in range(lat + 1):
        th = math.pi * i / lat
        for k in range(seg):
            ph = 2 * math.pi * k / seg
            x, y, z = BALL_R * math.sin(th) * math.cos(ph), BALL_R * math.sin(th) * math.sin(ph), BALL_R * math.cos(th)
            verts.append((x, y, max(z + BALL_Z, PROFILE[-1][0])))
    ball = []
    for i in range(lat):
        for k in range(seg):
            a = start + i * seg
            b = a + seg
            ball.append((a + k, b + k, b + (k + 1) % seg, a + (k + 1) % seg))
    me = bpy.data.meshes.new("Mic")
    me.from_pydata(verts, [], body_faces + ball)
    me.update()
    ob = bpy.data.objects.new("Mic", me)
    bpy.context.collection.objects.link(ob)
    for m in (_mat("M_Mic_Body", (0.015, 0.015, 0.016), 0.2, 0.55), _mat("M_Mic_Grille", (0.62, 0.62, 0.64), 1.0, 0.38),
              _mat("M_Mic_Ring", (0.83, 0.66, 0.30), 1.0, 0.25)):
        me.materials.append(m)
    ring_z = (PROFILE[-3][0], PROFILE[-1][0])
    for i, p in enumerate(me.polygons):
        if i >= nb:
            p.material_index = 1
        elif ring_z[0] - 1e-6 <= min(me.vertices[v].co.z for v in p.vertices) and \
                max(me.vertices[v].co.z for v in p.vertices) <= ring_z[1] + 1e-6:
            p.material_index = 2
        p.use_smooth = True
    return ob


def _tip(arm, name):
    return np.array(arm.matrix_world @ arm.pose.bones[name].tail)


def _axis_curl(arm, bone, n, across):
    """The local axis (+/-x or +/-z) whose rotation curls this bone's tip toward the palm side `n` with the least
    sideways swing."""
    pb = arm.pose.bones[bone]
    pb.rotation_mode = "QUATERNION"
    t0 = _tip(arm, bone)
    best, best_s = None, -1e9
    for ax in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
        pb.rotation_quaternion = Quaternion(Vector(ax), math.radians(30))
        bpy.context.view_layer.update()
        d = _tip(arm, bone) - t0
        s = d @ n - abs(d @ across)
        if s > best_s:
            best, best_s = ax, s
    pb.rotation_quaternion = Quaternion()
    bpy.context.view_layer.update()
    return best


def _axis_toward(arm, bone, target):
    """The local axis (+/-x or +/-z) whose rotation brings this bone's tip toward `target`."""
    pb = arm.pose.bones[bone]
    pb.rotation_mode = "QUATERNION"
    best, best_d = None, 1e9
    for ax in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
        pb.rotation_quaternion = Quaternion(Vector(ax), math.radians(30))
        bpy.context.view_layer.update()
        d = np.linalg.norm(_tip(arm, bone) - target)
        if d < best_d:
            best, best_d = ax, d
    pb.rotation_quaternion = Quaternion()
    bpy.context.view_layer.update()
    return best


def palm_frame(arm, side="r"):
    """fdir (wrist -> knuckles), across (pinky -> index) and n (the way the palm faces)."""
    bones = arm.data.bones
    mw = arm.matrix_world
    hand = np.array(mw @ bones[f"hand_{side}"].head_local)
    kn = [np.array(mw @ bones[f"{f}_01_{side}"].head_local) for f in FINGERS]
    fdir = np.mean(kn, 0) - hand
    fdir /= np.linalg.norm(fdir)
    across = kn[0] - kn[3]
    across -= fdir * (across @ fdir)
    across /= np.linalg.norm(across)
    n = np.cross(fdir, across)
    thumb_tip = np.array(mw @ bones[f"thumb_03_{side}"].tail_local)
    if (thumb_tip - np.mean(kn, 0)) @ n < 0:  # the thumb sits in front of the palm
        n = -n
    return hand, np.mean(kn, 0), fdir, across, n


def grip_quats(arm, side="r") -> dict:
    """Pose-basis quaternions (w, x, y, z) that close his hand round the mic."""
    hand, knuck, fdir, across, n = palm_frame(arm, side)
    out = {}
    for f in FINGERS:
        for j, deg in enumerate(CURL[f]):
            b = f"{f}_{j + 1:02d}_{side}"
            out[b] = tuple(Quaternion(Vector(_axis_curl(arm, b, n, across)), math.radians(deg)))
    mw = arm.matrix_world
    target = np.array(mw @ arm.data.bones[f"middle_02_{side}"].head_local) + n * 0.03
    for j, deg in enumerate(THUMB):
        b = f"thumb_{j + 1:02d}_{side}"
        out[b] = tuple(Quaternion(Vector(_axis_toward(arm, b, target)), math.radians(deg)))
    return out


def apply_grip(arm, quats):
    for b, q in quats.items():
        pb = arm.pose.bones[b]
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion(q)
    bpy.context.view_layer.update()


def clear_pose(arm):
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion()
        pb.location = (0, 0, 0)
    bpy.context.view_layer.update()


def hold(arm, body=None, side="r", name="Mic"):
    """Make the mic and put it in his closed hand (rest pose), skinned to the hand bone."""
    q = grip_quats(arm, side)
    apply_grip(arm, q)
    mw = arm.matrix_world
    pbs = arm.pose.bones
    # where the closed fingers wrap: the mean of the middle joints of the four fingers, and the palm
    mids = np.array([np.array(mw @ pbs[f"{f}_02_{side}"].head) for f in FINGERS])
    knuck = np.array([np.array(mw @ pbs[f"{f}_01_{side}"].head) for f in FINGERS])
    hand = np.array(mw @ pbs[f"hand_{side}"].head)
    across = knuck[0] - knuck[3]  # pinky -> index: the mic's axis, grille out past the index finger and thumb
    across /= np.linalg.norm(across)
    # handle centre: between the palm (knuckle line, pulled back toward the wrist a little) and the curled fingers
    palm = knuck.mean(0) + (hand - knuck.mean(0)) * 0.25
    centre = (palm + mids.mean(0)) / 2
    centre -= across * (centre - knuck.mean(0)) @ across  # centred on the knuckle line along the axis
    clear_pose(arm)
    # rest-pose position: carry the grip-pose frame back with the hand bone (the hand itself is not rotated)
    ob = make_mic()
    me = ob.data
    co = np.array([v.co[:] for v in me.vertices])
    z = across
    x = np.cross(z, (0, 0, 1.0))
    if np.linalg.norm(x) < 1e-3:
        x = np.cross(z, (1.0, 0, 0))
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    R = np.stack([x, y, z], 1)
    grip_z = 0.056  # the hand sits low on the handle, a finger-width below the ring
    world = (co - (0, 0, grip_z)) @ R.T + centre
    me.vertices.foreach_set("co", world.ravel())
    me.update()
    ob.name = name
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    ob.vertex_groups.new(name=f"hand_{side}").add(list(range(len(me.vertices))), 1.0, "REPLACE")
    ob.modifiers.new("Armature", "ARMATURE").object = arm
    print(f"mic: in his {side} hand, {LENGTH * 1000:.0f} mm, grip on {len(q)} joints")
    return ob, q
