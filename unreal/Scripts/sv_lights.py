"""Show lighting: the lighting script that locks the whole rig to the music.

The lighting designer's job, done from the choreography plans. Every section of every song in the setlist already
names its energy and its lighting moments in words ("blackout on the last beat", "strip to one white spot", "lasers
full", "LED skyline drops to a dim glow"). This module turns that into a cue list, the way a show is programmed on a
lighting desk:
  - a base look per section (intro, verse, pre-chorus, chorus, drop, dance break, bridge, breakdown, outro), scaled by
    the section's energy and coloured by the song's palette (the stage kit's acts: Dawn / City / Long Walk / Skyline);
  - the plan's own cue words on top (blackout, one white spot, everything on, lasers, strobes, runway chase, B-stage
    ring, LED black / dim / full, warm wash, red accent, follow spot picks her up on bar N ...);
  - hits: blinders on the first downbeat of every big chorus and drop, a strobe build over the last two bars of every
    pre-chorus, blackout on the last beat, house lights back up after the last song.
It writes the cue list as a readable lighting script (Markdown) and keys it into the show's Level Sequence:
  - MPC_ShowLights (a Material Parameter Collection) holds the beat clock and every group's level, beam, movement,
    strobe, chase and colour. The fixture, beam and LED materials read it, so the lenses, beams, pan sweeps, strobes
    and every LED face in the building run off the song's own beat;
  - the real lights (follow spots, deck keys, skyline beams, house lights) get intensity tracks.

Pure Python down to `bind()`, so the cue list can be built and checked without Unreal.
"""
import json
import math
import os

MPC_PATH = "/Game/Production/Lights/MPC_ShowLights"
FADE_MS = 600          # default cross-fade between looks
ICE = (0.66, 0.91, 1.0)
RED = (1.0, 0.12, 0.18)
PAPER = (0.95, 0.93, 0.91)
WARM = (1.0, 0.86, 0.68)
AMBER = (1.0, 0.55, 0.22)
WHITE = (1.0, 1.0, 1.0)
# song job -> (primary, secondary) colour, after the stage kit's acts
PALETTE = {"opener": (ICE, PAPER), "runway": (PAPER, ICE), "dance_break": (RED, ICE), "closer": (PAPER, RED)}
# which groups take the primary / secondary colour; the rest keep their own
PRIMARY = {"col_beams", "col_key", "floor_spots", "floor_washes", "runway_beams", "bstage_beams"}
SECONDARY = {"col_spots", "edge_beams", "lasers"}
REAL = {"follow": "follow", "key_front": "key", "col_key": "skyline"}   # groups whose real lights get tracks


def _lvl(lens=0.0, beam=0.0, sweep=0.0, strobe=0.0, chase=0.0):
    return {"lens": lens, "beam": beam, "sweep": sweep, "strobe": strobe, "chase": chase}


