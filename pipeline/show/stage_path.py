"""Map how an artist really moves in their own performance videos onto the stage: walks and runs where they walked
and ran, scaled from the room they filmed in up to the main deck, plus a trip down the runway to the B stage.

Rob filmed every song in his garage, one fixed camera. GEM-X (pipeline/mocap) gives his hips' path in that room. This
script turns it into each section's "path" in the choreo plans (build_show.py keys the performer along it and plays
his own walk or run cycle while he travels, his captured performance while he stands):

    python pipeline/show/stage_path.py extract --artist content/artists/rob_hayes/artist.json --work <dir of take npz>
        -> content/artists/<slug>/travel/<song>.json (his room path, 10 per second, song time)
    python pipeline/show/stage_path.py plans --artist content/artists/rob_hayes/artist.json
        -> "path" and "at" on every section's performer in content/choreo/<slug>/*.json

Mapping (kit metres, audience at +x; the camera is the audience):
  - across the room (camera left/right) -> across the main deck (y), scaled so his widest moves in the song reach
    about 3 m from the deck's ends; toward/away from the camera -> downstage/upstage on the deck.
  - he stands still on the stage while he only shuffles in the room (no sliding feet); each real crossing in the room
    (he keeps moving one way for most of a second or more) becomes a crossing on the stage in the same song time, as
    a walk, or a run when the stage speed needs it.
  - songs without dancers: after the first chorus he goes down the runway to the B stage and plays there (his
    room moves mapped round the B stage), back on the main deck for the last chorus.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
HZ = 10.0
WALK_MAX, RUN_MAX = 1.9, 4.0  # stage m/s: above WALK_MAX a crossing is a run; never faster than RUN_MAX
WALK_PACE, RUN_PACE = 1.2, 2.6  # his stage pace walking (a mic-in-hand strut) and running, m/s
RUN_ROOM = 1.0  # room m/s above which he was running in the video
MIN_STAGE_M = 1.5  # crossings shorter than this on the stage are left out (he plays where he stands)


def smooth(a: np.ndarray, n: int) -> np.ndarray:
    k = np.ones(n) / n
    pad = np.pad(a, ((n // 2, n - 1 - n // 2), (0, 0)), mode="edge")
    return np.stack([np.convolve(pad[:, i], k, "valid") for i in range(a.shape[1])], 1)


def extract(a):
    art = json.loads(a.artist.read_text())
    takes = json.loads((a.artist.parent / "takes.json").read_text())["takes"]
    out_dir = a.artist.parent / "travel"
    out_dir.mkdir(exist_ok=True)
    for song in dict.fromkeys(t["song"] for t in takes):
        st = [t for t in takes if t["song"] == song]
        if not all((a.work / f"{t['name']}.npz").exists() for t in st):
            print(f"{song}: not every take is captured yet")
            continue
        pts, last = [], None
        for t in st:
            d = np.load(a.work / f"{t['name']}.npz")
            h = d["world"][:, 1, :3, 3][:, [0, 2]].astype(float)  # hips: x = camera left/right, z = depth
            fps = float(d["fps"])
            if last is not None:
                h += last - h[0]  # each capture starts its own frame: chain on from where he was
            n = int(t["durS"] * HZ)
            idx = np.clip(np.round(np.arange(n) / HZ * fps).astype(int), 0, len(h) - 1)
            pts.append(h[idx])
            last = h[-1]
        xz = np.concatenate(pts)
        (out_dir / f"{song}.json").write_text(json.dumps({"song": song, "hz": HZ, "startS": st[0]["startS"],
                                                          "xz": np.round(xz, 3).tolist()}) + "\n")
        print(f"{song}: {len(xz) / HZ:.0f} s, room {np.ptp(xz, 0).round(2)} m")


def crossings(xz: np.ndarray):
    """(i0, i1) sample spans where he keeps moving one way in the room."""
    s = smooth(xz, 5)
    v = np.r_[np.linalg.norm(np.diff(s, axis=0), axis=1) * HZ, 0.0]
    moving = v > 0.35
    out, i = [], 0
    while i < len(v):
        if not moving[i]:
            i += 1
            continue
        j = i
        while j < len(v) and moving[j]:
            j += 1
        if j - i >= 0.8 * HZ:
            out.append((i, min(j, len(xz) - 1)))
        i = j
    return out


def plans(a):
    art = json.loads(a.artist.read_text())
    kit = json.loads((REPO / art.get("stageKit", "content/stages/stadium/stadium_horizon.json")).read_text()) \
        if (REPO / str(art.get("stageKit", ""))).is_file() else \
        json.loads((REPO / "content/stages/stadium/stadium_horizon.json").read_text())
    decks = {e["id"]: e for e in kit["elements"] if e["kind"] == "deck"}
    main, bst = decks["deck_main"], decks.get("bstage")
    marks = {m["id"]: m for m in kit["marks"]}
    front = main["x"] + main["w"] / 2 - 1.2  # downstage limit
    back = main["x"] - main["w"] / 2 + 4.0  # keep clear of the LED wall and the band risers
    half = main["d"] / 2 - 3.0
    plan_dir = REPO / "content/choreo" / art["slug"]
    dancer_songs = {Path(s["plan"]).stem for s in art["songs"] if s.get("dancers")}
    # where he ended the last song (setlist order): the next one starts there, no jump in the gap; the first starts
    # on the centre mark, where the walk-on from his dressing room lands
    carry = [marks["center"]["x"], marks["center"]["y"]] if "center" in marks else None
    for sg in art["songs"]:
        stem = Path(sg["plan"]).stem
        tp = a.artist.parent / "travel" / f"{stem}.json"
        if not tp.exists():
            print(f"{stem}: no travel yet")
            continue
        tv = json.loads(tp.read_text())
        xz = np.array(tv["xz"])
        # each capture chunk starts its own frame and they are chained end to start, so the path drifts over a
        # song: keep his moves (anything quicker than ~20 s) and take out the slow drift
        xz = xz - smooth(xz, int(20 * HZ)) + np.median(xz, 0)
        t0 = tv["startS"]
        pp = plan_dir / sg["plan"]
        plan = json.loads(pp.read_text())
        secs = plan["sections"]
        # the room -> the main deck: he works one area of the deck per section (centre, then stage left, centre,
        # stage right, ...), and his moves in the room play out round that spot at about four times their size
        cx = np.median(xz[:, 0])
        cz = np.median(xz[:, 1])
        sy, sx = a.scale, a.scale * 0.6
        areas = [0.0, -0.55 * half, 0.0, 0.55 * half]
        home_x = front - 3.5
        area_of = {}
        k = 0
        for i, s in enumerate(secs):
            area_of[i] = areas[k % len(areas)] if s.get("label") not in ("intro",) else 0.0
            k += s.get("label") != "intro"
        def main_pt(p, i):
            y = area_of[i] - (p[0] - cx) * sy  # camera left = his right = stage right = -y
            x = home_x - (p[1] - cz) * sx  # toward the camera = downstage
            return [round(min(front, max(back, x)), 2), round(max(-half, min(half, y)), 2)]
        # B stage stretch for songs without dancers: from the section after the first chorus to the last chorus
        b_from = b_to = None
        if bst and stem not in dancer_songs and a.bstage:
            ch = [i for i, s in enumerate(secs) if s.get("label") == "chorus"]
            if len(ch) >= 2 and ch[-1] - ch[0] >= 3:
                b_from, b_to = ch[0] + 1, ch[-1]
        br = (bst.get("r") or 6.0) - 1.5
        def b_pt(p, i=None):  # round the B stage, a little smaller than on the main deck
            y = -(p[0] - cx) * sy * 0.8
            x = bst["x"] - (p[1] - cz) * sx * 0.8
            d = math.hypot(x - bst["x"], y)
            if d > br:
                x, y = bst["x"] + (x - bst["x"]) * br / d, y * br / d
            return [round(x, 2), round(y, 2)]
        runway_top = [round(main["x"] + main["w"] / 2 - 0.5, 2), 0.0]
        cross = crossings(xz)
        pos = carry
        n_walk = n_run = 0
        busy = 0.0  # song ms until which he is still on his way somewhere (a long walk runs into the next section)
        beat = 60000.0 / plan["bpm"]

        def go(path, p0, p1, t, min_ms=0.0, latest=None, room_speed=None):
            """One crossing from p0 to p1 starting at t: at his own pace (or a run where he ran), never faster than
            a human can. Returns the arrival ms."""
            nonlocal n_walk, n_run
            dist = math.dist(p0, p1)
            run = room_speed is not None and room_speed > RUN_ROOM
            pace = RUN_PACE if run else WALK_PACE
            dur = max(min_ms, dist / pace * 1000)
            if latest is not None and t + dur > latest:  # no time to get all the way: stop short
                dur = max(latest - t, 0.0)
                k = min(1.0, (dur / 1000 * pace * (1.4 if not run else 1.0)) / max(dist, 1e-6))
                p1 = [round(p0[0] + (p1[0] - p0[0]) * k, 2), round(p0[1] + (p1[1] - p0[1]) * k, 2)]
                dist = math.dist(p0, p1)
            if dist < MIN_STAGE_M or dur < 400:
                return p0, t
            style = "run" if dist / (dur / 1000) > WALK_MAX else "walk"
            n_run += style == "run"
            n_walk += style == "walk"
            path.append({"from": p0, "to": p1, "startMs": round(t), "endMs": round(t + dur), "style": style, "own": True})
            return p1, t + dur

        for i, s in enumerate(secs):
            perf = s["performer"]
            perf.pop("travel", None)
            perf.pop("path", None)
            on_b = b_from is not None and b_from <= i < b_to
            to_pt = (lambda q: b_pt(q)) if on_b else (lambda q, i=i: main_pt(q, i))
            path = []
            ms0, ms1 = s["startMs"], s["endMs"]
            room = lambda ms: xz[min(max(int((ms / 1000 - t0) * HZ), 0), len(xz) - 1)]
            if pos is None:
                pos = to_pt(xz[0])
            cur = max(ms0, busy)
            start_pos = pos
            if b_from is not None and i == b_from:  # down the runway to the B stage
                pos, cur = go(path, pos, runway_top, cur)
                pos, cur = go(path, pos, b_pt(room(cur)), cur, room_speed=9.0)  # the run down the runway
            elif b_from is not None and i == b_to:  # back up the runway for the last chorus
                pos, cur = go(path, pos, [bst["x"] - br, 0.0], cur)
                pos, cur = go(path, pos, runway_top, cur, room_speed=9.0)  # and back up it
            elif not on_b and cur < ms1 - 2 * beat:  # a new area of the deck: walk over as the section opens
                pos, cur = go(path, pos, to_pt(room(cur)), cur, min_ms=4 * beat)
            # his own crossings in the room during this section, at his pace
            for k, (c0, c1) in enumerate(cross):
                a_ms = (t0 + c0 / HZ) * 1000
                if a_ms < cur or a_ms >= ms1 - beat:
                    continue
                d_room = np.linalg.norm(xz[c1] - xz[c0])
                v_room = d_room / max((c1 - c0) / HZ, 0.1)
                nxt = next(((t0 + q0 / HZ) * 1000 for q0, _ in cross[k + 1:] if (t0 + q0 / HZ) * 1000 > a_ms), ms1)
                pos, cur = go(path, pos, to_pt(xz[c1]), a_ms, latest=min(nxt, ms1 + 4 * beat), room_speed=v_room)
            busy = cur
            perf["at"] = start_pos
            if path:
                perf["path"] = path
        carry = pos
        clips = plan.setdefault("clips", {})
        prefix = f"A_{art['id']}_"
        for style, mv in (("walk", a.walk), ("run", a.run)):
            if mv:
                clips[style] = prefix + mv
        plan["stagePath"] = {"source": f"{art['name']}'s own performance video (room path, GEM-X)",
                             "scaleAcross": sy, "bStage": [b_from, b_to] if b_from is not None else None}
        pp.write_text(json.dumps(plan, indent=2) + "\n")
        print(f"{stem}: x{sy:.1f} across, {n_walk} walks, {n_run} runs"
              + (f", B stage sections {b_from}-{b_to - 1}" if b_from is not None else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["extract", "plans"])
    ap.add_argument("--artist", required=True, type=Path)
    ap.add_argument("--work", type=Path, help="extract: folder with each take's GEM-X npz (<take name>.npz)")
    ap.add_argument("--walk", help="plans: the artist's own walk cycle move (e.g. RobWalk)")
    ap.add_argument("--run", help="plans: the artist's own run cycle move (e.g. RobRun)")
    ap.add_argument("--no-bstage", dest="bstage", action="store_false")
    ap.add_argument("--scale", type=float, default=4.0, help="stage metres per room metre across (default 4)")
    a = ap.parse_args()
    (extract if a.step == "extract" else plans)(a)


if __name__ == "__main__":
    main()
