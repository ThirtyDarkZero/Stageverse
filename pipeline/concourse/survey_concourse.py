"""Measure the concourses in the stadium model, so the fit-out lands on real floors and walls (Blender, bpy + numpy).

Writes pipeline/concourse/concourse_survey.json (venue frame, metres, field centre origin, theta from +X):
  level6    the main concourse at z 33.08: per half degree the face of the long wall on its bowl side (the 5.6 m high
            box under the 300 level), per degree the outer edge of the 11.2 m high covered arcade, and the 72 big
            perimeter columns (x, y, radius)
  level300  the four view decks at z 38.7 (on top of that box, open to the bowl): walkable runs per degree
  level400  the open-air upper concourse at z 48.52 with its pod buildings: walkable runs per degree, each marked
            open (sky above) or covered (inside or under a pod)

  /tmp/claude-0/bpyenv/bin/python3.11 -I pipeline/concourse/survey_concourse.py
"""
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "obsidian"))
import build_obsidian_branding as branding  # noqa: E402  (venue_triangles, Space)

OUT = HERE / "concourse_survey.json"
Z6, Z300, Z400 = 33.08, 38.70, 48.52
R = np.arange(90.0, 230.0, 0.5)


def runs(mask, gap=0, least=4):
    """Index runs of True in a 1D mask -> [(first, last)], at least `least` long."""
    out, s = [], None
    for j, v in enumerate(mask):
        if v and s is None:
            s = j
        if not v and s is not None:
            if j - s >= least:
                out.append((s, j - 1))
            s = None
    if s is not None and len(mask) - s >= least:
        out.append((s, len(mask) - 1))
    return out


def scan(space, z0):
    """Per degree and per 0.5 m of radius: is there floor at z0, can you stand there, how high is the room."""
    fl = np.zeros((360, len(R)), bool)
    cl = np.zeros((360, len(R)), bool)
    hd = np.full((360, len(R)), np.inf, np.float32)
    for i in range(360):
        c, s = math.cos(math.radians(i)), math.sin(math.radians(i))
        for j, r in enumerate(R):
            x, y = r * c, r * s
            f = space.floor_below(x, y, z0 + 0.4)
            if f is None or abs(f - z0) > 0.3:
                continue
            fl[i, j] = True
            zz, _ = space._cell(x, y)
            up = zz[zz > z0 + 0.5]
            if len(up):
                hd[i, j] = float(up.min()) - z0
            cl[i, j] = space.clear(x, y, z0 + 0.3, z0 + 2.4)
    return fl, cl, hd


def median_wrap(a, w=3):
    out = a.copy()
    for i in range(len(a)):
        v = a[[(i + k) % len(a) for k in range(-w, w + 1)]]
        if np.isfinite(v).sum():
            out[i] = np.nanmedian(v)
    return out


class Rays:
    """Exact rays against the triangles in a height band."""

    def __init__(self, T, z0, z1):
        z = T[:, :, 2]
        self.T = T[(z.max(1) > z0) & (z.min(1) < z1)]
        self.A = self.T[:, 0]
        self.E1, self.E2 = self.T[:, 1] - self.A, self.T[:, 2] - self.A

    def hit(self, o, d, tmax):
        pv = np.cross(d, self.E2)
        det = (self.E1 * pv).sum(1)
        ok = np.abs(det) > 1e-12
        inv = np.where(ok, 1 / np.where(ok, det, 1), 0)
        tv = o - self.A
        u = (tv * pv).sum(1) * inv
        qv = np.cross(tv, self.E1)
        v = (qv @ d) * inv
        t = (self.E2 * qv).sum(1) * inv
        h = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 0.01) & (t < tmax)
        return float(t[h].min()) if h.any() else None


