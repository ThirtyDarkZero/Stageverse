"""Pose a UE4-mannequin rig (the scanned people) frame by frame from a few targets, and capture the result as a clip.

Each frame: pelvis offset and tilt, world-axis turns for the spine, neck and head, two-bone IK for both legs to the
feet and both arms to the wrists (elbow and knee hints), explicit hand orientation (fingers direction + palm normal)
and a finger curl. Everything is set with pose_bone.matrix in hierarchy order, so Blender works out the basis.

Coordinates are world metres with the person facing -y, +x their left, z up (as the scanned people import).
"""
from __future__ import annotations

import math

import bpy  # type: ignore
import numpy as np
from mathutils import Matrix, Quaternion, Vector  # type: ignore

FINGERS = ("index", "middle", "ring", "pinky")


def V(x):
    return Vector((float(x[0]), float(x[1]), float(x[2])))


def euler_world(rx=0.0, ry=0.0, rz=0.0) -> Matrix:
    """World-axis rotation (degrees): x pitches forward/back (+ = lean forward for a -y facer), y rolls, z yaws."""
    return (Matrix.Rotation(math.radians(rz), 3, "Z") @ Matrix.Rotation(math.radians(ry), 3, "Y")
            @ Matrix.Rotation(math.radians(rx), 3, "X"))


