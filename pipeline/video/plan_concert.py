"""Plan the broadcast cut of a whole concert (the YouTube special): every act, every DJ changeover, one camera cut.

    python pipeline/video/plan_concert.py [--concert content/show/obsidian_live.setlist.json]
                                          [--out content/video/obsidian_live.cut.json] [--seed 8]

Reads the concert set list (the same one unreal/Scripts/build_concert.py builds), each song's plan and beats, the
stage kit and the backstage walk, and works out where each artist is through the night (walk-on, her marks and
walks, walk-off) on the same clock build_show.py keys her on. Writes the cut (every shot with its time window, rig,
camera keys and lens) and a shot list (.md). unreal/Scripts/build_video.py --cut <it> plays the concert sequence
(/Game/Shows/Concerts/LS_<Name>) under these cameras and render_video.sh renders it.

Coverage, held to a real concert special (scorsese-shot-language, live version):
  - open on the stadium: a drone from high over the crowd, then the DJ, cut on the bar;
  - the walk-on is a gimbal oner: following the artist out of the dressing room, through the tunnel and up the
    ramp, then leading her onto the deck as the DJ's last bar lands; the walk-off is a long-lens follow;
  - each song opens wide (FOH long lens or crane) and lands on her; verses hold four bars (long-lens close-up from
    FOH, pit handheld, steadicam arcs, the stage-left/right deck cameras, a dolly along the runway when she walks it);
    choruses cut every two bars with a crash zoom on the first downbeat and a crowd reverse over her shoulder;
    breakdowns go to the god's-eye overhead and a slow push-in; outros pull back wide; the B stage gets drone orbits
    and in-the-round arcs;
  - between songs: the crowd, then a wide; changeovers cover the DJ (his hands, his face, the crowd from his riser).
Frames: kit metres (+x toward the audience, centre mark (-60, 0)). Targets name the artist: {"actor": <act>, "dz": m}
(build_video resolves her from the cut's "actors" keys) or "dj".
"""
from __future__ import annotations

import argparse
import bisect
import json
import math
import re
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KEY_MS = 250
HOLD_MS, SETTLE_MS, EASE_MS, WALK_MPS = 2500, 1500, 600, 1.25  # build_show.py walk-on constants
HEAD = {"ArizonaRae": 1.55, "RobHayes": 1.6}
FILM_H, FILM_DIAG = 20.25, math.hypot(36.0, 20.25)  # build_video.py's filmback: the fields of view here are diagonal
FOH_NEAR_X = -20.0  # kit x past which the subject is too near the FOH riser for its long lenses (runway end, B stage)


def v_add(*vs):
    return [sum(c) for c in zip(*vs)]


def v_mul(v, k):
    return [c * k for c in v]


def v_lerp(a, b, w):
    return [x + (y - x) * w for x, y in zip(a, b)]


def ease(w):
    w = max(0.0, min(1.0, w))
    return w * w * (3 - 2 * w)


class Track:
    """(ms, [x, y, z]) kit keys -> position at any ms (linear, held at the ends)."""

    def __init__(self):
        self.k = []

    def add(self, ms, p):
        if self.k and ms <= self.k[-1][0]:
            ms = self.k[-1][0] + 1
        self.k.append((ms, list(p)))

    def at(self, ms):
        ts = [k[0] for k in self.k]
        i = bisect.bisect_right(ts, ms)
        if i == 0:
            return list(self.k[0][1])
        if i >= len(self.k):
            return list(self.k[-1][1])
        (t0, p0), (t1, p1) = self.k[i - 1], self.k[i]
        return v_lerp(p0, p1, (ms - t0) / max(t1 - t0, 1))


def path_len(pts):
    return sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))