def base_look(label, energy, at_bstage):
    """Group levels (0..1 of the group's full level; sweep 1 = the group's full swing) for a section."""
    e = max(0.05, min(1.0, energy))
    L = {}
    label = label.lower()
    if label in ("intro",) and e < 0.35:
        L["key_front"] = _lvl(0.25)
        L["follow"] = _lvl(1.0, 1.0)
        L["col_key"] = _lvl(0.4)
        led = (2, 0.35)
    elif label in ("verse",):
        L.update(key_front=_lvl(1.0, 1.0), follow=_lvl(1.0, 1.0), side_spots=_lvl(0.6, 0.6),
                 floor_washes=_lvl(0.5, 0.5), col_spots=_lvl(0.3, 0.4, 0.3), col_beams=_lvl(0.5, 0.35 * e + 0.15, 0.4),
                 col_key=_lvl(0.6))
        led = (2, 0.7)
    elif label in ("prechorus", "pre", "build"):
        L.update(key_front=_lvl(1.0, 1.0), follow=_lvl(1.0, 1.0), side_spots=_lvl(0.7, 0.7), floor_washes=_lvl(0.7, 0.7),
                 floor_spots=_lvl(0.6, 0.6, 0.6), edge_beams=_lvl(0.9, 0.8, 1.0), runway_beams=_lvl(0.6, 0.6, 0.6),
                 col_spots=_lvl(0.5, 0.5, 0.6), col_beams=_lvl(0.8, 0.7, 0.8), col_key=_lvl(0.8))
        led = (1, 0.85)
    elif label in ("chorus", "hook", "drop", "dance_break", "break", "solo"):
        big = label in ("drop", "dance_break", "break", "solo")
        L.update(key_front=_lvl(1.0, 1.0), follow=_lvl(1.0, 1.0), side_spots=_lvl(0.8, 0.8), floor_washes=_lvl(1.0, 1.0),
                 floor_spots=_lvl(1.0, 1.0, 1.0), edge_beams=_lvl(1.0, 1.0, 1.0), runway_beams=_lvl(1.0, 1.0, 1.0),
                 bstage_beams=_lvl(1.0, 1.0, 1.0), col_spots=_lvl(1.0, 1.0, 1.0), col_beams=_lvl(1.0, 1.0, 1.4 if big else 1.0),
                 col_key=_lvl(1.0), strobes=_lvl(1.0, 0, 0, 1.0 if big else 0.5), blinders=_lvl(0.15))
        if e >= 0.6:
            L["lasers"] = _lvl(1.0, 1.0, 1.4 if big else 1.0)
        led = (3 if big else -1, 1.0)
    elif label in ("bridge", "breakdown"):
        L.update(key_front=_lvl(0.5, 0.5), follow=_lvl(1.0, 1.0), side_spots=_lvl(0.8, 0.8), floor_washes=_lvl(0.7, 0.7),
                 col_beams=_lvl(0.5, 0.4, 0.3), col_key=_lvl(0.5))
        led = (2, 0.5)
    elif label == "outro":
        L.update(key_front=_lvl(0.6, 0.6), follow=_lvl(1.0, 1.0), floor_washes=_lvl(0.4, 0.4), col_key=_lvl(0.5))
        led = (2, 0.5)
    else:  # anything else: a verse-sized look
        L.update(key_front=_lvl(1.0, 1.0), follow=_lvl(1.0, 1.0), floor_washes=_lvl(0.6, 0.6), col_beams=_lvl(0.6, 0.5, 0.6))
        led = (2, 0.7)
    if not at_bstage:
        L.pop("bstage_beams", None)
    # energy scales the effect groups (never the key, follow spots or the house)
    for g, v in L.items():
        if g not in ("key_front", "follow", "side_spots"):
            v["lens"] *= 0.55 + 0.45 * e
            v["beam"] *= 0.55 + 0.45 * e
    L["aisle"] = _lvl(0.35)
    return L, {"led_look": led[0], "led_bright": led[1]}


def apply_words(L, led, words):
    """The plan's own lighting words on top of the base look. Returns timed events found in the words."""
    w = words.lower()
    ev = []
    if "everything on" in w or "all lights on" in w or "full rig" in w:
        for g in ("col_beams", "col_spots", "floor_spots", "floor_washes", "edge_beams", "runway_beams", "side_spots"):
            L.setdefault(g, _lvl(1.0, 1.0, 1.0))
            L[g]["lens"] = max(L[g]["lens"], 1.0)
            L[g]["beam"] = max(L[g]["beam"], 1.0)
        L["col_key"] = _lvl(1.0)
    if "one white spot" in w or "single follow spot" in w or "follow spot only" in w or "strip to" in w:
        for g in list(L):
            if g not in ("follow", "aisle"):
                L[g] = _lvl(0.15 if g == "key_front" else 0.0)
        L["follow"] = _lvl(1.0, 1.0)
    if "backlight only" in w:
        for g in list(L):
            if g not in ("aisle",):
                L[g] = _lvl(0.0)
        L["floor_washes"] = _lvl(0.6, 0.6)
        L["col_key"] = _lvl(0.6)
    if "no follow spot until bar" in w:
        try:
            bar = int(w.split("no follow spot until bar")[1].split()[0].strip(";,."))
            ev.append(("follow_on_bar", bar))
        except (ValueError, IndexError):
            pass
        L["follow"] = _lvl(0.0)
    if "picks her up" in w or "picks him up" in w or "follow spot on" in w:
        L["follow"] = _lvl(1.0, 1.0)
    if "no lasers" in w:  # the artist keeps the lasers for other songs
        L["lasers"] = _lvl(0.0)
    elif "laser" in w:
        L["lasers"] = _lvl(1.0, 1.0, 1.4 if "full" in w else 1.0)
    if "strobe" in w:
        L["strobes"] = _lvl(1.0, 0, 0, 1.0)
    if "runway edge" in w and "chase" in w:
        L["runway_beams"] = _lvl(1.0, 1.0, 0.3, 0.0, 1.0 if "toward the b-stage" in w else -1.0)
    if "b-stage ring" in w:
        L["bstage_beams"] = _lvl(1.0, 1.0, 0.5)
    if "floor beams fan" in w:
        L["floor_spots"] = _lvl(1.0, 1.0, 1.0)
        L["edge_beams"] = _lvl(1.0, 1.0, 1.0)
    if "tunnel" in w:
        for g in ("col_beams", "col_spots", "floor_spots", "edge_beams"):
            L.pop(g, None)
        L["runway_beams"] = _lvl(1.0, 1.0, 0.1)
    if "beams open over the crowd" in w:
        L["col_spots"] = _lvl(1.0, 1.0, 1.0)
        L["edge_beams"] = _lvl(1.0, 1.0, 1.0)
    if "warm wash" in w:
        L["floor_washes"] = _lvl(1.0, 1.0)
        L["_warm"] = True
    if "red accent" in w or "riot red" in w:
        L["_accent_red"] = True
    for ph in w.split(";"):                  # LED words, phrase by phrase ("blackout" elsewhere is not "LED black")
        if "led" not in ph:
            continue
        if "fades up" in ph or "draws on" in ph or "light one by one" in ph:
            led["led_bright"], led["fade_section"] = 0.8, True
        elif "black" in ph:
            led["led_bright"] = 0.0
        elif "dim" in ph or "thin ring" in ph:
            led["led_bright"] = 0.3
        elif "full" in ph:
            led["led_bright"] = 1.0
    if "blackout on the last" in w:
        ev.append(("blackout_end", None))
    if "house lights" in w:
        ev.append(("house_after_end", 3000))
    for k in ("hit on bar", "on the bar-", "rig opens on the bar-"):
        if k in w:
            try:
                bar = int(w.split(k)[1].split()[0].split("-")[0].strip(";,."))
                ev.append(("hit_bar", bar))
            except (ValueError, IndexError):
                pass
    return ev


