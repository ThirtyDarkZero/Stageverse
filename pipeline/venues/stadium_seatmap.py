"""Every seat in Stadium_Main as data: position, facing, tier, section and whether it is sold for an end-stage show.

The purchased model's seats are one merged 4.6M-triangle mesh. Each seat is two pieces (a shell of 20 vertices and a
pedestal of 12), so connected pieces give one record per seat. Facing comes from the shell -> pedestal offset.

- Tiers by height (matches the venue's levels): 100 lower bowl, 200, 200 club/suite front, 300, 400, 500 upper.
- Sections: seats joined to their neighbours in the row and the rows around them; aisles and vomitories split them.
  Numbered per tier from the stage end, going round the bowl the way the venue's chart counts (approximate: the
  model's aisles are not exactly the real venue's).
- Sold for an end stage ("from the back of the centre beam forward"): view 0 clear, 1 side/limited (sold as
  side-stage), 2 killed (behind the stage line: tarped, never sold).

Output: unreal/SourceArt/Venues/Stadium_Main/seats.json in the Arena_Main seats.json format
([x_cm, y_cm, z_cm, yaw_deg, row, view] in Unreal space: cm, Y flipped) plus a capacity summary.

    VIRTUAL_ENV=/path/bpyenv uv pip install bpy==5.0.1 scipy
    bpyenv/bin/python -I pipeline/venues/stadium_seatmap.py [--fbx ...] [--stage-x -63 --stage-upstage-x -72]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
VENUE = REPO / "unreal/SourceArt/Venues/Stadium_Main"
# tier: (z_lo, z_hi, number base, name)
TIERS = [(0, 12, 100, "lower"), (12, 24, 200, "200 level"), (24, 32, 200, "200 club front"),
         (32, 43, 300, "300 level"), (43, 54, 400, "400 level"), (54, 99, 500, "upper")]


def load_mesh(fbx: Path):
    import bpy  # type: ignore
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(fbx))
    ob = next(o for o in bpy.data.objects if o.type == "MESH")
    me = ob.data
    n = len(me.vertices)
    v = np.empty(n * 3, np.float64)
    me.vertices.foreach_get("co", v)
    v = v.reshape(-1, 3)
    mw = np.array(ob.matrix_world)
    v = (np.c_[v, np.ones(n)] @ mw.T)[:, :3]
    li = np.empty(len(me.loops), np.int64)
    me.loops.foreach_get("vertex_index", li)
    ls = np.empty(len(me.polygons), np.int64)
    lt = np.empty(len(me.polygons), np.int64)
    me.polygons.foreach_get("loop_start", ls)
    me.polygons.foreach_get("loop_total", lt)
    return v, li, ls, lt


def pieces(v, li, ls, lt):
    """Connected pieces of the merged mesh: centroid and vertex count of each."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, inv = np.unique(np.round(v * 1000).astype(np.int64), axis=0, return_inverse=True)
    inv = inv.ravel()
    nxt = np.arange(len(li)) + 1
    nxt[ls + lt - 1] = ls
    a, b = inv[li], inv[li[nxt]]
    N = inv.max() + 1
    nc, lab = connected_components(coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(N, N)), directed=False)
    vl = lab[inv]
    cnt = np.bincount(vl, minlength=nc)
    cen = np.stack([np.bincount(vl, weights=v[:, i], minlength=nc) / np.maximum(cnt, 1) for i in range(3)], 1)
    return cen, cnt


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fbx", type=Path, default=VENUE / "SM_Stadium_Main_Seats.fbx")
    ap.add_argument("--out", type=Path, default=VENUE / "seats.json")
    ap.add_argument("--stage-x", type=float, default=-63.0, help="stage centre x (m); the end stage sits at -X")
    ap.add_argument("--upstage-x", type=float, default=-72.0, help="the back of the stage (centre beam line)")
    a = ap.parse_args()
    from scipy.spatial import cKDTree

    cen, cnt = pieces(*load_mesh(a.fbx))
    shells = cen[(cnt == 20) | (cnt == 40)]
    peds = cen[(cnt == 12) | (cnt == 24)]
    d, j = cKDTree(peds).query(shells)
    face = peds[j] - shells  # pedestal sits in front of the seat back
    yaw_m = np.degrees(np.arctan2(face[:, 1], face[:, 0]))  # model space (m, Y as in the model)
    print(f"seats {len(shells)}, pedestal match median {np.median(d):.3f} m")

    # sections: seats joined to their row and row-behind neighbours; aisles and vomitories (gaps > ~1 m) split them
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    pr = np.array(list(cKDTree(shells).query_pairs(0.95)))
    _, lab = connected_components(coo_matrix((np.ones(len(pr)), (pr[:, 0], pr[:, 1])), shape=(len(shells),) * 2), directed=False)
    size = np.bincount(lab)
    big = size[lab] >= 40
    _, nn = cKDTree(shells[big]).query(shells[~big])
    lab[~big] = lab[big][nn]  # strays and slivers join the nearest real section

    out_secs, summary = [], {}
    groups = {}
    for L in np.unique(lab):
        sm = np.where(lab == L)[0]
        zc = float(np.median(shells[sm, 2]))
        t = next(t for t in TIERS if t[0] <= zc < t[1])
        groups.setdefault(t, []).append(sm)
    for (z0, z1, base, tname) in TIERS:
        secs = groups.get((z0, z1, base, tname), [])
        allp = np.concatenate(secs) if secs else np.zeros(0, int)
        if not len(allp):
            continue
        ax_, by_ = np.abs(shells[allp, 0]).max(), np.abs(shells[allp, 1]).max()

        def theta(sm):  # angle round the bowl from the stage end (-X), down the near side first, like the chart
            c = shells[sm].mean(0)
            return (math.degrees(math.atan2(-c[1] / by_, -c[0] / ax_)) + 360.0) % 360.0
        for num, sm in enumerate(sorted(secs, key=theta), start=1):
            Q = shells[sm]
            zr = np.round((Q[:, 2] - Q[:, 2].min()) / 0.21).astype(int)  # rows: steps up the rake
            _, row = np.unique(zr, return_inverse=True)
            ang = np.degrees(np.arctan2(Q[:, 1], Q[:, 0] - a.stage_x))  # 0 = straight down the field from the stage
            off = np.abs(ang)
            view = np.where((Q[:, 0] < a.upstage_x) | (off > 110), 2, np.where(off > 70, 1, 0))
            sid = f"{base + num - (1 if base == 100 else 0)}" + ("C" if tname == "200 club front" else "")
            sold = int((view < 2).sum())
            out_secs.append({
                "id": sid, "tier": tname, "sold_end_stage": bool(sold),
                "centre_m": [round(float(Q[:, 0].mean()), 2), round(float(Q[:, 1].mean()), 2), round(float(Q[:, 2].mean()), 2)],
                "count": int(len(sm)), "sold": sold,
                "seats": [[round(float(p[0] * 100), 1), round(float(-p[1] * 100), 1), round(float(p[2] * 100), 1),
                           round(float(-yaw_m[i]), 1), int(r) + 1, int(vw)]
                          for i, p, r, vw in zip(sm, Q, row, view)],
            })
            t = summary.setdefault(tname, {"sections": 0, "seats": 0, "clear": 0, "side": 0, "killed": 0})
            t["sections"] += 1
            t["seats"] += int(len(sm))
            t["clear"] += int((view == 0).sum())
            t["side"] += int((view == 1).sum())
            t["killed"] += int((view == 2).sum())
    tot = {k: sum(t[k] for t in summary.values()) for k in ("seats", "clear", "side", "killed")}
    doc = {
        "venue": "Stadium_Main",
        "format": "Each seat is [x_cm, y_cm, z_cm, yaw_deg, row, view] in Unreal space (cm, Y flipped from the model). "
                  "z is the seat centre; yaw faces the way the seat faces. view for the end stage at -X: 0 clear, "
                  "1 side/limited view (sold as side-stage), 2 killed (behind the stage line, tarped).",
        "endStage": {"stage_x_m": a.stage_x, "upstage_x_m": a.upstage_x},
        "sectionNumbers": "approximate: per tier, counted from the stage end like the venue chart",
        "summary": {"tiers": summary, "total": tot},
        "sections": out_secs,
    }
    a.out.write_text(json.dumps(doc, separators=(",", ":")))
    print(json.dumps(doc["summary"], indent=1))
    print(f"-> {a.out} ({a.out.stat().st_size / 1e6:.1f} MB), {len(out_secs)} sections")


if __name__ == "__main__":
    main()
