"""Plan the cut of a pre-show video: the fan's walk, the artist's view, drones, then live multi-camera coverage.

    python pipeline/video/plan_cut.py [--video content/video/preshow_dj.json] [--out content/video/preshow_dj.cut.json]

Reads the video brief (songs, the fan's route, the DJ) and writes the cut: every shot with its time window, its camera
rig, and camera keys (position, look-at target, lens as a diagonal field of view), plus the fan's walk and moves and
the DJ's loops (Play / Hype / Idle) on the show clock. unreal/Scripts/build_video.py turns the cut into a Level
Sequence and renders it. Pure Python: run it anywhere, read the shot list it prints, edit the brief, run again.

Camera grammar (the scorsese-shot-language skill, applied to a live concert):
  - the fan's arrival is one gliding walk-through split into a few long takes (lead, follow, low lead), the camera
    never ahead of the music: one cut per two bars or more;
  - the reversal (fan -> artist) is an over-the-shoulder from behind the DJ looking out at the crowd, then his POV;
  - the drop is a drone reveal; choruses cut every two bars with a crash zoom on the first downbeat and one cut to the
    fan cheering; verses hold four bars; breakdowns go to the god's-eye overhead and a slow push-in;
  - one rig and one move per shot; lenses locked per shot (crash zooms excepted); handheld only in the pit.

Frames: "kit" = the stage kit (metres, +x toward the audience, stage centre mark at (-60, 0)); "venue" = the stadium
model (metres, field centre origin). Targets may also name an actor: {"actor": "dj"|"fan", "dz": m}.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
KEY_MS = 250  # camera key spacing


# ------------------------------------------------------------------ helpers
def v_add(*vs):
    return [sum(c) for c in zip(*vs)]


def v_mul(v, k):
    return [c * k for c in v]


def v_lerp(a, b, w):
    return [x + (y - x) * w for x, y in zip(a, b)]


def v_norm(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def ease(w):
    w = min(max(w, 0.0), 1.0)
    return w * w * (3 - 2 * w)


def store_local(site, x, y, z=0.0):
    """Showroom local frame (origin mid back wall, +x out through the storefront) -> venue metres."""
    th = math.radians(site["theta_deg"])
    r = site["back_r"] + x
    return [r * math.cos(th) - y * math.sin(th), r * math.sin(th) + y * math.cos(th), site["floor_z"] + z]


class Path_:
    """A walk: points (venue m) covered at a speed from a start time; position at any ms."""

    def __init__(self, pts, t0, speed):
        self.pts, self.t0, self.speed = pts, t0, speed
        self.cum = [0.0]
        for p, q in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.dist(p[:2], q[:2]))
        self.t1 = t0 + self.cum[-1] / speed * 1000.0

    def at(self, ms):
        d = min(max((ms - self.t0) / 1000.0 * self.speed, 0.0), self.cum[-1])
        for i in range(len(self.pts) - 1):
            if d <= self.cum[i + 1] or i == len(self.pts) - 2:
                seg = max(self.cum[i + 1] - self.cum[i], 1e-6)
                return v_lerp(self.pts[i], self.pts[i + 1], (d - self.cum[i]) / seg)
        return list(self.pts[-1])

    def heading(self, ms):
        a, b = self.at(ms - 200), self.at(ms + 200)
        d = [b[0] - a[0], b[1] - a[1]]
        if math.hypot(*d) < 1e-3:
            return None
        return v_norm(d)


# ------------------------------------------------------------------ the plan
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--video", type=Path, default=REPO / "content/video/preshow_dj.json")
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    V = json.loads(a.video.read_text())
    out = a.out or a.video.with_name(a.video.stem + ".cut.json")
    rnd = random.Random(V.get("seed", 7))

    # ---- songs on one clock ----
    songs, t = [], 0.0
    for s in V["songs"]:
        plan = json.loads((REPO / s["plan"]).read_text())
        beats = json.loads((REPO / s["beats"]).read_text())
        dur = plan["sections"][-1]["endMs"]
        songs.append({"title": plan["song"], "audio": s["audio"], "plan": s["plan"], "offsetMs": t, "bpm": beats["bpm"],
                      "durMs": dur, "downbeats": [t + d for d in beats["downbeats"]],
                      "sections": [{"label": x["label"], "t0": t + x["startMs"], "t1": t + x["endMs"]}
                                   for x in plan["sections"]]})
        t += dur + V.get("gapMs", 1500)
    end_ms = t - V.get("gapMs", 1500) + V.get("tailMs", 2500)
    s0 = songs[0]
    D = s0["downbeats"]

    def bar(k):  # the k-th downbeat of the first song (bar 0 = first downbeat)
        return D[k]

    # ---- the fan's route ----
    R = V["fan"]["route"]
    site = R["store"]
    car = store_local(site, *R["car_local"])
    stand = store_local(site, *R["stand_local"])
    walk_spd = V["fan"]["walk_mps"]
    p_store = Path_([store_local(site, *p) for p in R["store_exit_local"]], bar(4) + 300, walk_spd)
    door = R["tower_door"]
    rad = v_norm(door[:2])
    tan = [-rad[1], rad[0]]  # direction of increasing angle (from the showroom toward this door)
    conc = [v_add(door, v_mul(rad + [0], o) , v_mul(tan + [0], -t_)) for o, t_ in R["concourse_offsets"]]
    for p in conc:
        p[2] = door[2]
    p_conc = Path_(conc, bar(7) - 600, walk_spd)
    p_corr = Path_(R["corridor"], bar(9) - 400, walk_spd)
    spot = R["suite_spot"]
    stage_v = R["stage_dir_target"]  # venue point the fan faces from the suite (the stage)
    face = v_norm([stage_v[0] - spot[0], stage_v[1] - spot[1]])

    fan_keys, fan_face = [], []  # (ms, [x,y,z]) / (ms, [dx,dy]) venue frame; constant between cut jumps

    def key_path(p, t_end):
        ms = p.t0 - 1
        fan_keys.append((p.t0 - 1, p.at(p.t0)))
        fan_face.append((p.t0 - 1, p.heading(p.t0 + 300)))
        while ms < min(p.t1, t_end):
            ms = min(ms + 250, p.t1, t_end)
            fan_keys.append((ms, p.at(ms)))
            h = p.heading(ms)
            if h:
                fan_face.append((ms, h))
    fan_keys.append((0, stand))
    fan_face.append((0, v_norm([car[0] - stand[0], car[1] - stand[1]])))
    key_path(p_store, bar(7) - 601)
    key_path(p_conc, bar(9) - 401)
    key_path(p_corr, bar(11) - 1)
    fan_keys.append((bar(11), spot))
    fan_face.append((bar(11), face))
    fan_keys.sort(key=lambda k: k[0])
    fan_face.sort(key=lambda k: k[0])

    def fan_at(ms):
        prev = fan_keys[0]
        for k in fan_keys:
            if k[0] > ms:
                if ms < prev[0] + 1 or k[0] - prev[0] > 2000:  # a cut jump: hold
                    return list(prev[1])
                return v_lerp(prev[1], k[1], (ms - prev[0]) / (k[0] - prev[0]))
            prev = k
        return list(prev[1])

    stride = V["fan"].get("stride_m", 0.75)
    walk_rate = walk_spd / (2 * stride / V["fan"].get("walk_clip_s", 1.542))
    walks = [(p_store.t0, min(p_store.t1, p_conc.t0 - 1)), (p_conc.t0, min(p_conc.t1, p_corr.t0 - 1)),
             (p_corr.t0, min(max(p_corr.t1, p_corr.t0 + 500), bar(11)))]
    fan_anim, t_ = [], 0
    for w0, w1 in walks:  # standing between the walks (or stopped at a door), walking along them
        if w0 > t_:
            fan_anim.append((t_, w0, "IdleBreathe", 1.0))
        fan_anim.append((w0, w1, "Walk", walk_rate))
        t_ = w1
    fan_anim += [(t_, bar(13), "IdleBreathe", 1.0), (bar(13), bar(19), "ExcitedHype", 1.0)]
    cheer = {"chorus": ["JoyJump", "FistPump"], "verse": ["HappyBounce"], "prechorus": ["ExcitedHype"],
             "breakdown": ["IdleBreathe"], "intro": ["HappyBounce"], "outro": ["ExcitedHype"]}
    k = 0
    for s in songs:
        for sec in s["sections"]:
            t0 = max(sec["t0"], bar(19)) if s is s0 else sec["t0"]
            if t0 >= sec["t1"]:
                continue
            opts = cheer.get(sec["label"], ["HappyBounce"])
            fan_anim.append((t0, sec["t1"], opts[k % len(opts)], 1.0))
            k += 1
    fan_anim.append((songs[-1]["offsetMs"] + songs[-1]["durMs"], end_ms, "FistPump", 1.0))
    for s, nxt in zip(songs, songs[1:]):  # between the songs
        fan_anim.append((s["offsetMs"] + s["durMs"], nxt["offsetMs"], "FistPump", 1.0))

    # ---- the DJ's loops ----
    dj = V["dj"]
    dj_anim = []
    for s in songs:
        bar_ms = 240000.0 / s["bpm"]
        for sec in s["sections"]:
            t0, t1, lab = sec["t0"], sec["t1"], sec["label"]
            if lab == "chorus":
                mid = min(t0 + 4 * bar_ms, t1)
                dj_anim += [(t0, mid, "Hype"), (mid, t1, "Play")]
            elif lab in ("prechorus", "outro") and t1 - t0 > 3 * bar_ms:
                dj_anim += [(t0, t1 - 2 * bar_ms, "Play"), (t1 - 2 * bar_ms, t1, "Hype")]
            else:
                dj_anim.append((t0, t1, "Play"))
    # tempo and phase: each span knows its song
    dj_spans = []
    for (t0, t1, mode) in dj_anim:
        s = next(x for x in songs if x["offsetMs"] - 1 <= t0 < x["offsetMs"] + x["durMs"] + 1)
        rate = s["bpm"] / V["dj"].get("loop_bpm", 120.0)
        if rate > 1.3:
            rate /= 2
        dj_spans.append([round(t0), round(t1), mode, round(rate, 5), round(-(t0 - s["downbeats"][0]) * rate, 1)])
    for s, nxt in zip(songs, songs[1:]):
        dj_spans.append([round(s["offsetMs"] + s["durMs"]), round(nxt["offsetMs"]), "Idle", 1.0, 0.0])
    dj_spans.append([round(songs[-1]["offsetMs"] + songs[-1]["durMs"]), round(end_ms), "Idle", 1.0, 0.0])
    dj_spans.sort()

    # ---- cameras ----
    djp = dj["at_kit"]
    hd = math.radians(dj["heading_deg"])
    fwd = [math.cos(hd), math.sin(hd), 0.0]  # the way he faces (kit frame)
    right = [fwd[1], -fwd[0], 0.0]
    H = v_add(djp, [0, 0, 1.65])
    deck = v_add(djp, v_mul(fwd, 0.5), [0, 0, 1.0])
    crowd = V["crowd_kit"]  # a point in the middle of the floor crowd
    shots = []

    def jit(t, amp, seed):
        return [amp * (math.sin(t * 0.0071 + seed) + 0.5 * math.sin(t * 0.0173 + 2 * seed)) for seed in (seed, seed + 1.3, seed + 2.6)]

    def shot(t0, t1, rig, frame, pos, tgt, fov, note, handheld=0.0, rot=None, focus=None):
        """pos/tgt/fov: functions of w in [0,1] (and ms); keys every KEY_MS plus the ends."""
        keys, ms = [], t0
        seed = rnd.random() * 10
        while True:
            w = (ms - t0) / max(t1 - t0, 1)
            P = pos(w, ms)
            T = tgt(w, ms) if tgt else None
            if handheld:
                P = v_add(P, jit(ms, handheld, seed))
                if isinstance(T, list):
                    T = v_add(T, jit(ms, handheld * 1.5, seed + 5))
            k_ = {"ms": round(ms), "pos": [round(c, 3) for c in P], "fov": round(fov(w, ms), 2)}
            if rot:
                k_["rot"] = [round(c, 2) for c in rot(w, ms)]
            else:
                k_["tgt"] = [round(c, 3) for c in T] if isinstance(T, list) else T
            keys.append(k_)
            if ms >= t1:
                break
            ms = min(ms + KEY_MS, t1)
        shots.append({"t0": round(t0), "t1": round(t1), "rig": rig, "frame": frame, "note": note, "keys": keys,
                      "focus": focus})

    const = lambda v: (lambda w, ms: v)  # noqa: E731
    lin = lambda a_, b_, f=ease: (lambda w, ms: v_lerp(a_, b_, f(w)) if isinstance(a_, list) else a_ + (b_ - a_) * f(w))  # noqa: E731

    # 1. insert: the car turning on its plinth
    shot(0, bar(2), "store_insert", "venue",
         lin(store_local(site, 9.6, 2.6, 0.55), store_local(site, 9.3, 1.9, 0.6)),
         const(v_add(car, [0, 0, 0.55])), const(29),
         "Insert, low: the Obsidian turning on its plinth, camera 0.6 m off the floor, 29 deg, a slow drift in")
    # 2. the fan admiring it, across the car
    fan_head = lambda w, ms: v_add(fan_at(ms), [0, 0, 1.6])  # noqa: E731
    shot(bar(2), bar(4), "store_across", "venue",
         lin(store_local(site, 2.6, -0.8, 1.45), store_local(site, 3.3, -1.3, 1.5)), fan_head, lin(47, 40),
         "Across the car: the fan in the TDZ Golf Club polo admiring it, the roofline soft in the foreground, push in")
    # 3. the oner out of the store: leading him
    lead = lambda p, ahead, h: (lambda w, ms: v_add(p.at(ms + ahead), [0, 0, h]))  # noqa: E731
    shot(bar(4), bar(7), "fan_lead", "venue", lead(p_store, 1900, 1.45), fan_head, const(63),
         "Oner: gimbal leading the fan out of the showroom at chest height, 63 deg, the car turning behind him")
    # 4. concourse: following over his shoulder toward the tower door
    def follow(p, behind, h, side):
        def f(w, ms):
            c = p.at(ms - behind)
            hdg = p.heading(ms) or [0, 1]
            return v_add(c, [hdg[1] * side, -hdg[0] * side, h])
        return f
    shot(bar(7), bar(9), "fan_follow", "venue", follow(p_conc, 1400, 1.72, 0.4),
         lambda w, ms: v_add(p_conc.at(ms + 1500), [0, 0, 1.4]), const(47),
         "Follow: over the fan's right shoulder down the main concourse to the stair tower door, 47 deg")
    # 5. the suite corridor: low lead
    shot(bar(9), bar(11), "fan_corridor", "venue", lead(p_corr, 1700, 1.0), fan_head, const(63),
         "Low lead: waist-high gimbal backing down the suite corridor, the fan walking into the lens")
    # 6. the suite: over his shoulder, push past him to the stage (the fan's perspective)
    fwd_v = face + [0.0]
    side_v = [face[1], -face[0], 0.0]
    shot(bar(11), bar(15), "suite_reveal", "venue",
         lin(v_add(spot, v_mul(fwd_v, -1.5), v_mul(side_v, 0.45), [0, 0, 1.75]),
             v_add(spot, v_mul(fwd_v, 0.5), v_mul(side_v, 0.7), [0, 0, 1.95])),
         lambda w, ms: {"lerp": [v_add(spot, v_mul(fwd_v, 3.0), [0, 0, 1.2]), {"actor": "dj", "dz": 1.4}, ease(w)]},
         lin(47, 24), "The fan's perspective: over his shoulder on the suite balcony, the camera pushes past him and "
         "the lens tightens onto the DJ booth across the bowl", focus="dj")
    # 7. the artist's perspective: over the DJ's shoulder at the crowd
    shot(bar(15), bar(17), "dj_ots", "kit",
         lin(v_add(djp, v_mul(fwd, -1.3), v_mul(right, 0.55), [0, 0, 1.9]),
             v_add(djp, v_mul(fwd, -1.0), v_mul(right, 0.7), [0, 0, 1.95])),
         const(crowd), const(63), "The artist's perspective: over the DJ's right shoulder, his hands on the decks, "
         "70,000 people in front of him", focus="dj")
    # 8. his POV: out over the crowd, a slow push
    shot(bar(17), bar(19), "dj_pov", "kit",
         lin(v_add(djp, v_mul(fwd, 0.5), [0, 0, 1.75]), v_add(djp, v_mul(fwd, 1.6), [0, 0, 1.95])),
         lin(v_add(crowd, [8, 0, 1.0]), v_add(crowd, [4, 0, 2.0])), lin(84, 63),
         "His POV at head height, the decks at the bottom of frame, pushing out over the crowd into the drop")
    # 9. the drop: drone reveal from the crowd to the DJ
    shot(bar(19), bar(21), "drone_reveal", "kit",
         lin(v_add(crowd, [8, -14, 6]), v_add(djp, v_mul(fwd, 22), [0, 0, 14])), const(H), lin(84, 63),
         "The drop: the drone rises off the crowd and flies at the stage, landing on the DJ", focus="dj")
    # 10. drone over the crowd
    shot(bar(21), bar(23), "drone_crowd", "kit", lin(v_add(crowd, [18, 34, 30]), v_add(crowd, [2, 28, 26])),
         lin(v_add(crowd, [-4, 0, 0]), v_add(crowd, [-14, 0, 0])), const(84),
         "Drone, high: sliding along the side of the floor crowd, hands up in the light", focus=None)

    # ---- live coverage for everything after ----
    POOL = {"verse": ["foh_long", "steadicam_arc", "pit_low", "jib_sweep", "crowd_reverse", "insert_hands", "drone_dj",
                      "drone_crowd", "deck_low"],
            "chorus": ["pit_low", "deck_low", "drone_dj", "face_close", "crowd_reverse", "jib_sweep", "drone_crowd",
                       "steadicam_arc"],
            "prechorus": ["insert_hands", "face_close", "steadicam_arc", "pit_low", "foh_long"],
            "breakdown": ["overhead", "push_in"], "intro": ["drone_crowd", "foh_long"], "outro": ["drone_pullback"]}
    BARS = {"verse": 4, "chorus": 2, "prechorus": 2, "breakdown": 4, "intro": 4, "outro": 4}

    def rig(name, t0, t1, opts=None):
        opts = opts or {}
        side = rnd.choice((-1, 1))
        crash = opts.get("crash")
        fov = (lambda w, ms: 63 if ms - t0 < 0 else (63 + (18 - 63) * min((ms - t0) / 350.0, 1.0))) if crash else None
        whip = opts.get("whip")

        def T(base):
            if not whip:
                return const(base)
            off = v_add(base, v_mul(right, 30 * side))
            return lambda w, ms: off if ms - t0 < 1 else base
        if name == "foh_long":
            shot(t0, t1, name, "kit", const([crowd[0] + 40, djp[1] * 0.3 + 3 * side, 7.0]), T(H), fov or lin(14, 11),
                 "Front of house, long lens: compressed from the mix riser, a slow zoom in on the DJ", focus="dj")
        elif name == "pit_low":
            a0 = [-50.5, djp[1] + 3.5 * side, 2.3]  # on the pit riser behind the barricade, clear of the deck lip
            shot(t0, t1, name, "kit", lin(a0, v_add(a0, [0, -1.6 * side, 0.1])), T(H), fov or const(47),
                 "Pit, handheld at the barricade looking up at the DJ, the crowd's hands crossing the bottom of frame",
                 handheld=0.03, focus="dj")
        elif name == "deck_low":
            a0 = [-60.5, djp[1] + 2.5 * side, 3.2]
            shot(t0, t1, name, "kit", lin(a0, v_add(a0, [0, -1.2 * side, 0])), T(H), fov or const(63),
                 "Deck level, low, looking up at the DJ tower: he stands over the frame", focus="dj")
        elif name == "steadicam_arc":
            def arc(w, ms):
                ang = math.radians(-35 * side + 70 * side * ease(w))
                d = [math.cos(hd + ang), math.sin(hd + ang), 0]
                return v_add(djp, v_mul(d, 6.0), [0, 0, 0.9])
            shot(t0, t1, name, "kit", arc, T(H), fov or const(63),
                 "Arc round the DJ riser at his height, the LED wall swinging behind him",
                 focus="dj")
        elif name == "jib_sweep":
            shot(t0, t1, name, "kit", lin([-44, djp[1] - 9 * side, 9.5], [-50, djp[1] + 4 * side, 7.0]), T(H),
                 fov or lin(47, 35), "Crane sweeping in over the front rows toward the DJ", focus="dj")
        elif name == "drone_dj":
            def orb(w, ms):
                ang = math.radians(-40 * side + 60 * side * w)
                d = [math.cos(hd + ang), math.sin(hd + ang), 0]
                return v_add(djp, v_mul(d, 14), [0, 0, 8])
            shot(t0, t1, name, "kit", orb, T(H), fov or const(63), "Drone orbiting the DJ riser at 8 m", focus="dj")
        elif name == "drone_crowd":
            y = 30 * side
            shot(t0, t1, name, "kit", lin(v_add(crowd, [20, y, 30]), v_add(crowd, [0, y * 0.8, 26])),
                 T(v_add(crowd, [-10, 0, 0])), fov or const(84), "Drone, high over the floor crowd, sliding toward the stage")
        elif name == "drone_pullback":
            shot(t0, t1, name, "kit", lin(v_add(djp, v_mul(fwd, 12), [0, 0, 6]), v_add(crowd, [25, 0, 45])), const(H),
                 const(84), "Drone pulling back and up from the DJ until the whole stadium is in frame", focus=None)
        elif name == "crowd_reverse":
            a0 = [-53.5, djp[1] * 0.5 + 6 * side, 4.2]
            shot(t0, t1, name, "kit", lin(a0, v_add(a0, [0, -4 * side, 0])), T(v_add(crowd, [10, 0, 0])),
                 fov or const(84), "Reverse from the lip of the stage: the crowd, wide, the light rig raking over them")
        elif name == "insert_hands":
            a0 = v_add(djp, v_mul(fwd, 1.4), v_mul(right, 0.35 * side), [0, 0, 1.8])
            shot(t0, t1, name, "kit", lin(a0, v_add(a0, v_mul(right, -0.2 * side))), const(v_add(deck, [0, 0, 0.1])), const(47),
                 "Insert: his hands on the platters and the mixer from just over the booth, one highlight on the jog wheel", focus="dj")
        elif name == "face_close":
            a0 = v_add(djp, v_mul(fwd, 2.3), v_mul(right, 0.4 * side), [0, 0, 1.7])
            shot(t0, t1, name, "kit", lin(a0, v_add(a0, v_mul(fwd, -0.3))), T(H), fov or lin(29, 24),
                 "Close-up on the DJ's face, a slow push", focus="dj")
        elif name == "overhead":
            y0 = rnd.uniform(0, 90)
            shot(t0, t1, name, "kit", const(v_add(djp, [0, 0, 13])), None, const(63),
                 "God's-eye: straight down on the DJ booth from 13 m, rotating slowly", rot=lambda w, ms: [-90, y0 + 25 * w],
                 focus="dj")
        elif name == "push_in":
            shot(t0, t1, name, "kit", lin(v_add(djp, v_mul(fwd, 9), [0, 0, 1.2]), v_add(djp, v_mul(fwd, 4), [0, 0, 1.6])),
                 const(H), const(47), "Dolly push-in from the deck to a tight shot of the DJ, steady and unhurried",
                 focus="dj")
        elif name == "fan_suite":
            shot(t0, t1, name, "venue", const(v_add(spot, v_mul(fwd_v, 1.9), v_mul(side_v, 0.3), [0, 0, 1.5])),
                 const({"actor": "fan", "dz": 1.55}), const(47),
                 "Cutaway: the fan on his suite balcony losing it, the bowl behind him", focus="fan")
        elif name == "fan_suite_ots":
            shot(t0, t1, name, "venue", const(v_add(spot, v_mul(fwd_v, -1.3), v_mul(side_v, 0.45), [0, 0, 1.75])),
                 const({"actor": "dj", "dz": 1.4}), const(24), "Over the fan's shoulder from the suite to the stage",
                 focus="dj")

    last = None
    first_cov = bar(23)
    for si, s in enumerate(songs):
        bar_ms = 240000.0 / s["bpm"]
        dbs = s["downbeats"]

        def snap(ms):
            return min(dbs, key=lambda d: abs(d - ms)) if dbs else ms
        for sec in s["sections"]:
            lab = sec["label"]
            t0 = max(sec["t0"], first_cov) if si == 0 else sec["t0"]
            t1 = sec["t1"]
            if si == len(songs) - 1 and sec is s["sections"][-1]:
                t1 = end_ms
            elif sec is s["sections"][-1] and si + 1 < len(songs):
                t1 = songs[si + 1]["offsetMs"]  # the gap between songs stays on this song's last shot
            if t1 - t0 < bar_ms * 0.9:
                if shots and t0 < t1:
                    shots[-1]["t1"] = round(t1)
                    shots[-1]["keys"][-1]["ms"] = round(t1)
                continue
            n = BARS.get(lab, 4)
            ms = t0
            k = 0
            while ms < t1 - bar_ms * 0.5:
                nb = n
                if lab == "chorus" and k == 2:
                    nb = 1  # the fan cutaway: one bar
                e = snap(ms + nb * bar_ms)
                if e <= ms + bar_ms * 0.5:
                    e = ms + nb * bar_ms
                if e > t1 - bar_ms * 0.5:
                    e = t1
                if lab == "chorus" and k == 0:
                    name, opts = rnd.choice(("pit_low", "foh_long", "deck_low")), {"crash": True}
                elif lab == "chorus" and k == 2:
                    name, opts = rnd.choice(("fan_suite", "fan_suite_ots")), {}
                elif lab == "prechorus" and e >= t1 - 1:
                    name, opts = "push_in", {}
                elif lab == "breakdown":
                    name, opts = POOL["breakdown"][k % 2], {}
                elif lab == "intro" and si > 0 and k == 0:
                    name, opts = "steadicam_arc", {"whip": True}
                else:
                    pool = [x for x in POOL.get(lab, POOL["verse"]) if x != last] or ["foh_long"]
                    name, opts = rnd.choice(pool), {}
                rig(name, ms, e, opts)
                last = name
                ms = e
                k += 1

    # sanity: contiguous cover
    shots.sort(key=lambda x: x["t0"])
    for x, y in zip(shots, shots[1:]):
        if abs(x["t1"] - y["t0"]) > 1:
            raise SystemExit(f"gap/overlap in the cut at {x['t1']} -> {y['t0']}")
    cut = {"schema": "stageverse-video-cut.v1", "title": V["title"], "fps": V.get("fps", 30), "endMs": round(end_ms),
           "resolution": V.get("resolution", [1920, 1080]),
           "songs": [{k_: s[k_] for k_ in ("title", "audio", "plan", "offsetMs", "durMs", "bpm")} for s in songs],
           "fan": {"person": V["fan"]["person"], "texture": V["fan"]["texture"], "mesh": V["fan"].get("mesh"),
                   "clips": V["fan"].get("clips"), "frame": "venue",
                   "keys": [[round(t_), *[round(c, 3) for c in p]] for t_, p in fan_keys],
                   "face": [[round(t_), round(d[0], 4), round(d[1], 4)] for t_, d in fan_face],
                   "anim": [[round(a_), round(b_), c, round(r, 4)] for a_, b_, c, r in sorted(fan_anim) if b_ > a_]},
           "dj": {"label": dj["actor"], "spans": dj_spans},
           "hide": V.get("hide", []), "shots": shots}
    out.write_text(json.dumps(cut, indent=1) + "\n")
    # the shot list for people
    lines = [f"# {V['title']}: shot list", "", f"{len(shots)} shots, {end_ms / 1000:.0f} s, cut on the bar.", "",
             "| # | time | rig | shot |", "|---|---|---|---|"]
    for i, x in enumerate(shots, 1):
        lines.append(f"| {i} | {int(x['t0'] // 60000)}:{(x['t0'] / 1000) % 60:04.1f} | {x['rig']} | {x['note']} |")
    out.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print(f"{len(shots)} shots, {end_ms / 1000:.1f} s -> {out}")


if __name__ == "__main__":
    main()