def cue_list(manifest, songs):
    """songs: [(plan, offset_ms)]. Returns (cues, hits, beat_keys, end_ms) where a cue sets the whole look."""
    groups = manifest["groups"]
    cues, hits, beat_keys = [], [], []
    beat0 = 0.0
    n = 0
    for si, (plan, off) in enumerate(songs):
        job = plan.get("showJob", "opener")
        prim, sec = PALETTE.get(job, (ICE, PAPER))
        bpm = float(plan["bpm"])
        beat_ms = 60000.0 / bpm
        song_end = plan["sections"][-1]["endMs"]
        # beat clock: starts each song on a fresh 32-beat block so the LED looks change with the song
        beat0 = math.ceil(beat0 / 32.0) * 32.0
        nb = int(song_end / beat_ms) + 1
        for b in range(nb + 1):
            beat_keys.append((off + b * beat_ms, beat0 + b))
        beat0 += nb
        at_b = job in ("runway", "dance_break")
        for s in plan["sections"]:
            label, energy = s["label"], float(s.get("energy", 0.5))
            words = "; ".join(s.get("cues", []))
            L, led = base_look(label, energy, at_b or "b-stage" in words.lower())
            ev = apply_words(L, led, words)
            colour = {}
            for g in groups:
                if g in PRIMARY:
                    colour[g] = prim
                elif g in SECONDARY:
                    colour[g] = sec if not L.get("_accent_red") else RED
                else:
                    colour[g] = tuple(groups[g]["color"])
            if L.pop("_warm", False):
                colour["floor_washes"] = WARM
            L.pop("_accent_red", None)
            if job == "closer" and label == "chorus" and energy >= 1.0:   # Skyline: full white, red on the last hit
                for g in PRIMARY:
                    colour[g] = PAPER
            n += 1
            t0 = off + s["startMs"]
            first = si == 0 and s is plan["sections"][0]
            cues.append({"n": n, "ms": t0, "end_ms": off + s["endMs"], "fade": 0 if first else (150 if energy >= 0.8 else FADE_MS), "song": plan["song"],
                         "section": label, "energy": energy, "words": words, "levels": L, "led": led, "colour": colour,
                         "bpm": bpm})
            big = label in ("chorus", "drop", "dance_break") and energy >= 0.8
            if big:
                hits.append({"ms": t0, "kind": "blinders", "beat_ms": beat_ms, "song": plan["song"], "section": label})
            if label in ("prechorus", "pre", "build"):
                hits.append({"ms": max(t0, off + s["endMs"] - 8 * beat_ms), "end": off + s["endMs"], "kind": "strobe_build",
                             "beat_ms": beat_ms, "song": plan["song"], "section": label})
            for kind, val in ev:
                if kind == "hit_bar":
                    t = off + (val - 1) * 4 * beat_ms
                    if off + s["startMs"] - 8 * beat_ms <= t <= off + s["endMs"]:
                        hits.append({"ms": max(t, t0), "kind": "blinders", "beat_ms": beat_ms, "song": plan["song"],
                                     "section": label})
                elif kind == "follow_on_bar":
                    hits.append({"ms": off + (val - 1) * 4 * beat_ms, "kind": "follow_on", "beat_ms": beat_ms,
                                 "song": plan["song"], "section": label})
                elif kind == "blackout_end":
                    hits.append({"ms": off + s["endMs"] - beat_ms * 0.25, "kind": "blackout", "beat_ms": beat_ms,
                                 "song": plan["song"], "section": label})
                elif kind == "house_after_end":
                    hits.append({"ms": off + s["endMs"] + val, "kind": "house_up", "beat_ms": beat_ms,
                                 "song": plan["song"], "section": label})
        # every song ends in a blackout (the gap between songs)
        if not any(h["kind"] == "blackout" and h["song"] == plan["song"] for h in hits):
            hits.append({"ms": off + song_end - 100, "kind": "blackout", "beat_ms": beat_ms, "song": plan["song"],
                         "section": plan["sections"][-1]["label"]})
    end_ms = songs[-1][1] + songs[-1][0]["sections"][-1]["endMs"]
    if not any(h["kind"] == "house_up" for h in hits):
        hits.append({"ms": end_ms + 3000, "kind": "house_up", "beat_ms": 500, "song": "", "section": "after the show"})
    seen, uniq = set(), []
    for h in sorted(hits, key=lambda h: h["ms"]):     # the plan's words and the section rules can call the same hit
        key = (h["kind"], round(h["ms"]))
        if key not in seen:
            seen.add(key)
            uniq.append(h)
    return cues, uniq, beat_keys, end_ms


