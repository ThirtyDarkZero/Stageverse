"""Choreograph full routines into Arizona Rae's choreo plans: every dancing section becomes a string of 8-count or
16-count phrases drawn from the whole move library, each played in time with the song.

Before this, a section looped one clip for 20-30 s. Now (tour-choreographer rules):
- Phrases: 2 bars (one 8-count) when the section's energy is high (>= 0.8), else 4 bars; the section's own move
  from the plan opens it. Her signature (Nakyung's Telephone routine, captured in three takes TelephoneA ->
  Telephone -> TelephoneC) opens hooks; in the opener every hook phrase is that routine, straight through and in
  order across the song's choruses, so the hook reads as the song's choreography.
- Move choice: each phrase picks the best unused-lately move for the section (its tags match the section label,
  its energy matches the section energy, the song's styles first), never the same move twice in a row, spreading
  the library across the set. Floor work and big travelling moves go to the dancers only (she is in heels on a
  moving stage).
- Tempo: each move plays at the rate that puts its own beat (moves.json beat_s: the hips' bounce, or for a captured
  class routine its music's beat, with beat0_s the first beat so phrases start on an 8-count) on the song's
  beat (rate kept within 0.8-1.25, halving/doubling as needed), starting on a beat of the clip; a move without a
  clear beat plays at its own speed.
- Dancers: in unison with her on hooks, drops and dance breaks (canon formations offset in build_show.py);
  otherwise a complementary routine of their own (opening on their planned move).
Output: section["performer"]["routine"] and section["dancers"]["routine"]: [{move, clip, startMs, endMs, rate,
offsetS}] (ms from the song start), read by unreal/Scripts/build_show.py. Re-running rewrites them.

    python pipeline/tools/make_routines.py [--plans content/choreo/arizona_rae] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SIGNATURE = "Telephone"
# her signature routine, captured from Nakyung's class in three takes; hooks walk through it in order
SIGNATURE_SEQ = ["TelephoneA", "Telephone", "TelephoneC"]
# song file -> (styles that suit it, first = most; does the hook keep coming back to the signature move; styles
# that never suit it)
SONGS = {
    "digital_halo": (["hip hop", "pop"], True, []),
    "heaven_in_high_heels": (["pop", "latin", "hip hop"], False, []),
    "velvet_electricity": (["hip hop", "edm", "soul"], False, ["belly"]),
    "cathedral_heart": (["pop", "belly", "hype", "soul", "jazz"], False, ["hip hop", "latin", "edm"]),  # an anthem
}
GESTURES = {"point", "hair", "strut", "walk", "walk_slow", "pose", "idle"}  # plan words that are not dance clips
# section label -> tags it wants (first = strongest)
LABEL_TAGS = {
    "intro": ["intro", "slow", "hips", "arms"], "verse": ["verse", "groove", "pocket", "step", "arms"],
    "prechorus": ["prechorus", "body_roll", "step", "arms", "accent"], "chorus": ["chorus", "routine", "big", "hips"],
    "drop": ["drop", "big", "jump", "footwork"], "dance_break": ["dance_break", "footwork", "big", "spin", "floor"],
    "bridge": ["bridge", "arms", "slow", "body_roll"], "breakdown": ["bridge", "slow", "arms", "groove"],
    "outro": ["outro", "crowd_hype", "arms"],
}
HER_NEVER = {"SoulFloorCombo", "SoulFloorSpin"}   # floor work: dancers only (she is in heels)
NOT_PICKED_FOR_HER = {"JoyJump"}                  # big jumps only when the plan asks for one
UNISON = {"chorus", "drop", "dance_break"}


def load_library():
    lib = json.loads((REPO / "content/choreo/moves.json").read_text())["moves"]
    side = REPO / "unreal/SourceArt/Characters/ArizonaRae/Anims/clips.json"
    clips = json.loads(side.read_text()) if side.exists() else {}
    moves = {}
    for name, m in lib.items():
        c = clips.get(m["clip"], {})
        if m["kind"] != "dance" or not c:
            continue
        moves[name] = dict(m, seconds=c.get("seconds", m.get("seconds") or 0), beat_s=c.get("beat_s", m.get("beat_s", 0.0)),
                           beat0_s=c.get("beat0_s", m.get("beat0_s")), travel=c.get("speed_mps", m.get("travel_mps", 0.0)))
    return moves


def rate_for(beat_s: float, song_beat: float) -> float:
    if not beat_s:
        return 1.0
    r = beat_s / song_beat
    while r > 1.25:
        r /= 2
    while r < 0.8:
        r *= 2
    return round(r, 4) if r <= 1.25 else 1.0


class Picker:
    def __init__(self, moves):
        self.moves = moves
        self.set_uses = {}
        self.sig_at = (0, 0.0)

    def pick(self, label, energy, styles, song_uses, last, dancer, avoid=()):
        want = LABEL_TAGS.get(label, ["verse"])
        best, best_s = None, -1e9
        for name, m in self.moves.items():
            if name == last or name in SIGNATURE_SEQ or m["style"] in avoid or \
                    (not dancer and (name in HER_NEVER or name in NOT_PICKED_FOR_HER)):
                continue
            if m["travel"] > 0.4:  # big travelling moves fight the stage path
                continue
            s = 0.0
            for i, t in enumerate(want):
                if t in m["tags"]:
                    s += 3.0 - 0.5 * i
            s -= 1.2 * abs(m["energy"] - (1 + 4 * energy))
            if m["style"] in styles:
                s += 2.0 - 0.4 * styles.index(m["style"])
            s -= 2.5 * song_uses.get(name, 0) + 0.6 * self.set_uses.get(name, 0)
            if m["seconds"] < 2.5:  # very short clips loop visibly over a long phrase
                s -= 1.0
            if s > best_s:
                best, best_s = name, s
        return best


def next_signature(picker, seconds: float, song_beat: float):
    """The next stretch of her signature routine, in order: (move, rate, offset). The three takes play back to back
    like one routine; a phrase that would run past the end of a take starts the next take on its first 8-count."""
    seq = [x for x in SIGNATURE_SEQ if x in picker.moves] or [SIGNATURE]
    i, pos = picker.sig_at
    mv = seq[i % len(seq)]
    m = picker.moves[mv]
    rate = rate_for(m["beat_s"], song_beat)
    need = seconds * rate
    b0 = m.get("beat0_s") or 0.0
    pos = max(pos, b0)
    if pos + need > m["seconds"] + 0.3 and pos > b0:  # not enough left in this take: next take
        i += 1
        mv = seq[i % len(seq)]
        m = picker.moves[mv]
        rate = rate_for(m["beat_s"], song_beat)
        need = seconds * rate
        pos = m.get("beat0_s") or 0.0
    nxt = pos + need
    if m["beat_s"]:
        step = 8 * m["beat_s"]
        nxt = pos + round(need / step) * step
    picker.sig_at = (i, nxt)
    return mv, rate, round(pos, 3)


def routine(sec, first, picker, styles, song_beat, song_uses, signature_hooks, dancer, bar_ms, avoid=()):
    bars = sec.get("bars") or max(1, round((sec["endMs"] - sec["startMs"]) / bar_ms))
    bar = (sec["endMs"] - sec["startMs"]) / bars
    per = 2 if sec.get("energy", 0.5) >= 0.8 else 4
    hook = sec.get("label") == "chorus"
    out, t, k, last = [], sec["startMs"], 0, None
    while t < sec["endMs"] - bar / 2:
        n = min(per, round((sec["endMs"] - t) / bar))
        if bars - (t - sec["startMs"]) / bar - n < per / 2:  # a short tail joins the last phrase
            n = round((sec["endMs"] - t) / bar)
        end = sec["endMs"] if abs(t + n * bar - sec["endMs"]) < bar / 2 else t + n * bar
        sig = None
        if (k == 0 and first == SIGNATURE) or (hook and signature_hooks and SIGNATURE in picker.moves):
            sig = next_signature(picker, (end - t) / 1000.0, song_beat)  # hooks: the real routine, straight through
            mv = sig[0]
        elif k == 0 and first:
            mv = first
        else:
            mv = picker.pick(sec.get("label", "verse"), sec.get("energy", 0.5), styles, song_uses, last, dancer, avoid)
        m = picker.moves[mv]
        rate = rate_for(m["beat_s"], song_beat)
        dur_clip = (end - t) / 1000.0 * rate
        uses = song_uses.get(mv, 0)
        room = max(0.0, m["seconds"] - dur_clip)
        off = (uses * dur_clip) % room if room > 0.5 else 0.0
        if m["beat_s"]:
            if m.get("beat0_s") is not None:  # captured routine with its music's beat grid: start on an 8-count
                step = 8 * m["beat_s"]
                off = m["beat0_s"] + math.floor(max(0.0, off - m["beat0_s"]) / step) * step
            else:
                off = math.floor(off / m["beat_s"]) * m["beat_s"]
        if sig:
            rate, off = sig[1], sig[2]
        out.append({"move": mv, "clip": m["clip"], "startMs": round(t), "endMs": round(end), "rate": rate,
                    "offsetS": round(off, 3)})
        song_uses[mv] = uses + 1
        picker.set_uses[mv] = picker.set_uses.get(mv, 0) + 1
        last, t, k = mv, end, k + 1
    return out


def first_dance(moves_list, moves, clips_map, dancer):
    for mv in moves_list or []:
        if mv == "telephone_a":
            return SIGNATURE
        name = mv
        if mv in clips_map and clips_map[mv]:
            name = clips_map[mv].replace("A_ArizonaRae_", "")
        if name in moves and (dancer or name not in HER_NEVER):
            return name
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plans", type=Path, default=REPO / "content/choreo/arizona_rae")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    moves = load_library()
    picker = Picker(moves)
    setlist = json.loads((a.plans / "setlist.json").read_text())
    used_all = set()
    for song in setlist["songs"]:
        path = a.plans / song["plan"]
        plan = json.loads(path.read_text())
        styles, sig, avoid = SONGS.get(path.stem, (["pop", "hip hop"], False, []))
        beat = 60.0 / plan["bpm"]
        bar_ms = 4 * beat * 1000
        her_uses, their_uses = {}, {}
        picker.sig_at = (0, 0.0)
        print(f"## {plan['song']} ({plan['bpm']} BPM)")
        for sec in plan["sections"]:
            perf = sec["performer"]
            cm = plan.get("clips", {})
            f = first_dance(perf.get("moves"), moves, cm, False)
            perf.pop("routine", None)
            gestures = [m for m in perf.get("moves") or [] if m in GESTURES - {"walk", "walk_slow", "pose", "idle"}]
            if f or gestures:  # a strut with points and hair flips dances between the walks too
                perf["routine"] = routine(sec, f, picker, styles, beat, her_uses, sig, False, bar_ms, avoid)
            d = sec.get("dancers")
            if d and d.get("count"):
                d.pop("routine", None)
                fd = first_dance(d.get("moves"), moves, cm, True)
                if fd:
                    if sec.get("label") in UNISON and perf.get("routine"):
                        d["routine"] = [dict(p) for p in perf["routine"]]
                    else:
                        d["routine"] = routine(sec, fd, picker, styles, beat, their_uses, sig, True, bar_ms, avoid)
            hr = " ".join(p["move"] for p in perf.get("routine", [])) or "-"
            dr = " ".join(p["move"] for p in (d or {}).get("routine", [])) or "-"
            used_all |= {p["move"] for p in perf.get("routine", [])} | {p["move"] for p in (d or {}).get("routine", [])}
            print(f"  {sec.get('label', ''):11s} her: {hr}\n  {'':11s} dancers: {dr}")
        if not a.dry_run:
            path.write_text(json.dumps(plan, indent=2) + "\n")
    print(f"{len(used_all)} of {len(moves)} dance moves used across the set")


if __name__ == "__main__":
    main()
