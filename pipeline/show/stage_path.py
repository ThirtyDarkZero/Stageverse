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
import re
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
    mp = a.map or plan_dir / "show_map.json"
    show_map = json.loads(mp.read_text())["songs"] if mp.is_file() and not a.no_map else None
    # where he ended the last song (setlist order): the next one starts there, no jump in the gap; the first starts
    # on the centre mark, where the walk-on from his dressing room lands
    carry = [marks["center"]["x"], marks["center"]["y"]] if "center" in marks else None
    gap = (art.get("set") or {}).get("gapMs", 3000)
    order = [Path(x["plan"]).stem for x in art["songs"]]
    def next_song_first(sg):
        """(area, start ms, end ms, note) of the next song's first section, in this song's ms after its end."""
        k = order.index(Path(sg["plan"]).stem) + 1
        if k >= len(order) or not show_map or order[k] not in show_map:
            return None, None, None, ""
        np_ = json.loads((plan_dir / art["songs"][k]["plan"]).read_text())["sections"][0]
        m0 = show_map[order[k]]["sections"][0]
        return m0["area"], gap + np_["startMs"], gap + np_["endMs"], (m0.get("note") or "").lower()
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
        # the room -> the stage: he works one area per section and his moves in the room play out round that spot
        # at about four times their size. The area comes from the song's show map (show_map.json, Rob 2026-12-09:
        # "plan my moves exactly how arizonas was planned out"); without one, centre / stage left / centre / stage
        # right in turn, and the B stage between the first and last chorus on songs without dancers.
        cx = np.median(xz[:, 0])
        cz = np.median(xz[:, 1])
        sy, sx = a.scale, a.scale * 0.6
        home_x = front - 3.5
        down_x = home_x + 2.0
        anchors = {"C": (home_x, 0.0), "D": (down_x, 0.0), "L": (home_x, 0.55 * half), "R": (home_x, -0.55 * half),
                   "DL": (down_x, 0.45 * half), "DR": (down_x, -0.45 * half),
                   "WL": (home_x, 0.78 * half), "WR": (home_x, -0.78 * half)}
        smap = (show_map or {}).get(stem)
        if smap and len(smap["sections"]) != len(secs):
            print(f"{stem}: show map has {len(smap['sections'])} sections, the plan {len(secs)}: map not used")
            smap = None
        if smap:
            area_code = {i: m["area"] for i, m in enumerate(smap["sections"])}
        else:
            cyc = ["C", "L", "C", "R"]
            area_code, k = {}, 0
            for i, s in enumerate(secs):
                area_code[i] = cyc[k % len(cyc)] if s.get("label") not in ("intro",) else "C"
                k += s.get("label") != "intro"
        def main_pt(p, i):
            ax, ay = anchors.get(area_code[i], anchors["C"])
            y = ay - (p[0] - cx) * sy  # camera left = his right = stage right = -y
            x = ax - (p[1] - cz) * sx  # toward the camera = downstage
            return [round(min(front, max(back, x)), 2), round(max(-half, min(half, y)), 2)]
        rw = decks.get("runway")
        rw_x0 = (rw["x"] - rw["w"] / 2) if rw else main["x"] + main["w"] / 2
        rw_x1 = (rw["x"] + rw["w"] / 2) if rw else (bst["x"] - (bst.get("r") or 6.0) if bst else rw_x0)
        rw_mid = (rw_x0 + rw_x1) / 2
        rw_half = (rw["d"] / 2 - 0.8) if rw else 1.2
        def rw_pt(p, i=None):  # mid-runway: up and down a short stretch of it, never near its edges
            x = rw_mid - (p[1] - cz) * sx * 1.5
            y = -(p[0] - cx) * sy * 0.3
            return [round(min(rw_mid + 8, max(rw_mid - 8, x)), 2), round(max(-rw_half, min(rw_half, y)), 2)]
        # B stage stretch (no map): songs without dancers, from the section after the first chorus to the last one
        b_from = b_to = None
        if not smap and bst and stem not in dancer_songs and a.bstage:
            ch = [i for i, s in enumerate(secs) if s.get("label") == "chorus"]
            if len(ch) >= 2 and ch[-1] - ch[0] >= 3:
                b_from, b_to = ch[0] + 1, ch[-1]
                for i in range(b_from, b_to):
                    area_code[i] = "B"
        br = (bst.get("r") or 6.0) - 1.5 if bst else 0.0
        lift = next((e for e in kit["elements"] if e["kind"] == "lift"), None)
        def b_pt(p, i=None):  # round the B stage, a little smaller than on the main deck
            y = -(p[0] - cx) * sy * 0.8
            x = bst["x"] - (p[1] - cz) * sx * 0.8
            d = math.hypot(x - bst["x"], y)
            if d > br:
                x, y = bst["x"] + (x - bst["x"]) * br / d, y * br / d
            return [round(x, 2), round(y, 2)]
        def bl_pt(p, i=None):  # on the lift: he stays well inside its disc (it rises with him on it)
            r = (lift["r"] if lift else 2.0) * 0.5
            y = -(p[0] - cx) * sy * 0.3
            x = (lift or bst)["x"] - (p[1] - cz) * sx * 0.3
            d = math.hypot(x - (lift or bst)["x"], y)
            if d > r:
                x, y = (lift or bst)["x"] + (x - (lift or bst)["x"]) * r / d, y * r / d
            return [round(x, 2), round(y, 2)]
        region = lambda c: {"RW": "rw", "B": "b", "BL": "b"}.get(c, "main")
        def to_pt_for(i):
            c = area_code[i]
            if c == "BL":
                return lambda q: bl_pt(q)
            if c == "RW":
                return lambda q: rw_pt(q)
            if c == "B":
                return lambda q: b_pt(q)
            return lambda q, i=i: main_pt(q, i)
        runway_top = [round(main["x"] + main["w"] / 2 - 0.5, 2), 0.0]
        b_edge = [round(bst["x"] - br, 2), 0.0] if bst else runway_top
        legs_of = {("main", "rw"): [runway_top], ("main", "b"): [runway_top, b_edge],
                   ("rw", "main"): [runway_top], ("rw", "b"): [b_edge], ("b", "rw"): [b_edge],
                   ("b", "main"): [b_edge, runway_top]}
        def anchor_of(c):
            if c in ("B", "BL"):
                return [bst["x"], 0.0]
            if c == "RW":
                return [rw_mid, 0.0]
            return list(anchors.get(c, anchors["C"]))
        def trip_len(p0, r0, r1, target):
            pts = [p0] + ([[p0[0], 0.0]] if r0 == "rw" else []) + legs_of[(r0, r1)] + [target]
            return sum(math.dist(pts[k], pts[k + 1]) for k in range(len(pts) - 1))
        def deck_change(path, pos, cur, r0, r1, target_at, spd, latest=None):
            if r0 == "rw":  # step onto the centre line first
                pos, cur = go(path, pos, [pos[0], 0.0], cur)
            for q in legs_of[(r0, r1)] + ([target_at(cur)] if latest is None else []):
                pos, cur = go(path, pos, q, cur, room_speed=spd if math.dist(pos, q) > 8 else None,
                              latest=None if latest is None else latest)
            return pos, cur
        early = {}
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
            to_pt = to_pt_for(i)
            code = area_code[i]
            reg = region(code)
            prev_reg = region(area_code[i - 1]) if i else ("main" if pos is None or pos[0] < rw_x0 else
                                                           "b" if bst and pos[0] > rw_x1 else "rw")
            note = (smap["sections"][i].get("note") or "").lower() if smap else ""
            runs = bool(re.search(r"\bruns?\b", note))
            path = []
            ms0, ms1 = s["startMs"], s["endMs"]
            room = lambda ms: xz[min(max(int((ms / 1000 - t0) * HZ), 0), len(xz) - 1)]
            if pos is None:
                pos = to_pt(xz[0])
            cur = max(ms0, busy)
            start_pos = pos
            spd = 9.0 if runs else None
            if reg != prev_reg and not early.get(i):  # change of deck: always along the runway centre line
                pos, cur = deck_change(path, pos, cur, prev_reg, reg, lambda t: to_pt(room(t)), spd)
            elif cur < ms1 - 2 * beat and (reg == "main" or (i and code != area_code[i - 1])):
                pos, cur = go(path, pos, to_pt(room(cur)), cur, min_ms=4 * beat)  # a new area of the same deck
            # the next section is on another deck: if the trip would not be over before that section ends, he sets
            # off in this one (tour rule: move the start, not the speed)
            if i + 1 < len(secs):
                n_code, n0, n1 = area_code[i + 1], secs[i + 1]["startMs"], secs[i + 1]["endMs"]
                n_note = (smap["sections"][i + 1].get("note") or "").lower() if smap else ""
            else:
                n_code, n0, n1, n_note = next_song_first(sg)
                n0, n1 = (ms1 + n0, ms1 + n1) if n_code else (None, None)
            n_reg = region(n_code) if n_code else reg
            dep = None
            if n_reg != reg:
                n_runs = bool(re.search(r"\bruns?\b", n_note))
                n_pt = (to_pt_for(i + 1) if i + 1 < len(secs) else (lambda q: [anchor_of(n_code)[0], 0.0]))
                dist = trip_len(pos, reg, n_reg, n_pt(room(min(n0, ms1))))
                dur = dist / ((RUN_PACE if n_runs else WALK_PACE) * 0.92) * 1000
                dep = n1 - beat - dur
                floor_ = ms0 + (4500 if code == "BL" else 2 * beat)  # off the lift only once it is down
                if dep < ms1 - beat:
                    dep = max(dep, floor_, cur)
                else:
                    dep = None
            # his own crossings in the room during this section, at his pace (until he sets off)
            stop = dep if dep is not None else ms1
            for k, (c0, c1) in enumerate(cross):
                a_ms = (t0 + c0 / HZ) * 1000
                if a_ms < cur or a_ms >= min(ms1, stop) - beat:
                    continue
                d_room = np.linalg.norm(xz[c1] - xz[c0])
                v_room = d_room / max((c1 - c0) / HZ, 0.1)
                nxt = next(((t0 + q0 / HZ) * 1000 for q0, _ in cross[k + 1:] if (t0 + q0 / HZ) * 1000 > a_ms), ms1)
                pos, cur = go(path, pos, to_pt(xz[c1]), a_ms, latest=min(nxt, ms1 + 4 * beat, stop), room_speed=v_room)
            if dep is not None and i + 1 < len(secs):
                pos, cur = deck_change(path, pos, max(cur, dep), reg, n_reg, lambda t: to_pt_for(i + 1)(room(t)),
                                       9.0 if n_runs else None)
                early[i + 1] = True
            elif dep is not None:  # the next song starts on another deck: get as far as the next song's deck
                pos, cur = deck_change(path, pos, max(cur, dep), reg, n_reg, lambda t: n_pt(None), None,
                                       latest=ms1)
            if area_code.get(i + 1) == "BL" and code != "BL" and lift:  # on the lift before it moves
                tgt = [lift["x"], 0.0]
                dur = math.dist(pos, tgt) / WALK_PACE * 1000
                t_go = max(cur, ms1 - dur - beat)
                if math.dist(pos, tgt) >= 0.3:
                    path.append({"from": pos, "to": tgt, "startMs": round(t_go), "endMs": round(t_go + dur),
                                 "style": "walk", "own": True})
                    pos, cur = tgt, t_go + dur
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
                             "areas": [area_code[i] for i in range(len(secs))], "showMap": bool(smap),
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
    ap.add_argument("--map", type=Path, help="plans: the set's show map (default content/choreo/<slug>/show_map.json)")
    ap.add_argument("--no-map", action="store_true", help="plans: ignore the show map (old area cycle)")
    ap.add_argument("--scale", type=float, default=4.0, help="stage metres per room metre across (default 4)")
    a = ap.parse_args()
    (extract if a.step == "extract" else plans)(a)


if __name__ == "__main__":
    main()