# ---------------- keyframes ----------------
SNAP_MS = 34   # one frame at 30 fps: a snap holds the old value until the frame before the cue


def _hold(ks, ms, prev, fade):
    """Hold the old value up to the cue (sequencer curves would otherwise ramp from the last key to the new one)."""
    at = ms if fade > 0 else ms - SNAP_MS
    if at > ks[-1][0] + 1:
        ks.append((at, prev))


class Timeline:
    """Per-parameter keys with hold-then-fade semantics."""

    def __init__(self):
        self.k = {}

    def cur(self, p, default):
        ks = self.k.get(p)
        return ks[-1][1] if ks else default

    def set(self, p, ms, v, fade, default):
        ks = self.k.setdefault(p, [(0.0, default)])
        prev = self.cur(p, default)
        _hold(ks, ms, prev, fade)
        ks.append((ms + max(fade, 0), v))

    def at(self, p, ms, default):
        """The value at a time (keys so far, linear between them): hits go on after the cues are laid."""
        ks = sorted(self.k.get(p, []), key=lambda kv: kv[0])
        if not ks:
            return default
        prev = ks[0]
        for t, v in ks:
            if t > ms:
                if t == prev[0]:
                    return v
                f = (ms - prev[0]) / (t - prev[0])
                pv = prev[1]
                if isinstance(v, tuple):
                    return tuple(a + (b - a) * f for a, b in zip(pv, v))
                return pv + (v - pv) * f
            prev = (t, v)
        return prev[1]

    def pulse(self, p, ms, peak, hold_ms, default):
        prev = self.at(p, ms, default)
        ks = self.k.setdefault(p, [(0.0, default)])
        ks += [(ms, prev), (ms + 40, peak), (ms + hold_ms, prev)]


def group_vectors(g, cfg, lv):
    """(A, B) MPC vectors for a group: A = lens, beam, sweep (deg), strobe (flashes per beat); B = chase, 0, 0, 0."""
    return ((cfg["lens"] * lv["lens"], cfg["beam"] * lv["beam"], cfg["sweep"] * lv["sweep"] if cfg["sweep"] else 12.0 * lv["sweep"],
             lv["strobe"] if lv["strobe"] else cfg.get("strobe", 0.0) * (1 if lv["lens"] > 0 else 0)),
            (lv["chase"], 0.0, 0.0, 0.0))


CROWD_WALKIN = 0.15   # the crowd before the show: standing, chatting, swaying
CROWD_PARAMS = ("LedLook", "LedBright", "CrowdEnergy", "CrowdHit", "ReelOn")  # scalar MPC tracks the show keys besides Beat


def crowd_level(c):
    """How hard the crowd goes in a section (0 calm .. 1 peak): the section's energy, a lift on the big sections,
    and a roar when a song starts."""
    e = float(c.get("energy", 0.5))
    lvl = 0.15 + 0.85 * e
    if c.get("section") in ("chorus", "drop", "dance_break"):
        lvl += 0.1
    if c.get("section") == "intro":
        lvl = max(lvl, 0.55)
    return round(min(1.0, lvl), 3)