def walk_keys(tr, pts, t0, speed=WALK_MPS):
    """Linear walk along pts from t0 (the ease is a fraction of a second: fine for aiming cameras)."""
    tr.add(t0, pts[0])
    t, acc = t0 + EASE_MS / 2, 0.0
    for p, q in zip(pts, pts[1:]):
        acc = math.dist(p, q)
        t += acc / speed * 1000
        tr.add(t, q)
    return t0 + path_len(pts) / speed * 1000 + EASE_MS


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--concert", type=Path, default=REPO / "content/show/obsidian_live.setlist.json")
    ap.add_argument("--kit", type=Path, default=REPO / "content/stages/stadium/stadium_horizon.json")
    ap.add_argument("--circulation", type=Path, default=REPO / "content/venues/stadium_main/circulation.json")
    ap.add_argument("--dj", type=Path, default=REPO / "content/video/preshow_dj.json", help="where the DJ stands")
    ap.add_argument("--out", type=Path, default=REPO / "content/video/obsidian_live.cut.json")
    ap.add_argument("--seed", type=int, default=8)
    ap.add_argument("--fps", type=int, default=24, help="frame rate of the film (Rob 2026-12-08: 24)")
    ap.add_argument("--from-ms", type=float, default=0.0, help="only plan from here (a test render of a part)")
    ap.add_argument("--retakes", type=Path, help="shots that failed the checks (build_video's sightline check, "
                    "qc_frames.py): {\"<t0 ms>\": [rigs tried]}. Each is re-shot on another rig; every other shot stays")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    C = json.loads(a.concert.read_text())
    base = a.concert.parent
    kit = json.loads(a.kit.read_text())
    marks = {m["id"]: [m["x"], m["y"], m["z"]] for m in kit["marks"]}
    decks = [e for e in kit["elements"] if e["kind"] == "deck"]

    def deck_z(x, y):
        for e in decks:
            if e["shape"] == "disc" and math.hypot(x - e["x"], y - e["y"]) <= e["r"]:
                return e["z"]
        for e in decks:
            if e["shape"] == "rect" and abs(x - e["x"]) <= e["w"] / 2 and abs(y - e["y"]) <= e["d"] / 2:
                return e["z"]
        return 2.5

    def pt(m):
        if isinstance(m, (list, tuple)):
            return [m[0], m[1], deck_z(m[0], m[1])]
        return list(marks.get(m) or marks["center"])
    bs = json.loads(a.circulation.read_text())["backstage"]
    sm = bs.get("stage_mark") or {"id": "center", "at_m": bs["path_m"][-1]}
    mk = marks[sm["id"]]
    walk_on = [[x + mk[0] - sm["at_m"][0], y + mk[1] - sm["at_m"][1], z + mk[2] - sm["at_m"][2]] for x, y, z in bs["path_m"]]
    walk_ms = path_len(walk_on) / WALK_MPS * 1000 + EASE_MS
    DJ = json.loads(a.dj.read_text())
    djp = DJ["dj"]["at_kit"]
    hd = math.radians(DJ["dj"]["heading_deg"])
    dfwd = [math.cos(hd), math.sin(hd), 0.0]
    dright = [dfwd[1], -dfwd[0], 0.0]
    DJH = v_add(djp, [0, 0, 1.65])
    crowd = DJ.get("crowd_kit", [-25.0, 0.0, 1.0])

    # ---- the songs on build_show's clock ----
    gap = C.get("gapMs", 3000)
    songs, t = [], (HOLD_MS + walk_ms + SETTLE_MS if not C["songs"][0].get("changeover") else 0)
    for s in C["songs"]:
        plan = json.loads((base / s["plan"]).read_text())
        stem = Path(s["plan"]).stem.replace(".plan", "")
        slug = "rob_hayes" if s.get("act") == "RobHayes" or s.get("changeover") else "arizona_rae"
        bp = REPO / "content/analysis" / slug / f"{stem}.beats.json"
        beats = json.loads(bp.read_text()) if bp.exists() else {"downbeats": [], "bpm": plan["bpm"]}
        dur = plan["sections"][-1]["endMs"]
        songs.append({"title": plan["song"], "act": s.get("act"), "changeover": bool(s.get("changeover")),
                      "plan": plan, "audio": s["audio"], "planPath": str((base / s["plan"]).resolve().relative_to(REPO)),
                      "offsetMs": t, "durMs": dur, "bpm": plan["bpm"],
                      "downbeats": [t + d for d in beats.get("downbeats", [])]})
        t0_ = t
        t += dur + gap
        if s.get("changeover"):
            t = max(t, t0_ + HOLD_MS + walk_ms + SETTLE_MS)
    end_ms = t - gap + 8000  # the house lights come up

    # ---- where each artist is ----
    acts = {}
    windows = {}  # act -> (on, off)
    for act in [x for x in C["acts"]]:
        mine = [i for i, s in enumerate(songs) if s["act"] == act]
        if not mine:
            continue
        tr = Track()
        i0 = mine[0]
        if i0 > 0 and songs[i0 - 1]["changeover"]:
            co = songs[i0 - 1]
            ws = co["offsetMs"] + max(HOLD_MS, co["durMs"] - SETTLE_MS - walk_ms)
        elif i0 > 0:
            ws = max(0, songs[i0]["offsetMs"] - SETTLE_MS - walk_ms)
        else:
            ws = HOLD_MS
        tr.add(0, walk_on[0])
        tr.add(ws, walk_on[0])
        we = walk_keys(tr, walk_on, ws)
        walk_in = (ws, we)
        for i in mine:
            s = songs[i]
            off = s["offsetMs"]
            for sec in s["plan"]["sections"]:
                pf = sec["performer"]
                legs = pf.get("path") or ([pf["travel"]] if pf.get("travel") else [])
                if pf.get("at") is not None and not legs:
                    tr.add(off + sec["startMs"], pt(pf["at"]))
                for lg in legs:
                    tr.add(off + lg["startMs"], pt(lg["from"]))
                    tr.add(off + lg["endMs"], pt(lg["to"]))
        # the B-stage lift: he rides it while he stands on it (build_show.py keys him the same way), so the cameras
        # aim at him 4 m up, not at the deck under him
        lifts = {e["id"]: e for e in kit["elements"] if e["kind"] == "lift"}
        ev = []
        for i in mine:
            for sec in songs[i]["plan"]["sections"]:
                for c in sec.get("cues", []):
                    m_ = re.match(r"lift (\S+) (up|down)(?: ([\d.]+) ?m)?", c)
                    if m_ and m_.group(1) in lifts:
                        lf = lifts[m_.group(1)]
                        h = float(m_.group(3) or (lf.get("travel_m") or [0, 2])[-1])
                        ev.append((songs[i]["offsetMs"] + sec["startMs"], m_.group(1), h if m_.group(2) == "up" else 0.0))
        if ev:
            lk = {lid: [(0, 0.0)] for lid in lifts}
            for ms, lid, h in sorted(ev):
                lk[lid] += [(ms, lk[lid][-1][1]), (ms + 4000, h)]
            def lift_h(lid, ms):
                ks = lk[lid]
                for (t0_, h0), (t1_, h1) in zip(ks, ks[1:]):
                    if t0_ <= ms < t1_:
                        return h0 + (h1 - h0) * (ms - t0_) / max(t1_ - t0_, 1)
                return ks[-1][1]
            times = sorted({t_ for t_, _ in tr.k} | {t_ for ks in lk.values() for t_, _ in ks})
            base = Track()
            base.k = list(tr.k)
            tr = Track()
            for t_ in times:
                q = base.at(t_)
                for lid, lf in lifts.items():
                    if math.hypot(q[0] - lf["x"], q[1] - lf["y"]) <= lf["r"]:
                        q[2] += lift_h(lid, t_)
                tr.add(t_, q)
        last = songs[mine[-1]]
        walk_out = None
        if mine[-1] < len(songs) - 1:
            xs = last["offsetMs"] + last["durMs"] + SETTLE_MS
            here = tr.k[-1][1]
            back = ([here] if math.dist(here, walk_on[-1]) > 0.5 else []) + list(reversed(walk_on))
            walk_out = (xs, walk_keys(tr, back, xs))
        acts[act] = tr
        windows[act] = {"walkIn": walk_in, "walkOut": walk_out,
                        "on": walk_in[0], "off": walk_out[1] if walk_out else end_ms}

    def who_at(ms):
        for act, w in windows.items():
            if w["on"] <= ms <= w["off"]:
                return act
        return None

    # ---- shots ----
    shots = []
    who = {"kind": "dj", "act": None}  # what the rig being planned covers (so a failed shot can be re-shot)

    def jit(t_, amp, seed):
        return [amp * (math.sin(t_ * 0.0071 + s_) + 0.5 * math.sin(t_ * 0.0173 + 2 * s_)) for s_ in (seed, seed + 1.3, seed + 2.6)]

    def shot(t0, t1, rig, pos, tgt, fov, note, handheld=0.0, rot=None, focus=None):
        if t1 - t0 < 200:
            return
        keys, ms = [], t0
        seed = rnd.random() * 10
        while True:
            w = (ms - t0) / max(t1 - t0, 1)
            P = pos(w, ms)
            T = tgt(w, ms) if tgt else None
            if handheld:
                P = v_add(P, jit(ms, handheld, seed))
            k_ = {"ms": round(ms), "pos": [round(c, 3) for c in P], "fov": round(fov(w, ms), 2)}
            if rot:
                k_["rot"] = [round(c, 2) for c in rot(w, ms)]
            else:
                k_["tgt"] = [round(c, 3) for c in T] if isinstance(T, list) else T
            keys.append(k_)
            if ms >= t1:
                break
            ms = min(ms + KEY_MS, t1)
        shots.append({"t0": round(t0), "t1": round(t1), "rig": rig, "frame": "kit", "note": note, "keys": keys,
                      "focus": focus, "kind": who["kind"], "act": who["act"]})

    const = lambda v: (lambda w, ms: v)  # noqa: E731
    lin = lambda a_, b_, f=ease: (lambda w, ms: v_lerp(a_, b_, f(w)) if isinstance(a_, list) else a_ + (b_ - a_) * f(w))  # noqa: E731

    def P(act, ms, dz=None):  # her head, kit metres (smoothed over half a second so the operator glides)
        tr = acts[act]
        p = v_mul(v_add(tr.at(ms - 250), tr.at(ms), tr.at(ms + 250)), 1 / 3)
        return v_add(p, [0, 0, HEAD.get(act, 1.6) if dz is None else dz])

    def her(act, dz=None):
        return lambda w, ms: P(act, ms, dz)

    def tgt_actor(act, dz=None):
        return lambda w, ms: {"actor": act, "dz": HEAD.get(act, 1.6) if dz is None else dz}

    def on_b(act, ms):
        x, y, _ = acts[act].at(ms)
        return x > -1.0

    def on_runway(act, ms):
        x, y, _ = acts[act].at(ms)
        return -54.0 < x <= -1.0

    def crash_fov(t0, wide=63, tight=18):
        return lambda w, ms: wide + (tight - wide) * min(max(ms - t0, 0) / 350.0, 1.0)

    def frame_fov(act, pos, heights, crash_t0=None):
        """A lens that holds the picture's height on her (metres, from the first to the second over the shot) whatever
        the distance: a fixed long lens framed the main stage right and the B stage as a forehead."""
        def f(w, ms):
            d = math.dist(P(act, ms), pos)
            if crash_t0 is not None:
                k = min(max(ms - crash_t0, 0) / 350.0, 1.0)
            else:
                k = ease(w)
            h = heights[0] + (heights[1] - heights[0]) * k
            return min(84.0, 2 * math.degrees(math.atan(h / 2 / max(d, 0.5) * FILM_DIAG / FILM_H)))
        return f

    def performer_rig(name, act, t0, t1, opts=None):
        opts = opts or {}
        who.update(kind="perf" if act else "crowd", act=act)
        side = rnd.choice((-1, 1))
        crash = opts.get("crash")
        T = tgt_actor(act) if act else None
        p0 = P(act, t0) if act else None
        # the FOH riser stands in the floor crowd about 70 m from the main stage but only 5 m from the B stage: its long
        # lenses, set for the main stage, filled the frame with the top of Rob's head on the B-stage lift (Black Eden,
        # 2026-12-11 test frames). Near the riser the FOH rigs hand over to their deck equivalents.
        if name in ("foh_long", "foh_close") and act and P(act, t0)[0] > FOH_NEAR_X:
            name = "jib_sweep" if name == "foh_long" else "face_close"
        if name == "wing_low" and act and P(act, t0)[0] > -50:  # the wing camera is on the main deck: 60 m off at the B stage
            name = "pit_low"
        if name == "foh_long":  # long lens from the front-of-house riser
            pos = [crowd[0] + 38, 3.0 * side, 7.5]
            shot(t0, t1, name, const(pos), T,
                 frame_fov(act, pos, (4.0, 1.4), t0 if crash else None) if crash else frame_fov(act, pos, (2.2, 1.6)),
                 "Front of house, long lens: a waist-up on her compressed against the LED wall, a slow creep in",
                 focus=act)
        elif name == "foh_close":
            pos = [crowd[0] + 34, -2.0 * side, 7.0]
            shot(t0, t1, name, const(pos), T, frame_fov(act, pos, (0.75, 0.75)),
                 "Front of house, the longest lens: her face filling the frame, the stage light flaring off her", focus=act)
        elif name == "pit_low":
            def f(w, ms):
                q = P(act, ms)
                x = min(q[0] + 4.5, -50.5) if q[0] < -54 else q[0] + 0.5
                y = q[1] + (3.0 - 2.4 * ease(w)) * side if q[0] < -54 else q[1] + 3.2 * side
                return [x, y, 2.2]
            shot(t0, t1, name, f, T, crash_fov(t0, 63, 24) if crash else const(35),
                 "Pit, handheld at the barricade looking up at her, the front row's hands crossing the bottom of frame",
                 handheld=0.03, focus=act)
        elif name == "steadicam_arc":
            r = 3.6

            def f(w, ms):
                q = P(act, ms, 0)
                ang = math.radians(-50 * side + 100 * side * ease(w))
                return v_add(q, [r * math.cos(ang), r * math.sin(ang), 1.45])
            shot(t0, t1, name, f, T, const(40), "Steadicam on the deck, arcing round her at shoulder height, the LED wall "
                 "swinging behind her", focus=act)
        elif name == "jib_sweep":
            shot(t0, t1, name, lin(v_add(p0, [16, -10 * side, 8]), v_add(p0, [9, 5 * side, 5.5])), T, lin(40, 30),
                 "Crane sweeping in over the front rows toward her", focus=act)
        elif name == "wing_low":  # deck camera in the wings, low
            y = 24 * side if abs(p0[1]) < 20 else -p0[1] * 0.6

            def f(w, ms):
                q = P(act, ms, 0)
                return [max(min(q[0] + 1.5, -55.5), -70), y + (-1.5 * side) * w, 3.1]
            shot(t0, t1, name, f, T, const(29), "From the wing, low on the deck: her in profile against the crowd, "
                 "the band risers soft behind", focus=act)
        elif name == "crowd_reverse":  # over her shoulder to the crowd: the artist's perspective
            def f(w, ms):
                q = P(act, ms, 0)
                return v_add(q, [-2.6 + 0.6 * ease(w), 0.9 * side, 2.0])
            shot(t0, t1, name, f, lambda w, ms: v_add(crowd, [5, 6 * side * (1 - w), 2]), const(63),
                 "The artist's perspective: over her shoulder from upstage, a stadium of phones and hands in front of her",
                 focus=act)
        elif name == "drone_orbit":
            def f(w, ms):
                q = P(act, ms, 0)
                ang = math.radians(-60 * side + 70 * side * w)
                return v_add(q, [14 * math.cos(ang), 14 * math.sin(ang), 9])
            shot(t0, t1, name, f, T, const(55), "Drone orbiting her at 9 m, the crowd wheeling round under her",
                 focus=act)
        elif name == "drone_crowd":
            y = 32 * side
            shot(t0, t1, name, lin(v_add(crowd, [22, y, 30]), v_add(crowd, [2, y * 0.8, 25])),
                 const(v_add(crowd, [-12, 0, 0])), const(84), "Drone, high over the floor crowd, sliding toward the stage")
        elif name == "face_close":
            def f(w, ms):
                q = P(act, ms)
                return v_add(q, [2.4 - 0.4 * ease(w), 0.5 * side, 0.05])
            shot(t0, t1, name, f, T, lin(29, 24), "Close-up, a slow push on her face", focus=act)
        elif name == "overhead":
            y0 = rnd.uniform(0, 90)
            shot(t0, t1, name, lambda w, ms: v_add(P(act, ms, 0), [0, 0, 14]), None, const(63),
                 "God's-eye: straight down on her from 14 m, rotating slowly", rot=lambda w, ms: [-90, y0 + 25 * w], focus=act)
        elif name == "push_in":
            shot(t0, t1, name, lambda w, ms: v_add(P(act, ms), [9 - 5 * ease(w), 0, -0.4 + 0.3 * w]), T, const(40),
                 "Dolly push-in from the pit to a tight shot of her, steady and unhurried", focus=act)
        elif name == "runway_track":
            def f(w, ms):
                q = P(act, ms, 0)
                return [q[0] + 3.0, 3.6 * side, 2.0 + 1.5]
            shot(t0, t1, name, f, T, const(35), "Tracking alongside the runway at her pace, the crowd on both sides", focus=act)
        elif name == "drone_pullback":
            shot(t0, t1, name, lambda w, ms: v_lerp(v_add(P(act, ms, 0), [12, 0, 6]), v_add(crowd, [30, 0, 48]), ease(w)), T,
                 const(84), "Drone pulling back and up from her until the whole stadium is in frame")
        elif name == "wide_master":
            if act and P(act, t0)[0] > -50:  # out on the runway or the B stage: the master holds him, not the empty deck
                def wt(w, ms):
                    q = P(act, ms, 0)
                    return [q[0] - 4.0, q[1] * 0.5, q[2] + 2.0]
                shot(t0, t1, name, const([crowd[0] + 55, 0, 16]), wt, lin(40, 34),
                     "The master from the FOH tower: him out in the crowd, the stadium around him", focus=act)
            else:
                shot(t0, t1, name, const([crowd[0] + 55, 0, 16]), lambda w, ms: [-60, 0, 7], lin(35, 31),
                     "The master: the whole stage from the FOH tower, the LED wall, the band risers, the crowd below",
                     focus=act)

    def dj_rig(name, t0, t1, opts=None):
        who.update(kind="dj", act=None)
        side = rnd.choice((-1, 1))
        crash = (opts or {}).get("crash")
        if name == "dj_foh":
            shot(t0, t1, name, const([crowd[0] + 40, djp[1] * 0.3 + 3 * side, 7.0]), const(DJH),
                 crash_fov(t0, 14, 6) if crash else lin(14, 11), "Front of house, long lens on the DJ, a slow zoom",
                 focus="dj")
        elif name == "dj_hands":
            a0 = v_add(djp, v_mul(dfwd, 1.4), v_mul(dright, 0.35 * side), [0, 0, 1.8])
            shot(t0, t1, name, lin(a0, v_add(a0, v_mul(dright, -0.2 * side))), const(v_add(djp, v_mul(dfwd, 0.5), [0, 0, 1.1])),
                 const(47), "Insert: his hands on the platters and the mixer, one highlight on the jog wheel", focus="dj")
        elif name == "dj_face":
            a0 = v_add(djp, v_mul(dfwd, 2.3), v_mul(dright, 0.4 * side), [0, 0, 1.7])
            shot(t0, t1, name, lin(a0, v_add(a0, v_mul(dfwd, -0.3))), const(DJH), lin(29, 24),
                 "Close-up on the DJ, a slow push", focus="dj")
        elif name == "dj_ots":
            shot(t0, t1, name, lin(v_add(djp, v_mul(dfwd, -1.3), v_mul(dright, 0.55), [0, 0, 1.9]),
                                   v_add(djp, v_mul(dfwd, -1.0), v_mul(dright, 0.7), [0, 0, 1.95])),
                 const(crowd), const(63), "Over the DJ's shoulder at the stadium", focus="dj")
        elif name == "dj_drone":
            def orb(w, ms):
                ang = math.radians(-40 * side + 60 * side * w)
                return v_add(djp, [14 * math.cos(hd + ang), 14 * math.sin(hd + ang), 8])
            shot(t0, t1, name, orb, const(DJH), const(63), "Drone orbiting the DJ riser at 8 m", focus="dj")
        elif name == "crowd_reverse_dj":
            a0 = [-53.5, 6 * side, 4.2]
            shot(t0, t1, name, lin(a0, v_add(a0, [0, -4 * side, 0])), const(v_add(crowd, [10, 0, 0])), const(84),
                 "Reverse from the lip of the empty stage: the crowd, wide, the light rig raking over them")
        elif name == "drone_crowd":
            performer_rig("drone_crowd", None, t0, t1)
        elif name == "wide_master":
            shot(t0, t1, name, const([crowd[0] + 55, 0, 16]), lambda w, ms: [-62, -4, 7], lin(35, 31),
                 "The master: the whole stage from the FOH tower, the DJ riser lit, the crowd below")

    def step_dir(tr, ms, lead):
        """The way he is heading around ms (searching up to 6 s each side); toward the crowd if he never moves."""
        for dt in range(500, 6001, 500):
            for t_ in (ms + dt, ms - dt):
                a_, b_ = tr.at(ms), tr.at(t_)
                d = [b_[0] - a_[0], b_[1] - a_[1]] if t_ > ms else [a_[0] - b_[0], a_[1] - b_[1]]
                n = math.hypot(*d)
                if n > 0.05:
                    d = [d[0] / n, d[1] / n]
                    return d
        return [1.0, 0.0]

    def follow_walk(act, t0, t1, note, behind=2.6, lead=False):
        who.update(kind="walk", act=act)

        heading = [None]

        def f(w, ms):
            tr = acts[act]
            a_ = tr.at(ms)
            b_ = tr.at(ms + (1200 if lead else -1200))
            d = [a_[0] - b_[0], a_[1] - b_[1]] if not lead else [b_[0] - a_[0], b_[1] - a_[1]]
            n = math.hypot(*d)
            if n < 0.05:  # standing still: keep the last heading (no heading put the lens inside his head)
                d = heading[0] or (step_dir(tr, ms, lead))
            else:
                d = [d[0] / n, d[1] / n]
            heading[0] = d
            s_ = -1 if lead else 1
            return [a_[0] - d[0] * behind * s_, a_[1] - d[1] * behind * s_ + 0.35, a_[2] + (1.0 if lead else 1.7)]
        shot(t0, t1, "walk_" + ("lead" if lead else "follow"), f, tgt_actor(act, 1.4), const(47 if not lead else 40),
             note, handheld=0.012, focus=act)

    BARS = {"verse": 4, "chorus": 2, "prechorus": 2, "breakdown": 4, "intro": 4, "outro": 4, "bridge": 4,
            "dance_break": 2, "drop": 2}
    POOL = {"verse": ["foh_long", "pit_low", "steadicam_arc", "jib_sweep", "wing_low", "face_close", "foh_close",
                      "drone_orbit", "wide_master"],
            "chorus": ["pit_low", "crowd_reverse", "steadicam_arc", "drone_orbit", "jib_sweep", "foh_long", "wing_low",
                       "drone_crowd"],
            "prechorus": ["face_close", "foh_close", "steadicam_arc", "push_in"],
            "breakdown": ["overhead", "push_in"], "bridge": ["face_close", "steadicam_arc", "foh_close"],
            "dance_break": ["wide_master", "drone_orbit", "jib_sweep", "pit_low"], "drop": ["drone_orbit", "pit_low"]}
    DJ_POOL = {"chorus": ["dj_foh", "crowd_reverse_dj", "dj_drone", "drone_crowd", "dj_ots"],
               "verse": ["dj_hands", "dj_face", "dj_ots", "wide_master", "dj_drone"]}

    MAP_RIGS = [("runway track", "runway_track"), ("drone pull", "drone_pullback"), ("orbit", "drone_orbit"),
                ("drone", "drone_orbit"), ("overhead", "overhead"), ("push in", "push_in"), ("jib", "jib_sweep"),
                ("steadicam", "steadicam_arc"), ("crowd reverse", "crowd_reverse"), ("low angle", "pit_low"),
                ("pit", "pit_low"), ("close-up", "face_close"), ("long lens", "foh_long"),
                ("wide master", "wide_master"), ("wide", "wide_master")]

    def map_rig(words, act, ms, e):
        """The rig a section's camera note asks for (the show map's "camera"), where it fits where she is."""
        w = (words or "").lower()
        for key, rig in MAP_RIGS:
            if key in w:
                if rig == "runway_track" and not (on_runway(act, ms) or on_runway(act, e)):
                    continue
                if rig == "drone_pullback" and not on_b(act, ms):
                    return "drone_orbit"
                return rig
        return None

    def bar_ms_of(s):
        return 240000.0 / s["bpm"]

    def snap(s, ms):
        d = s["downbeats"]
        return min(d, key=lambda x: abs(x - ms)) if d else ms

    last = None
    cover_from = 0.0
    for si, s in enumerate(songs):
        bm = bar_ms_of(s)
        nxt = songs[si + 1]["offsetMs"] if si + 1 < len(songs) else end_ms
        # changeover / DJ songs: the DJ, the crowd, then the walk-on of the next act in its outro (and the walk-off of
        # the last one in its first bars)
        if s["changeover"]:
            out_act = next((x for x, w in windows.items() if w["walkOut"] and s["offsetMs"] - 1 <= w["walkOut"][0] <= nxt), None)
            in_act = next((x for x, w in windows.items() if s["offsetMs"] <= w["walkIn"][0] <= nxt), None)
            ms = max(s["offsetMs"], cover_from)
            if si == 0:  # the night opens on the stadium
                e = snap(s, ms + 4 * bm)
                shot(ms, e, "drone_open", lin(v_add(crowd, [60, 40, 60]), v_add(crowd, [20, 10, 32])),
                     lin([-60, 0, 8], [-64, -6, 6]), lin(84, 63),
                     "Open: the drone comes in over the stadium at night, 70,000 lights, toward the stage")
                ms = e
            if out_act:  # she walks off: a long-lens follow up the deck, then the DJ takes it
                w0, w1 = windows[out_act]["walkOut"]
                if ms < w0:
                    dj_rig("dj_foh", ms, w0)
                    ms = w0
                e = min(w0 + 14000, w1)
                shot(ms, e, "foh_long", const([crowd[0] + 38, 0, 7.5]), tgt_actor(out_act), lin(10, 14),
                     f"{out_act}: the walk-off, long lens from front of house as she heads upstage, waving to the crowd",
                     focus=out_act)
                ms = e
            walk_t = windows[in_act]["walkIn"][0] if in_act else nxt
            k = 0
            while ms < walk_t - bm:
                lab = "chorus" if any(x["label"] in ("chorus", "drop") and s["offsetMs"] + x["startMs"] <= ms < s["offsetMs"] + x["endMs"]
                                      for x in s["plan"]["sections"]) else "verse"
                e = snap(s, ms + (2 if lab == "chorus" else 4) * bm)
                if e <= ms + bm * 0.5:
                    e = ms + 4 * bm
                e = min(e, walk_t)
                pool = [x for x in DJ_POOL[lab] if x != last]
                name = pool[k % len(pool)] if k < 2 else rnd.choice(pool)
                dj_rig(name, ms, e, {"crash": lab == "chorus" and k % 4 == 0})
                last, ms, k = name, e, k + 1
            if in_act:  # the walk-on: follow her out of the dressing room, lead her up onto the deck
                w0, w1 = windows[in_act]["walkIn"]
                ms = max(ms, w0)
                mid = w0 + (w1 - w0) * 0.62
                follow_walk(in_act, ms, mid, f"{in_act}: the walk-on, a gimbal oner following her out of the dressing "
                            "room and down the tunnel, the crowd's roar growing ahead of her")
                follow_walk(in_act, mid, w1, f"{in_act}: the gimbal swings round and leads her up the ramp onto the deck, "
                            "the stage light hitting her face", lead=True)
                shot(w1, nxt, "wide_master", const([crowd[0] + 55, 0, 16]), lambda w, ms: [-60, 0, 7], lin(35, 28),
                     f"{in_act} on her mark as the DJ's last bar lands: the master, the stadium erupting", focus=in_act)
                ms = nxt
            else:
                dj_rig("wide_master", ms, nxt)
            cover_from = nxt
            continue
        act = s["act"]
        off = s["offsetMs"]
        k_song = 0
        for sec in s["plan"]["sections"]:
            lab = sec["label"]
            t0 = max(off + sec["startMs"], cover_from)
            t1 = off + sec["endMs"]
            if sec is s["plan"]["sections"][-1]:
                t1 = nxt if si + 1 < len(songs) else end_ms
            if t1 - t0 < bm * 0.9:
                if shots and t0 < t1:
                    shots[-1]["t1"] = round(t1)
                    shots[-1]["keys"][-1]["ms"] = round(t1)
                continue
            n = BARS.get(lab, 4)
            ms, k = t0, 0
            song_end = off + s["durMs"]
            while ms < t1 - bm * 0.5:
                e = snap(s, ms + n * bm)
                if e <= ms + bm * 0.5:
                    e = ms + n * bm
                if e > t1 - bm * 0.5:
                    e = t1
                opts = {}
                if ms >= song_end:  # between songs: the crowd
                    name = "drone_crowd" if rnd.random() < 0.5 else "crowd_reverse"
                elif k_song == 0:  # the song opens wide
                    name = "wide_master" if lab == "intro" else rnd.choice(("jib_sweep", "wide_master"))
                elif k == 0 and map_rig(sec.get("camera"), act, ms, e):  # the show map's camera for the section
                    name = map_rig(sec.get("camera"), act, ms, e)
                    if lab in ("chorus", "drop") and name in ("pit_low", "foh_long"):
                        opts = {"crash": True}
                elif on_runway(act, ms) and on_runway(act, e) and rnd.random() < 0.7:
                    name = "runway_track"
                elif on_b(act, ms) and lab in ("chorus", "verse") and rnd.random() < 0.45:
                    name = rnd.choice(("drone_orbit", "steadicam_arc", "overhead"))
                elif lab in ("chorus", "drop") and k == 0:
                    name, opts = rnd.choice(("pit_low", "foh_long")), {"crash": True}
                elif lab in ("chorus", "drop") and k == 2:
                    name = "crowd_reverse"
                elif lab == "prechorus" and e >= t1 - 1 and rnd.random() < 0.5:
                    name = "push_in"
                elif lab == "breakdown":
                    name = POOL["breakdown"][k % 2]
                elif lab == "outro" and e >= t1 - 1 and t1 >= song_end - 1:
                    name = "drone_pullback"
                else:
                    pool = [x for x in POOL.get(lab, POOL["verse"]) if x != last] or ["foh_long"]
                    name = rnd.choice(pool)
                performer_rig(name, act, ms, e, opts)
                last, ms, k, k_song = name, e, k + 1, k_song + 1
        cover_from = nxt

    shots.sort(key=lambda x: x["t0"])
    # ---- re-shoots: a shot that failed a check gets another rig, nothing else in the cut moves ----
    if a.retakes and a.retakes.exists():
        bad = {int(k): set(v) for k, v in json.loads(a.retakes.read_text()).items()}
        SAFE = {"perf": ["foh_long", "wide_master", "jib_sweep", "foh_close", "drone_orbit", "pit_low", "face_close"],
                "walk": ["foh_long", "wide_master"], "crowd": ["drone_crowd", "wide_master"],
                "dj": ["dj_foh", "wide_master", "dj_drone", "dj_face", "crowd_reverse_dj"]}
        keep, n_re, n_out = [], 0, 0
        for x in shots:
            tried = bad.get(x["t0"])
            if not tried:
                keep.append(x)
                continue
            alts = [r for r in SAFE.get(x["kind"], SAFE["dj"]) if r not in tried and r != x["rig"]]
            rnd = random.Random(x["t0"])  # noqa: F841  (the re-shot rig's own randomness, independent of the cut)
            if not alts:
                keep.append(x)
                n_out += 1
                continue
            before = len(shots)
            if x["kind"] in ("perf", "walk"):
                performer_rig(alts[0], x["act"], x["t0"], x["t1"])
            elif x["kind"] == "crowd":
                performer_rig(alts[0], None, x["t0"], x["t1"])
            else:
                dj_rig(alts[0], x["t0"], x["t1"])
            new = shots[before:]
            del shots[before:]
            if new:
                new[0]["note"] = "Re-shot: " + new[0]["note"]
                keep.append(new[0])
                n_re += 1
            else:
                keep.append(x)
        shots = sorted(keep, key=lambda x: x["t0"])
        print(f"re-shoots: {n_re} shots on another rig" + (f", {n_out} with no rig left to try" if n_out else ""))
    # close any hairline gaps (rounding) and check contiguous cover
    for x, y in zip(shots, shots[1:]):
        if 0 < y["t0"] - x["t1"] <= 2:
            x["t1"] = y["t0"]
            x["keys"][-1]["ms"] = y["t0"]
    for x, y in zip(shots, shots[1:]):
        if abs(x["t1"] - y["t0"]) > 1:
            raise SystemExit(f"gap/overlap in the cut at {x['t1']} ({x['rig']}) -> {y['t0']} ({y['rig']})")
    if a.from_ms:
        shots = [x for x in shots if x["t1"] > a.from_ms]
    cut = {"schema": "stageverse-video-cut.v1", "title": C["name"], "fps": a.fps, "endMs": round(end_ms),
           "resolution": [1920, 1080], "concert": {"setlist": str(a.concert.resolve().relative_to(REPO)),
                                                   "sequence": "/Game/Shows/Concerts/LS_" + "".join(c for c in C["name"].title() if c.isalnum())},
           "songs": [{"title": s["title"], "audio": s["audio"], "plan": s["planPath"], "offsetMs": round(s["offsetMs"]),
                      "durMs": s["durMs"], "bpm": s["bpm"], "act": s["act"] or "DJ"} for s in songs],
           "actors": {act: {"frame": "kit", "keys": [[round(t_), *[round(c, 3) for c in p]] for t_, p in tr.k],
                            "on": round(windows[act]["on"]), "off": round(windows[act]["off"])}
                      for act, tr in acts.items()},
           "dj": {"label": DJ["dj"]["actor"]}, "shots": shots}
    a.out.write_text(json.dumps(cut, indent=0) + "\n")

    def hms(ms):
        ms = int(ms)
        return f"{ms // 3600000}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d}"
    lines = [f"# {C['name']}: broadcast shot list", "",
             f"{len(shots)} shots over {hms(end_ms)}, cut on the bar.", "", "## Running order", ""]
    for s in songs:
        lines.append(f"- {hms(s['offsetMs'])} {s['title']} ({s['act'] or 'DJ'})")
    for act, w in windows.items():
        lines.append(f"- {act}: walk-on {hms(w['walkIn'][0])} to {hms(w['walkIn'][1])}"
                     + (f", walk-off {hms(w['walkOut'][0])} to {hms(w['walkOut'][1])}" if w["walkOut"] else ""))
    lines += ["", "## Shots", "", "| # | time | rig | shot |", "|---|---|---|---|"]
    for i, x in enumerate(shots, 1):
        lines.append(f"| {i} | {hms(x['t0'])} | {x['rig']} | {x['note']} |")
    a.out.with_suffix(".md").write_text("\n".join(lines) + "\n")
    rigs = sorted({x["rig"] for x in shots})
    print(f"{len(shots)} shots on {len(rigs)} rigs, {end_ms / 60000:.1f} min -> {a.out}")
    for act, w in windows.items():
        print(f"{act}: on {w['on'] / 1000:.1f} s, walk-in ends {w['walkIn'][1] / 1000:.1f} s, off {w['off'] / 1000:.1f} s")


if __name__ == "__main__":
    main()