class Poser:
    def __init__(self, arm):
        self.arm = arm
        self.mw = arm.matrix_world.copy()
        self.mwi = self.mw.inverted()
        self.w3 = self.mw.to_3x3()
        self.scale = self.w3.col[0].length  # armature units -> metres
        self.w3n = self.w3.normalized()
        for pb in arm.pose.bones:
            pb.rotation_mode = "QUATERNION"
        self.rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
        self.names = [b.name for b in arm.data.bones]
        bpy.context.view_layer.update()
        self.palm = {s: self._palm_local(s) for s in "lr"}

    # --- world helpers -------------------------------------------------------------------------------------------
    def rest_head(self, b):
        return self.mw @ self.rest[b].translation

    def rest_tail(self, b):
        return self.mw @ self.arm.data.bones[b].tail_local

    def head(self, b):
        return self.mw @ self.arm.pose.bones[b].head

    def tail(self, b):
        return self.mw @ self.arm.pose.bones[b].tail

    def world_matrix(self, b):
        return self.mw @ self.arm.pose.bones[b].matrix

    def skin(self, b):
        """Current skinning transform of bone b (world): pose @ rest^-1."""
        return self.mw @ self.arm.pose.bones[b].matrix @ self.rest[b].inverted() @ self.mwi

    def _palm_local(self, s):
        """Palm normal (pointing out of the palm) in the hand bone's local frame, from the rest finger layout."""
        hand = self.rest[f"hand_{s}"]
        y = (self.arm.data.bones[f"middle_01_{s}"].head_local - hand.translation).normalized()
        t = self.arm.data.bones[f"thumb_01_{s}"].head_local - hand.translation
        m = self.arm.data.bones[f"middle_01_{s}"].head_local - hand.translation
        side = (t - m)
        side -= y * side.dot(y)
        n = y.cross(side).normalized()
        # in the rest A-pose the palms face the thighs: toward the body and down
        want = self.w3n.inverted() @ Vector(((-1 if s == "l" else 1), 0, -0.6))
        if n.dot(want) < 0:
            n = -n
        return hand.to_3x3().inverted() @ n

    # --- setting -------------------------------------------------------------------------------------------------
    def reset(self):
        for pb in self.arm.pose.bones:
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.location = (0, 0, 0)
            pb.scale = (1, 1, 1)
        bpy.context.view_layer.update()

    def set_world_rot(self, b, R: Matrix):
        """Turn bone b by R about world axes (relative to its rest orientation)."""
        rr = self.w3n @ self.rest[b].to_3x3()
        pb = self.arm.pose.bones[b]
        pb.rotation_quaternion = (rr.inverted() @ R @ rr).to_quaternion()

    def set_pelvis(self, offset=(0, 0, 0), R: Matrix | None = None):
        b = "pelvis"
        pb = self.arm.pose.bones[b]
        rest3 = self.rest[b].to_3x3()
        d_arm = self.w3.inverted() @ V(offset)
        pb.location = rest3.inverted() @ d_arm
        if R is not None:
            self.set_world_rot(b, R)

    def update(self):
        bpy.context.view_layer.update()

    def _aim(self, b, child, target_world):
        """Turn bone b (already placed by its parent) so the limb toward `child` points at target_world (minimal
        rotation). The imported UE4 bones' tails do not follow the limb, so the child joint gives the direction."""
        pb = self.arm.pose.bones[b]
        M = self.world_matrix(b)
        cur = (self.head(child) - self.head(b)).normalized()
        want = (target_world - self.head(b)).normalized()
        q = cur.rotation_difference(want)
        R = q.to_matrix() @ M.to_3x3().normalized()
        newM = R.to_4x4()
        newM.translation = M.translation
        pb.matrix = self.mwi @ newM @ Matrix.Diagonal(Vector((self.scale,) * 3)).to_4x4()
        self.update()

    END = {"lowerarm_l": "hand_l", "lowerarm_r": "hand_r", "calf_l": "foot_l", "calf_r": "foot_r"}

    def two_bone(self, upper, lower, end_target, hint):
        """IK: upper/lower bones so the end joint (hand/foot head) reaches end_target, elbow/knee toward hint."""
        end = self.END[lower]
        S = self.head(upper)
        a = (self.rest_head(lower) - self.rest_head(upper)).length
        b = (self.rest_head(end) - self.rest_head(lower)).length
        T = V(end_target)
        d = T - S
        L = min(d.length, (a + b) * 0.999)
        L = max(L, abs(a - b) * 1.001 + 1e-4)
        dn = d.normalized()
        T = S + dn * L
        x = (a * a - b * b + L * L) / (2 * L)
        h = math.sqrt(max(a * a - x * x, 0.0))
        hv = V(hint) - dn * V(hint).dot(dn)
        if hv.length < 1e-6:
            hv = Vector((0, 0, 1)) - dn * dn.z
        E = S + dn * x + hv.normalized() * h
        self._aim(upper, lower, E)
        self._aim(lower, end, T)
        return E

    def orient(self, b, fingers, palm, side):
        """Set bone b (a hand) to world orientation: its fingers axis along `fingers`, palm normal along `palm`."""
        pb = self.arm.pose.bones[b]
        M = self.world_matrix(b)
        M3 = M.to_3x3().normalized()
        y_cur = (self.head(f"middle_01_{side}") - self.head(b)).normalized()
        n_cur = (M3 @ self.palm[side]).normalized()
        f = V(fingers).normalized()
        n = V(palm)
        n = (n - f * n.dot(f)).normalized()
        n_cur = (n_cur - y_cur * n_cur.dot(y_cur)).normalized()
        Bc = Matrix((y_cur, n_cur, y_cur.cross(n_cur))).transposed()
        Bd = Matrix((f, n, f.cross(n))).transposed()
        R = Bd @ Bc.transposed() @ M3
        newM = R.to_4x4()
        newM.translation = M.translation
        pb.matrix = self.mwi @ newM @ Matrix.Diagonal(Vector((self.scale,) * 3)).to_4x4()
        self.update()

    def curl(self, side, amount_deg, thumb_deg=None, spread=0.0):
        """Curl the fingers of one hand toward the palm (each joint by amount_deg; thumb by thumb_deg)."""
        hand = self.rest[f"hand_{side}"].to_3x3()
        y = (self.rest_head(f"middle_01_{side}") - self.rest_head(f"hand_{side}")).normalized()
        n = (self.w3n @ hand @ self.palm[side]).normalized()
        axis = y.cross(n).normalized()
        amt = amount_deg if isinstance(amount_deg, (list, tuple)) else [amount_deg] * 4
        for k, fn in enumerate(FINGERS):
            for j in (1, 2, 3):
                b = f"{fn}_0{j}_{side}"
                if b in self.rest:
                    a = amt[k] * (0.8 if j == 1 else 1.0)
                    R = Matrix.Rotation(math.radians(a), 3, axis)
                    if j == 1 and spread:
                        R = Matrix.Rotation(math.radians(spread * (k - 1.5)), 3, n) @ R
                    self.set_world_rot(b, R)
        td = amount_deg * 0.5 if thumb_deg is None and not isinstance(amount_deg, (list, tuple)) else (thumb_deg or 20)
        for j in (2, 3):
            b = f"thumb_0{j}_{side}"
            if b in self.rest:
                self.set_world_rot(b, Matrix.Rotation(math.radians(td), 3, axis))

    def foot_flat(self, side, yaw_deg=0.0, pitch_deg=0.0):
        """Keep the foot at its rest orientation (flat), turned by yaw and pitched (toe up +)."""
        b = f"foot_{side}"
        pb = self.arm.pose.bones[b]
        M = self.world_matrix(b)
        R = euler_world(rz=yaw_deg) @ Matrix.Rotation(math.radians(-pitch_deg), 3, "X") @ \
            (self.w3n @ self.rest[b].to_3x3())
        newM = R.normalized().to_4x4()
        newM.translation = M.translation
        pb.matrix = self.mwi @ newM @ Matrix.Diagonal(Vector((self.scale,) * 3)).to_4x4()
        self.update()

    # --- capture -------------------------------------------------------------------------------------------------
    def capture(self):
        """(quats (B, 4), pelvis location (3,)) of the current pose, in the rig's bone order."""
        q = np.array([tuple(self.arm.pose.bones[n].rotation_quaternion.normalized()) for n in self.names])
        loc = np.array(tuple(self.arm.pose.bones["pelvis"].location))
        return q, loc