def keyframes(manifest, cues, hits, beat_keys, end_ms):
    """-> (scalars {name: [(ms, v)]}, vectors {name: [(ms, (r,g,b,a))]}, reals {kind: [(ms, level 0..1)]})"""
    groups = manifest["groups"]
    T = Timeline()
    off = _lvl()
    defaults = {}
    for g, cfg in groups.items():
        a, b = group_vectors(g, cfg, off)
        defaults[f"{g}_A"], defaults[f"{g}_B"], defaults[f"{g}_C"] = a, b, tuple(cfg["color"]) + (1.0,)
    reals = {"follow": [(0.0, 0.0)], "key": [(0.0, 0.0)], "skyline": [(0.0, 0.0)], "house": [(0.0, 0.0)]}

    def real_set(kind, ms, v, fade):
        ks = reals[kind]
        _hold(ks, ms, ks[-1][1], fade)
        ks.append((ms + fade, v))

    # cues and hits in time order, so every hold and fade starts from the value that is really up at that moment
    events = sorted([(c["ms"], 0, c) for c in cues] + [(h["ms"], 1, h) for h in hits], key=lambda e: (e[0], e[1]))
    state = {}
    for _, is_hit, c in events:
        if is_hit:
            _hit(T, groups, defaults, off, real_set, c)
            continue
        for g, cfg in groups.items():
            lv = c["levels"].get(g, off)
            a, b = group_vectors(g, cfg, lv)
            T.set(f"{g}_A", c["ms"], a, c["fade"], defaults[f"{g}_A"])
            T.set(f"{g}_B", c["ms"], b, c["fade"], defaults[f"{g}_B"])
            T.set(f"{g}_C", c["ms"], tuple(c["colour"][g]) + (1.0,), c["fade"], defaults[f"{g}_C"])
            state[g] = lv
        T.set("LedLook", c["ms"], float(c["led"]["led_look"]), 0, -1.0)
        led_fade = (c["end_ms"] - c["ms"]) * 0.9 if c["led"].get("fade_section") else c["fade"]
        T.set("LedBright", c["ms"], float(c["led"]["led_bright"]), led_fade, 0.6)
        for g, kind in REAL.items():
            real_set(kind, c["ms"], min(1.0, c["levels"].get(g, off)["lens"]), c["fade"])
        T.set("CrowdEnergy", c["ms"], crowd_level(c), max(c["fade"], 400), CROWD_WALKIN)
    for kind in reals:
        reals[kind].sort(key=lambda kv: kv[0])
    scal = {"Beat": beat_keys, "FreeRun": [(0.0, 0.0)]}
    vec = {}
    for p, ks in T.k.items():
        ks.sort(key=lambda kv: kv[0])
        if p in CROWD_PARAMS:
            scal[p] = ks
        else:
            vec[p] = [(ms, tuple(v) + (0.0,) * (4 - len(v))) for ms, v in ks]
    return scal, vec, reals


def _hit(T, groups, defaults, off, real_set, h):
    """One-off moments on top of the cues: blinder hits, strobe builds, follow-spot pickups, blackouts, house up."""
    if h["kind"] == "blinders":
        cfg = groups["blinders"]
        a = defaults["blinders_A"]
        T.pulse("blinders_A", h["ms"], (cfg["lens"] * 6.0, 0.0, 0.0, 0.0), h["beat_ms"] * 1.5, a)
        T.pulse("CrowdHit", h["ms"], 1.0, h["beat_ms"] * 4, 0.0)       # the crowd jumps on the hit
    elif h["kind"] == "strobe_build":
        prev = T.cur("strobes_A", defaults["strobes_A"])
        ks = T.k.setdefault("strobes_A", [(0.0, prev)])
        span, lens = h["end"] - h["ms"], groups["strobes"]["lens"]
        mid, q3 = h["ms"] + span * 0.5, h["ms"] + span * 0.75
        # stepped: once a beat for a bar, twice a beat, then four times a beat into the downbeat
        ks += [(h["ms"], prev), (h["ms"] + 40, (lens, 0, 0, 1.0)), (mid - SNAP_MS, (lens, 0, 0, 1.0)),
               (mid, (lens, 0, 0, 2.0)), (q3 - SNAP_MS, (lens, 0, 0, 2.0)), (q3, (lens, 0, 0, 4.0)),
               (h["end"] - 40, (lens, 0, 0, 4.0)), (h["end"], prev)]
    elif h["kind"] == "follow_on":
        real_set("follow", h["ms"], 1.0, 300)
        T.set("follow_A", h["ms"], group_vectors("follow", groups["follow"], _lvl(1.0, 1.0))[0], 300,
              defaults["follow_A"])
    elif h["kind"] == "blackout":
        for g, cfg in groups.items():
            if g == "aisle":
                continue
            T.set(f"{g}_A", h["ms"], group_vectors(g, cfg, off)[0], 0, defaults[f"{g}_A"])
        T.set("LedBright", h["ms"], 0.0, 0, 0.6)
        for kind in ("follow", "key", "skyline"):
            real_set(kind, h["ms"], 0.0, 0)
        T.set("CrowdEnergy", h["ms"], 1.0, 300, CROWD_WALKIN)              # the song ends: the house roars
    elif h["kind"] == "house_up":
        real_set("house", h["ms"], 1.0, 4000)
        T.set("aisle_A", h["ms"], group_vectors("aisle", groups["aisle"], _lvl(1.0))[0], 4000, defaults["aisle_A"])
        T.set("LedBright", h["ms"], 0.6, 4000, 0.6)
        T.set("LedLook", h["ms"], -1.0, 0, -1.0)
        T.set("CrowdEnergy", h["ms"], 0.45, 6000, CROWD_WALKIN)             # applause tails off as the lights come up


