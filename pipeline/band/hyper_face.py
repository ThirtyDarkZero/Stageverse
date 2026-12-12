"""A jaw for the Hyper3D people, so their mouths can move with their vocals (Rob 2026-12-07: "i want the lips on
arizona and myself to move syncd to the music").

add_jaw(arm, mesh) finds the mouth on the scanned head (nose tip, chin and the lip line on the face's midline), adds a
"jaw" bone under "head" pivoting just in front of the ears, and moves the lower face (lower lip, chin, jaw line) onto
it with a soft edge at the lip line and toward the neck. The lip-sync clips (pipeline/show/lip_sync.py) rotate only
that bone, as additive animation on top of whatever the body plays. Run inside Blender (bpy), before export.
"""
from __future__ import annotations

import math

import bpy  # type: ignore
import numpy as np
from mathutils import Vector  # type: ignore

JAW = "jaw"


def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def face_frame(arm, mesh):
    """Forward and lateral (horizontal unit vectors) and the face landmarks, in world space."""
    mw = arm.matrix_world
    bones = arm.data.bones
    head = bones["head"]
    hp = mw @ head.head_local
    fwd = None
    for foot, ball in (("foot_l", "ball_l"), ("foot_r", "ball_r")):
        if foot in bones and ball in bones:
            d = (mw @ bones[ball].head_local) - (mw @ bones[foot].head_local)
            d.z = 0
            fwd = d.normalized() if fwd is None else (fwd + d.normalized()).normalized()
    up = Vector((0, 0, 1))
    lat = fwd.cross(up).normalized()  # to the character's right
    V = np.array([mesh.matrix_world @ v.co for v in mesh.data.vertices])
    rel = V - np.array(hp)
    f = rel @ np.array(fwd)
    s = rel @ np.array(lat)
    z = rel[:, 2]
    near = (np.abs(s) < 0.1) & (z > -0.12) & (z < 0.2) & (f > -0.15) & (f < 0.2)
    mid = near & (np.abs(s) < 0.012)
    i_nose = np.where(mid)[0][np.argmax(f[mid])]
    nose_f, nose_z = f[i_nose], z[i_nose]
    # chin: the lowest midline point still near the front of the face (below it the profile recedes to the neck)
    front = mid & (z < nose_z - 0.03) & (f > nose_f - 0.045)
    chin_z = z[front].min() if front.any() else nose_z - 0.075
    mouth_z = nose_z - 0.36 * (nose_z - chin_z)
    # the lip seam: the dip in the face's profile between the upper and the lower lip
    lo, hi = nose_z - 0.6 * (nose_z - chin_z), nose_z - 0.15 * (nose_z - chin_z)
    zs = np.arange(lo, hi, 0.0015)
    prof = np.array([f[mid & (np.abs(z - zz) < 0.001)].max() if (mid & (np.abs(z - zz) < 0.001)).any() else np.nan
                     for zz in zs])
    ok = ~np.isnan(prof)
    if ok.sum() > 8:
        zs, prof = zs[ok], prof[ok]
        k = int(np.argmax(prof[: len(prof) // 2 + 1]))  # lower lip peak (lower half of the window)
        u = len(prof) // 2 + int(np.argmax(prof[len(prof) // 2:]))  # upper lip peak
        if u - k >= 2:
            mouth_z = float(zs[k + int(np.argmin(prof[k:u + 1]))])
    return dict(hp=hp, fwd=fwd, lat=lat, f=f, s=s, z=z, nose_f=nose_f, nose_z=nose_z, chin_z=chin_z, mouth_z=mouth_z)


def add_jaw(arm, mesh, max_lat=0.068):
    """Adds the jaw bone and its weights. Returns the landmarks (heights relative to the head joint, metres)."""
    fr = face_frame(arm, mesh)
    hp, fwd, lat = fr["hp"], fr["fwd"], fr["lat"]
    pivot = hp + fwd * (fr["nose_f"] - 0.085) + Vector((0, 0, fr["nose_z"] - 0.012))
    chin = hp + fwd * (fr["nose_f"] - 0.02) + Vector((0, 0, fr["chin_z"]))
    bpy.context.view_layer.objects.active = arm
    for o in bpy.context.view_layer.objects:
        o.select_set(o is arm)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.data.edit_bones
    if JAW in eb:
        eb.remove(eb[JAW])
    j = eb.new(JAW)
    inv = arm.matrix_world.inverted()
    j.head = inv @ pivot
    j.tail = inv @ chin
    j.parent = eb["head"]
    # roll: local Z points up (off the bone), so local X runs across the face and opening is a rotation about X
    d = (chin - pivot).normalized()
    up = Vector((0, 0, 1))
    j.align_roll(inv.to_3x3() @ (up - d * up.dot(d)).normalized())
    bpy.ops.object.mode_set(mode="OBJECT")
    # weights: below the lip line, in front of the jaw hinge, across the face; soft at every edge
    f, s, z = fr["f"], fr["s"], fr["z"]
    pf = fr["nose_f"] - 0.085
    w = _smooth((fr["mouth_z"] - z + 0.001) / 0.004)  # the lower lip moves whole; only the seam stretches
    w *= _smooth((z - (fr["chin_z"] - 0.045)) / 0.02)  # fade out under the chin toward the throat
    w *= _smooth((f - pf) / 0.03)  # fade out toward the hinge
    w *= _smooth((max_lat - np.abs(s)) / 0.02)  # fade out past the jaw line
    # the throat below the chin stays on the neck: only the part of the underside in front of the hinge moves
    w *= np.where(z < fr["chin_z"], _smooth((f - (fr["nose_f"] - 0.07)) / 0.03), 1.0)
    idx = np.where(w > 0.01)[0]
    groups = {g.index: g.name for g in mesh.vertex_groups}
    jg = mesh.vertex_groups.get(JAW) or mesh.vertex_groups.new(name=JAW)
    head_like = {n for n in groups.values() if n in ("head", "neck_01", "neck_02")}
    n = 0
    for i in idx:
        v = mesh.data.vertices[i]
        tot = sum(g.weight for g in v.groups if groups.get(g.group) in head_like)
        if tot < 0.5:  # not the head (e.g. a chain or the mic near the face in rest pose)
            continue
        k = float(w[i])
        for g in v.groups:
            if groups.get(g.group) in head_like:
                g.weight *= (1 - k)
        jg.add([int(i)], k * tot, "REPLACE")
        n += 1
    return {"verts": n, "mouth_below_head_m": round(float(fr["mouth_z"]), 3),
            "chin_below_head_m": round(float(fr["chin_z"]), 3), "nose_front_m": round(float(fr["nose_f"]), 3)}


def open_test(arm, deg=18.0):
    """Pose the jaw open (for a preview render)."""
    pb = arm.pose.bones[JAW]
    pb.rotation_mode = "XYZ"
    pb.rotation_euler = (math.radians(deg), 0, 0)
