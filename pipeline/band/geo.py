"""Small triangle-soup modeller for the band's risers and instruments (metres, Z up).

Soup(v, f, m): vertices, triangles and one material name per triangle, the format blender_util.to_object() takes.
Every primitive takes a centre/endpoints in world space plus an optional frame (3x3, columns = local x, y, z).
"""
from __future__ import annotations

import math

import numpy as np


def frame_from(z, up=(0.0, 0.0, 1.0)):
    """Orthonormal frame whose third column is z (unit), first column horizontal-ish."""
    z = np.asarray(z, float)
    z = z / np.linalg.norm(z)
    u = np.asarray(up, float)
    if abs(np.dot(u, z)) > 0.95:
        u = np.array([1.0, 0, 0]) if abs(z[0]) < 0.9 else np.array([0, 1.0, 0])
    x = np.cross(u, z)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    return np.stack([x, y, z], 1)


def rot_z(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def rot_x(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[1.0, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return np.array([[c, 0, s], [0, 1.0, 0], [-s, 0, c]])


class Soup:
    def __init__(self):
        self.v, self.f, self.m = [], [], []

    def _add(self, verts, faces, mat):
        n = len(self.v)
        self.v += [tuple(map(float, p)) for p in verts]
        self.f += [tuple(int(i) + n for i in t) for t in faces]
        self.m += [mat] * len(faces)

    def extend(self, other: "Soup", R=None, t=(0, 0, 0)):
        R = np.eye(3) if R is None else np.asarray(R)
        V = np.asarray(other.v) @ R.T + np.asarray(t)
        n = len(self.v)
        self.v += [tuple(p) for p in V]
        self.f += [tuple(i + n for i in f) for f in other.f]
        self.m += list(other.m)

    def box(self, c, s, mat, R=None, mats=None):
        """Box at centre c, size s (x, y, z) in frame R. mats: per-side override {'+x': name, ...}."""
        hx, hy, hz = s[0] / 2, s[1] / 2, s[2] / 2
        p = np.array([[-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
                      [-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]])
        if R is not None:
            p = p @ np.asarray(R).T
        p = p + np.asarray(c, float)
        sides = {"-z": [[0, 2, 1], [0, 3, 2]], "+z": [[4, 5, 6], [4, 6, 7]], "-y": [[0, 1, 5], [0, 5, 4]],
                 "+x": [[1, 2, 6], [1, 6, 5]], "+y": [[2, 3, 7], [2, 7, 6]], "-x": [[3, 0, 4], [3, 4, 7]]}
        for k, f in sides.items():
            self._add(p, f, (mats or {}).get(k, mat))

    def beam(self, a, b, t, mat, up=(0, 0, 1)):
        a, b = np.asarray(a, float), np.asarray(b, float)
        L = np.linalg.norm(b - a)
        if L < 1e-6:
            return
        self.box((a + b) / 2, (t, t, L), mat, frame_from(b - a, up))

    def cyl(self, c, r, h, mat, axis=(0, 0, 1), seg=24, cap=True, cap_mat=None, rx=None, ry=None, R=None):
        """Cylinder (or elliptic cylinder rx, ry) from c along axis for length h. R overrides the frame."""
        F = np.asarray(R) if R is not None else frame_from(axis)
        rx, ry = rx or r, ry or r
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        ring = np.c_[rx * np.cos(ang), ry * np.sin(ang), np.zeros(seg)]
        lo = ring @ F.T + c
        hi = (ring + [0, 0, h]) @ F.T + c
        v = np.r_[lo, hi, [np.asarray(c, float)], [np.asarray(c, float) + F[:, 2] * h]]
        side, caps = [], []
        for i in range(seg):
            j = (i + 1) % seg
            side += [[i, j, seg + j], [i, seg + j, seg + i]]
            caps += [[2 * seg, j, i], [2 * seg + 1, seg + i, seg + j]]
        self._add(v, side, mat)
        if cap:
            self._add(v, caps, cap_mat or mat)

    def tube(self, a, b, r, mat, seg=10):
        a, b = np.asarray(a, float), np.asarray(b, float)
        d = b - a
        L = np.linalg.norm(d)
        if L > 1e-6:
            self.cyl(a, r, L, mat, axis=d, seg=seg)

    def path(self, pts, r, mat, seg=8):
        for a, b in zip(pts, pts[1:]):
            self.tube(a, b, r, mat, seg)
        for p in pts[1:-1]:  # knuckles so bends are closed
            self.sphere(p, r, mat, seg=seg)

    def sphere(self, c, r, mat, seg=12, sz=1.0):
        rings = seg // 2
        v, f = [], []
        for i in range(rings + 1):
            th = math.pi * i / rings
            for j in range(seg):
                ph = 2 * math.pi * j / seg
                v.append((c[0] + r * math.sin(th) * math.cos(ph), c[1] + r * math.sin(th) * math.sin(ph),
                          c[2] + sz * r * math.cos(th)))
        for i in range(rings):
            for j in range(seg):
                a, b = i * seg + j, i * seg + (j + 1) % seg
                f += [[a, b + seg, b], [a, a + seg, b + seg]]
        self._add(v, f, mat)

    def cymbal(self, c, r, mat, normal=(0, 0, 1), seg=28, rise=0.035):
        """A shallow cone (bell up) facing normal."""
        F = frame_from(normal)
        ang = np.linspace(0, 2 * np.pi, seg, endpoint=False)
        bell = np.c_[0.18 * r * np.cos(ang), 0.18 * r * np.sin(ang), np.full(seg, rise)]
        rim = np.c_[r * np.cos(ang), r * np.sin(ang), np.zeros(seg)]
        top = np.array([[0, 0, rise + 0.012]])
        v = np.r_[rim, bell, top] @ F.T + np.asarray(c, float)
        f = []
        for i in range(seg):
            j = (i + 1) % seg
            f += [[i, j, seg + j], [i, seg + j, seg + i], [seg + i, seg + j, 2 * seg]]
            f += [[i, seg + j, j], [i, seg + i, seg + j]]  # underside (two-sided look)
        self._add(v, f, mat)

    def quad(self, a, b, c, d, mat):
        self._add([a, b, c, d], [[0, 1, 2], [0, 2, 3]], mat)