def walk_in_defaults(manifest):
    """MPC defaults: the walk-in look (what the editor shows when no show is playing). Beat runs free at 120 BPM."""
    groups = manifest["groups"]
    look = {"col_beams": _lvl(0.6, 0.35, 0.5), "col_key": _lvl(0.6), "floor_washes": _lvl(0.4, 0.3),
            "aisle": _lvl(1.0), "blinders": _lvl(0.15), "lasers": _lvl(0.0)}
    vec = {}
    for g, cfg in groups.items():
        a, b = group_vectors(g, cfg, look.get(g, _lvl()))
        vec[f"{g}_A"], vec[f"{g}_B"], vec[f"{g}_C"] = a, b, tuple(cfg["color"]) + (1.0,)
    scal = {"Beat": 0.0, "BPM": 120.0, "FreeRun": 1.0, "LedLook": -1.0, "LedBright": 0.6,
            "CrowdEnergy": CROWD_WALKIN, "CrowdHit": 0.0, "ReelOn": 0.0}
    return scal, vec


# ---------------- the lighting script ----------------
def describe(c):
    L = c["levels"]
    on = [g for g, v in L.items() if v["lens"] > 0.05 and g not in ("aisle",)]
    names = {"col_beams": "column-top beams", "col_key": "skyline beams", "col_spots": "column-top spots",
             "floor_spots": "upstage floor spots", "floor_washes": "upstage washes", "edge_beams": "downstage edge beams",
             "runway_beams": "runway beams", "bstage_beams": "B-stage ring", "side_spots": "side light",
             "key_front": "key light", "follow": "follow spots", "blinders": "blinders", "strobes": "strobes",
             "lasers": "lasers"}
    moving = [names[g] for g in on if L[g]["sweep"] > 0.05 and g in names]
    txt = ", ".join(names.get(g, g) for g in on) or "dark"
    if moving:
        txt += f". Moving: {', '.join(moving)}"
    if any(v.get("chase") for v in L.values()):
        txt += ". Runway chase"
    led = c["led"]
    look = {-1: "auto looks", 0: "chevrons", 1: "comet chase", 2: "wave lines", 3: "sparkle"}.get(int(led["led_look"]), "")
    txt += f". LED {'fades up to ' if led.get('fade_section') else ''}{int(led['led_bright'] * 100)}% {look}"
    return txt


def write_script(cues, hits, path, title):
    def tc(ms):
        s = ms / 1000.0
        return f"{int(s // 60)}:{s % 60:05.2f}"
    out = [f"# {title}: lighting script", "",
           "Generated from the choreography plans by unreal/Scripts/sv_lights.py. Times are show time from the first "
           "downbeat. Each cue is a whole look; hits are one-off moments on top.", ""]
    song = None
    rows = sorted([("cue", c["ms"], c) for c in cues] + [("hit", h["ms"], h) for h in hits], key=lambda r: (r[1], r[0] == "hit"))
    for kind, ms, x in rows:
        s = x.get("song") or song
        if s != song and s:
            song = s
            out += ["", f"## {song}", "", "| Cue | Time | Section | Look | Plan's words |", "|---|---|---|---|---|"]
        if kind == "cue":
            fade = "snap" if x["fade"] <= 150 else f"{x['fade'] / 1000:.1f}s fade"
            out.append(f"| {x['n']} | {tc(ms)} | {x['section']} ({fade}) | {describe(x)} | {x['words']} |")
        else:
            what = {"blinders": "Blinder hit on the downbeat", "strobe_build": "Strobe build to the downbeat (1, then 2, then 4 a beat)",
                    "follow_on": "Follow spots pick her up", "blackout": "Blackout",
                    "house_up": "House lights up (4 s)"}[x["kind"]]
            out.append(f"| hit | {tc(ms)} | {x['section']} | {what} | |")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write("\n".join(out) + "\n")