def level6(space, T):
    fl, cl, hd = scan(space, Z6)
    r_wall, r_out = np.full(360, np.nan), np.full(360, np.nan)
    for i in range(360):
        tall = np.where(fl[i] & (hd[i] > 10.5) & (hd[i] < 12.0))[0]
        if len(tall) < 6:
            continue
        run = max(np.split(tall, np.where(np.diff(tall) > 3)[0] + 1), key=len)
        r_wall[i], r_out[i] = R[run[0]], R[run[-1]]
    r_wall, r_out = median_wrap(r_wall), median_wrap(r_out)
    rays = Rays(T, Z6 + 0.2, Z6 + 5.0)
    face = []
    for th in np.arange(0, 360, 0.5):
        i = int(th) % 360
        c, s = math.cos(math.radians(th)), math.sin(math.radians(th))
        r0 = (r_wall[i] + r_out[i]) / 2
        best = None
        for z in (Z6 + 0.6, Z6 + 2.2, Z6 + 4.2):
            t = rays.hit(np.array([r0 * c, r0 * s, z]), np.array([-c, -s, 0.0]), 40.0)
            if t is not None:
                best = r0 - t if best is None else max(best, r0 - t)
        face.append(best if best is not None else r_wall[i] - 0.5)
    face = median_wrap(np.array(face), 2)
    # the big round columns: slice the model 3 m above the floor and keep the circles
    z = Z6 + 3.0
    zt = T[:, :, 2]
    pts = []
    for t in T[(zt.max(1) > z) & (zt.min(1) < z)]:
        p = [a + (z - a[2]) / (b[2] - a[2]) * (b - a) for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))
             if (a[2] - z) * (b[2] - z) < 0]
        if len(p) == 2:
            m = (p[0][:2] + p[1][:2]) / 2
            k = int(math.degrees(math.atan2(m[1], m[0])) % 360)
            if r_wall[k] + 3 < math.hypot(*m) < r_out[k] + 8:
                pts.append(m)
    pts = np.array(pts)
    cells = defaultdict(list)
    for i, p in enumerate(pts):
        cells[(int(p[0] // 1.5), int(p[1] // 1.5))].append(i)
    lab, cur = -np.ones(len(pts), int), 0
    for i in range(len(pts)):
        if lab[i] >= 0:
            continue
        stack, lab[i] = [i], cur
        while stack:
            j = stack.pop()
            cx, cy = int(pts[j][0] // 1.5), int(pts[j][1] // 1.5)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for k in cells[(cx + dx, cy + dy)]:
                        if lab[k] < 0 and np.linalg.norm(pts[k] - pts[j]) < 1.2:
                            lab[k] = cur
                            stack.append(k)
        cur += 1
    columns = []
    for c in range(cur):
        q = pts[lab == c]
        if len(q) < 6:
            continue
        ctr = q.mean(0)
        rad = np.linalg.norm(q - ctr, axis=1)
        if rad.max() < 1.6 and rad.std() < 0.25 * rad.mean() + 0.05:
            columns.append([round(float(ctr[0]), 3), round(float(ctr[1]), 3), round(float(rad.mean()), 3)])
    columns.sort(key=lambda c: math.atan2(c[1], c[0]) % (2 * math.pi))
    return {"z": Z6, "ceiling_z": 44.27, "wall_top_z": Z300, "wall_face_r": [round(float(v), 3) for v in face],
            "outer_r": [round(float(v), 2) for v in r_out], "columns": columns}


def decks(space, z0, cover_below):
    fl, cl, hd = scan(space, z0)
    ok = fl & cl
    out = {}
    for i in range(360):
        rr = []
        for a, b in runs(ok[i]):
            h = hd[i, a:b + 1]
            covered = bool(np.isfinite(h).mean() > 0.5 and np.nanmedian(h[np.isfinite(h)]) < cover_below)
            rr.append([float(R[a]), float(R[b]), covered,
                       round(float(np.median(h[np.isfinite(h)])), 2) if np.isfinite(h).any() else None])
        if rr:
            out[str(i)] = rr
    return out


def main():
    T, _names = branding.venue_triangles()
    print(f"venue: {len(T):,} triangles")
    space = branding.Space(T)
    data = {"frame": "venue metres, field centre origin, theta degrees from +X; run = [r0, r1, covered, headroom]",
            "level6": level6(space, T),
            "level300": {"z": Z300, "runs": decks(space, Z300, 9.0)},
            "level400": {"z": Z400, "runs": decks(space, Z400, 9.0)}}
    json.dump(data, open(OUT, "w"), separators=(",", ":"))
    print(f"level 6: {len(data['level6']['columns'])} columns; 300 decks on {len(data['level300']['runs'])} degrees; "
          f"400 concourse on {len(data['level400']['runs'])} degrees -> {OUT}")


if __name__ == "__main__":
    main()
