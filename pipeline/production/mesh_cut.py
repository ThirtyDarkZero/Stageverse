"""Cut box-shaped openings out of a mesh exactly (doorways through walls, wells through slabs).

A cut is a box standing on the venue: {"origin": [x, y], "out": [nx, ny], "u": [from, to], "v": [from, to],
"z": [from, to]} with u measured from the origin along `out`, v along the horizontal at right angles to it (out turned
a quarter turn to the left) and z up. Every face that reaches into a box is split along the box's faces; the pieces
outside stay (with the face's material, smoothing and texture coordinates), the part inside goes.
"""
from __future__ import annotations

import numpy as np


def box_coords(W, cut):
    """World points -> the cut's own (u, v, z)."""
    o, n = np.asarray(cut["origin"], float), np.asarray(cut["out"], float)
    t = np.array([-n[1], n[0]])
    d = W[..., :2] - o
    return np.stack([d @ n, d @ t, W[..., 2]], -1)


def _split(C, A, axis, bound, keep_above):
    """A convex polygon (box coordinates C, attributes A) split by the plane C[axis] = bound.
    -> (the part on the keep side, the part on the other side); either may be None."""
    s = (C[:, axis] - bound) * (1.0 if keep_above else -1.0)
    if (s >= -1e-9).all():
        return (C, A), None
    if (s <= 1e-9).all():
        return None, (C, A)
    keep, other = [], []
    k = len(C)
    for i in range(k):
        j = (i + 1) % k
        (keep if s[i] >= 0 else other).append((C[i], A[i]))
        if (s[i] > 1e-9 and s[j] < -1e-9) or (s[i] < -1e-9 and s[j] > 1e-9):
            f = s[i] / (s[i] - s[j])
            q = (C[i] + f * (C[j] - C[i]), A[i] + f * (A[j] - A[i]))
            keep.append(q)
            other.append(q)
    pack = lambda L: (np.array([q[0] for q in L]), np.array([q[1] for q in L])) if len(L) >= 3 else None  # noqa: E731
    return pack(keep), pack(other)


def cut_polygon(W, A, cut):
    """One convex polygon (world points W, per-corner attributes A) against one box.
    -> None if the polygon does not reach into the box, else the list of attribute polygons left outside it."""
    C = box_coords(W, cut)
    lo = np.array([cut["u"][0], cut["v"][0], cut["z"][0]])
    hi = np.array([cut["u"][1], cut["v"][1], cut["z"][1]])
    if (C.max(0) <= lo).any() or (C.min(0) >= hi).any():
        return None
    inside, outside = (C, np.asarray(A, float)), []
    for axis in range(3):
        for bound, above in ((lo[axis], True), (hi[axis], False)):
            inside, off = _split(inside[0], inside[1], axis, bound, above)
            if off is not None:
                outside.append(off[1])
            if inside is None:
                return None            # nothing of it is inside after all
    return outside


def cut_triangles(T, cuts):
    """Plain triangles (n, 3, 3) against every cut. -> the triangles that are left."""
    out = []
    touched = np.zeros(len(T), bool)
    for cut in cuts:
        C = box_coords(T, cut)
        lo = np.array([cut["u"][0], cut["v"][0], cut["z"][0]])
        hi = np.array([cut["u"][1], cut["v"][1], cut["z"][1]])
        touched |= ((C.max(1) > lo) & (C.min(1) < hi)).all(1)
    for tri in T[touched]:
        polys = [tri]
        for cut in cuts:
            nxt = []
            for p in polys:
                r = cut_polygon(p, p, cut)
                nxt += [p] if r is None else r
            polys = nxt
        for p in polys:
            for k in range(1, len(p) - 1):
                out.append(p[[0, k, k + 1]])
    out = np.array(out, T.dtype).reshape(-1, 3, 3)
    return np.concatenate([T[~touched], out]), int(touched.sum())


def cut_bmesh(bm, matrix_world, cuts):
    """Every face of a bmesh against every cut, in place. -> how many faces were cut"""
    mw = np.asarray(matrix_world, float)
    uv_layers = list(bm.loops.layers.uv.values())
    width = 3 + 2 * len(uv_layers)
    kill, made = [], []
    for f in bm.faces:
        V = np.array([list(v.co) for v in f.verts])
        W = V @ mw[:3, :3].T + mw[:3, 3]
        near = False
        for cut in cuts:
            C = box_coords(W, cut)
            if (C.max(0) > [cut["u"][0], cut["v"][0], cut["z"][0]]).all() and (C.min(0) < [cut["u"][1], cut["v"][1], cut["z"][1]]).all():
                near = True
                break
        if not near:
            continue
        A = np.zeros((len(V), width))
        A[:, :3] = V
        for i, ul in enumerate(uv_layers):
            A[:, 3 + 2 * i:5 + 2 * i] = [list(l[ul].uv) for l in f.loops]
        # the face as a fan of triangles (convex pieces), each against every cut in turn
        polys = [A[[0, k, k + 1]] for k in range(1, len(V) - 1)]
        changed = False
        for cut in cuts:
            nxt = []
            for p in polys:
                r = cut_polygon(p[:, :3] @ mw[:3, :3].T + mw[:3, 3], p, cut)
                if r is None:
                    nxt.append(p)
                else:
                    changed = True
                    nxt += r
            polys = nxt
        if changed:
            kill.append(f)
            made.append((f.material_index, f.smooth, polys))
    import bmesh  # type: ignore
    for mat, smooth, polys in made:
        for p in polys:
            for k in range(1, len(p) - 1):
                tri = p[[0, k, k + 1]]
                if np.linalg.norm(np.cross(tri[1, :3] - tri[0, :3], tri[2, :3] - tri[0, :3])) < 1e-9:
                    continue
                try:
                    nf = bm.faces.new([bm.verts.new(tuple(q[:3])) for q in tri])
                except ValueError:
                    continue
                nf.material_index, nf.smooth = mat, smooth
                for i, ul in enumerate(uv_layers):
                    for l, q in zip(nf.loops, tri):
                        l[ul].uv = tuple(q[3 + 2 * i:5 + 2 * i])
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    return len(kill)