def songs_from_setlist(setlist_path):
    sl = json.load(open(setlist_path))
    base = os.path.dirname(os.path.abspath(setlist_path))
    gap = sl.get("gapMs", 3000)
    out, t = [], 0
    for s in sl["songs"]:
        p = json.load(open(os.path.join(base, s["plan"])))
        out.append((p, t))
        t += p["sections"][-1]["endMs"] + gap
    return out, sl.get("name", "Show")


# ---------------- Unreal ----------------
def _unreal():
    import unreal
    return unreal


def ensure_mpc(manifest, log=print):
    """Create or update MPC_ShowLights. Existing parameters keep their ids so materials that read them stay linked."""
    unreal = _unreal()
    scal, vec = walk_in_defaults(manifest)
    folder, name = MPC_PATH.rsplit("/", 1)
    if unreal.EditorAssetLibrary.does_asset_exist(MPC_PATH):
        mpc = unreal.EditorAssetLibrary.load_asset(MPC_PATH)
    else:
        mpc = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, folder, unreal.MaterialParameterCollection,
                                                                      unreal.MaterialParameterCollectionFactoryNew())
    old_s = {str(p.get_editor_property("parameter_name")): p for p in (mpc.get_editor_property("scalar_parameters") or [])}
    old_v = {str(p.get_editor_property("parameter_name")): p for p in (mpc.get_editor_property("vector_parameters") or [])}
    S, V = [], []
    for k, v in scal.items():
        p = old_s.get(k) or unreal.CollectionScalarParameter()
        p.set_editor_property("parameter_name", k)
        p.set_editor_property("default_value", float(v))
        S.append(p)
    for k, v in vec.items():
        p = old_v.get(k) or unreal.CollectionVectorParameter()
        p.set_editor_property("parameter_name", k)
        p.set_editor_property("default_value", unreal.LinearColor(*[float(x) for x in v]))
        V.append(p)
    # a parameter another build added (the LED reels' ReelOn, say) stays, with its id: materials already read it
    S += [p for k, p in old_s.items() if k not in scal]
    V += [p for k, p in old_v.items() if k not in vec]
    mpc.set_editor_property("scalar_parameters", S)
    mpc.set_editor_property("vector_parameters", V)
    unreal.EditorAssetLibrary.save_loaded_asset(mpc)
    log(f"MPC_ShowLights: {len(S)} scalars, {len(V)} vectors")
    return mpc


def find_real_lights(actors):
    """The real lights in a level, by label: {"follow"|"key"|"skyline"|"house": [(actor, full intensity)]}. Their
    intensity as built is "full"; the show keys them as a fraction of it."""
    unreal = _unreal()
    real = {"follow": [], "key": [], "skyline": [], "house": []}
    prefixes = (("Light_follow", "follow"), ("Light_key_front", "key"), ("Light_col_key", "skyline"),
                ("Prod_HouseLight_", "house"))
    for x in actors:
        lab = x.get_actor_label()
        kind = next((k for p, k in prefixes if lab.startswith(p)), None)
        if kind and isinstance(x, unreal.SpotLight):
            c = x.get_editor_property("spot_light_component")
            real[kind].append((x, float(c.get_editor_property("intensity"))))
    return real


def manifest_for(repo, stage_kit):
    p = os.path.join(repo, "unreal/SourceArt/Production", stage_kit, "lights_manifest.json")
    return json.load(open(p)) if os.path.exists(p) else None


def _frame(unreal, ms, fps):
    return unreal.FrameNumber(int(round(ms / 1000.0 * fps)))


def _dedupe(ks, fps):
    """One key per frame (the last one wins), so snaps and pulses never stack two keys on a frame."""
    out = {}
    for ms, v in ks:
        out[int(round(ms / 1000.0 * fps))] = v
    return sorted(out.items())


def reel_keys(songs, fade_ms=400.0):
    """ReelOn: 1 while a song with an LED reel plays (plan "ledReel", set by sv_media.py), 0 between songs and on songs
    without one. Fades in and out over a beat or so; blackout cues still take the screens down via LedBright."""
    ks = [(0.0, 0.0)]
    for plan, off in songs:
        if not plan.get("ledReel"):
            continue
        end = off + plan["sections"][-1]["endMs"]
        ks += [(off, 0.0), (off + fade_ms, 1.0), (end - fade_ms, 1.0), (end, 0.0)]
    return ks if len(ks) > 1 else []


def bind(seq, manifest, songs, fps, real_actors, log=print, script_path=None, title="Show", extra_scalars=None):
    """Key the lighting into a show sequence. real_actors: {"follow"|"key"|"skyline"|"house": [(actor, full_cd)]}."""
    unreal = _unreal()
    mpc = unreal.EditorAssetLibrary.load_asset(MPC_PATH)
    if not mpc:
        log("no MPC_ShowLights: run build_production.py --steps lights first")
        return 0
    cues, hits, beat_keys, end_ms = cue_list(manifest, songs)
    scal, vec, reals = keyframes(manifest, cues, hits, beat_keys, end_ms)
    reel = reel_keys(songs)
    if reel:
        scal["ReelOn"] = reel
    for k, ks in (extra_scalars or {}).items():  # other show systems on the same clock (sv_sfx: Fx_<group>)
        scal[k] = ks
    if script_path:
        write_script(cues, hits, script_path, title)
    # extend the sequence a little so the house lights come up at the end
    try:
        need = int(round((end_ms + 8000) / 1000.0 * fps))
        if seq.get_playback_end() < need:
            seq.set_playback_end(need)
    except Exception as exc:
        log(f"could not extend the sequence: {exc}")
    end_frame = seq.get_playback_end()
    # remove an earlier lighting track / bindings from this module
    for tr in list((getattr(seq, "get_tracks", None) or getattr(seq, "get_master_tracks"))()):
        if isinstance(tr, unreal.MovieSceneMaterialParameterCollectionTrack):
            getattr(seq, "remove_track", getattr(seq, "remove_master_track", None))(tr)
    # light bindings from an earlier run: the actor binding (named after the actor) and its light-component child
    pfx = ("Light_", "Prod_HouseLight_")
    parents, children = [], []
    for b in list(seq.get_bindings()):
        if str(b.get_display_name()).startswith(pfx):
            parents.append(b)
            continue
        try:
            par = b.get_parent()
            if par and str(par.get_display_name()).startswith(pfx):
                children.append(b)
        except Exception:
            pass
    for b in children + parents:
        try:
            b.remove()
        except Exception as exc:
            log(f"could not remove an old light binding: {exc}")
    add_track = getattr(seq, "add_track", None) or seq.add_master_track
    tr = add_track(unreal.MovieSceneMaterialParameterCollectionTrack)
    tr.set_editor_property("mpc", mpc)
    sec = tr.add_section()
    sec.set_range(0, end_frame)
    # parameter-section keys take raw sequence ticks (tick resolution, 24000/s by default), not display frames
    try:
        tr_rate = seq.get_tick_resolution()
        tps = float(tr_rate.numerator) / max(float(tr_rate.denominator), 1.0)
    except Exception:
        tps = 24000.0
    k = tps / fps

    def tick(f):
        return unreal.FrameNumber(int(round(f * k)))
    n = 0
    for p, ks in scal.items():
        for f, v in _dedupe(ks, fps):
            sec.add_scalar_parameter_key(unreal.Name(p), tick(f), float(v))
            n += 1
    add_col = getattr(sec, "add_color_parameter_key", None) or getattr(sec, "add_vector_parameter_key")
    for p, ks in vec.items():
        for f, v in _dedupe(ks, fps):
            add_col(unreal.Name(p), tick(f), unreal.LinearColor(*[float(x) for x in v]))
            n += 1
    # the real lights: intensity tracks on their light components
    nr = 0
    for kind, lst in real_actors.items():
        ks = _dedupe(reals.get(kind, []), fps)
        for actor, full in lst:
            comp = actor.get_editor_property("spot_light_component")
            try:
                seq.add_possessable(actor)        # the actor first, so the component binding sits under its name
                b = seq.add_possessable(comp)
                t = b.add_track(unreal.MovieSceneFloatTrack)
                t.set_property_name_and_path("Intensity", "Intensity")
            except Exception as exc:
                log(f"{actor.get_actor_label()}: no intensity track ({exc})")
                continue
            s = t.add_section()
            s.set_range(0, end_frame)
            ch = s.get_all_channels()[0]
            for f, v in ks:
                ch.add_key(unreal.FrameNumber(f), float(v) * full)
            nr += 1
    log(f"lighting: {len(cues)} cues, {len(hits)} hits, {n} parameter keys, {nr} real lights keyed")
    return len(cues)


if __name__ == "__main__":  # cloud check: build the cue list and the script without Unreal
    import sys
    repo = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    sl = sys.argv[1] if len(sys.argv) > 1 else os.path.join(repo, "content/choreo/arizona_rae/setlist.json")
    man = json.load(open(os.path.join(repo, "unreal/SourceArt/Production/stadium_horizon/lights_manifest.json")))
    songs, name = songs_from_setlist(sl)
    cues, hits, bk, end = cue_list(man, songs)
    scal, vec, reals = keyframes(man, cues, hits, bk, end)
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(repo, "content/choreo/arizona_rae/lighting_script.md")
    write_script(cues, hits, out, name)
    print(f"{len(cues)} cues, {len(hits)} hits, {sum(len(v) for v in scal.values()) + sum(len(v) for v in vec.values())} keys,"
          f" end {end / 1000:.1f}s -> {out}")
