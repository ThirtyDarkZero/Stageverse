"""The show's special effects package (pyro, flames and CO2) and its cue sheet, locked to the music.

    python pipeline/show/sfx.py content/artists/<slug>/artist.json [--kit stadium_horizon] [--sounds]

Writes content/choreo/<slug>/sfx_cues.json (what build_show.py / sv_sfx.py key into the show) and sfx_cue_sheet.md (the
pyro operator's sheet: song, time, bar, effect, units, why). --sounds also (re)makes the effects' sounds in
unreal/SourceArt/Audio/SFX/ (synthesised: no samples to license).

The package (PACKAGES[kit]) is a touring stadium rig, everything on the stage end only:
  flame_front_a / _b   8 flame projectors along the downstage lip, two banks (odd / even) for chases   ~7 m flame
  flame_runway          2 flame projectors half way down the runway (never while the artist is on it)  ~6 m
  co2_front             6 CO2 jets along the downstage lip                                              ~8 m plume
  co2_runway            4 CO2 jets along the runway
  co2_bstage            4 CO2 jets round the B-stage
  gerb_front            10 stage-lip gerbs (4 m silver spark fountains)
  waterfall             9 spark waterfalls hung from the LED column tops (the kit's firework positions)
  confetti              4 confetti blasters (downstage) + 2 at the B-stage, the finale only

Cue rules (the pyro designer's habits, applied to each song's plan, beats and the artist's marks):
- nothing in intros, verses or bridges except the opener's first hook; the hook is where the effects live
- dancer songs: flame hits on the hook's downbeats, odd/even banks alternating every 2 bars (a chase)
- laser-show songs: CO2 on the first downbeat of every hook and drop (the haze carries the lasers), runway and B-stage
  CO2 on bars 3 and 5, flames only on the last hook
- the loudest section of every song gets one "money shot": every flame and the front CO2 together on its first downbeat
- songs with neither mark (KingMaker, First Love Me, This is it): gerbs on the last hook only, one CO2 hit at the peak
- the opener: spark waterfalls on its first hook for 4 bars and a flame line on its downbeat
- the closer: waterfalls and gerbs through the last hook, then everything plus confetti on the final downbeat
- budget per song: at most 8 CO2 blasts and 24 flame hits (gas and CO2 bottles are real money on a tour)
"""
from __future__ import annotations

import argparse
import json
import math
import wave
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]

# metres, venue frame of content/stages (x towards the B-stage, y stage left, z up from the field); the deck top is
# z 2.5 (main) and 2.0 (runway, B-stage). Heights are what the effect reaches above its unit.
PACKAGES = {
    "stadium_horizon": {
        "flame_front_a": {"kind": "flame", "height": 7.0, "units": [(-54.6, y, 2.5) for y in (-24, -12, 6, 18)]},
        "flame_front_b": {"kind": "flame", "height": 7.0, "units": [(-54.6, y, 2.5) for y in (-18, -6, 12, 24)]},
        # the runway is 4 m wide (edges at y +-2): its units stand 0.4 m in from each edge, on the deck. Before
        # 2026-12-09 they sat at y +-3 and +-2.6, beside the runway over the pit: Rob saw the boxes floating there.
        "flame_runway": {"kind": "flame", "height": 6.0, "units": [(-27.0, 1.6, 2.0), (-27.0, -1.6, 2.0)]},
        "co2_front": {"kind": "co2", "height": 8.0, "units": [(-54.6, y, 2.5) for y in (-27, -15, -4, 4, 15, 27)]},
        "co2_runway": {"kind": "co2", "height": 7.0,
                       "units": [(-42.0, 1.6, 2.0), (-42.0, -1.6, 2.0), (-14.0, 1.6, 2.0), (-14.0, -1.6, 2.0)]},
        "co2_bstage": {"kind": "co2", "height": 7.0,
                       "units": [(8 + 5.5 * math.cos(a), 5.5 * math.sin(a), 2.0) for a in
                                 (math.pi / 4, 3 * math.pi / 4, 5 * math.pi / 4, 7 * math.pi / 4)]},
        "gerb_front": {"kind": "gerb", "height": 4.0, "units": [(-54.4, -27 + 6 * i, 2.5) for i in range(10)]},
        "waterfall": {"kind": "waterfall", "height": 12.0,
                      "units": [(-70.0, y, 2.5 + h) for y, h in ((-36, 14), (-27, 20), (-18, 26), (-9, 18), (0, 32),
                                                                 (9, 18), (18, 26), (27, 20), (36, 14))]},
        "confetti": {"kind": "confetti", "height": 18.0,
                     "units": [(-54.6, y, 2.5) for y in (-20, -7, 7, 20)] + [(8.0, 3.5, 2.0), (8.0, -3.5, 2.0)]},
    },
}
# envelope per kind: (attack s, hold s, release s); a cue's own "hold" overrides the hold
ENVELOPE = {"flame": (0.12, 0.7, 0.45), "co2": (0.1, 1.8, 1.2), "gerb": (0.3, 4.0, 0.8), "waterfall": (0.5, 6.0, 1.5),
            "confetti": (0.0, 14.0, 0.0)}
SOUNDS = {"flame": "SFX_FlameWhoomp", "co2": "SFX_CO2Blast", "gerb": "SFX_GerbCrackle", "waterfall": "SFX_GerbCrackle",
          "confetti": "SFX_ConfettiCannon"}
CO2_MAX, FLAME_MAX = 8, 24
HOOKS = ("chorus", "hook", "drop", "dance_break")


def downbeats_in(beats, a, b):
    return [d for d in beats["downbeats"] if a <= d < b - 50]


def song_cues(s, plan, beats, first=False, last=False):
    """[(ms, group, hold_s or None, why)] for one song (ms from the song start)."""
    cues = []
    secs = plan["sections"]
    hooks = [x for x in secs if x.get("label") in HOOKS]
    bar_ms = 240000.0 / plan["bpm"]
    peak = max(secs, key=lambda x: x.get("energy", 0))
    dancers, lasers = bool(s.get("dancers")), bool(s.get("laserShow"))

    legs = sorted((l for x in secs for l in (x.get("performer", {}).get("path") or [])), key=lambda l: l["startMs"])

    def where(t):
        """His point on the stage at song ms t (kit metres), from the plan's path; None without one."""
        p = next((x["performer"].get("at") for x in secs if isinstance(x.get("performer", {}).get("at"), list)), None)
        for l in legs:
            if t < l["startMs"]:
                break
            if t < l["endMs"]:
                k = (t - l["startMs"]) / max(l["endMs"] - l["startMs"], 1)
                return [l["from"][j] + (l["to"][j] - l["from"][j]) * k for j in (0, 1)]
            p = l["to"]
        return p

    def on_runway(t, pad_ms=2500):
        """Is he on (or within a couple of seconds of) the runway: no runway flames or jets go off round him."""
        for tt in (t - pad_ms, t, t + pad_ms):
            p = where(tt)
            if isinstance(p, list) and -54.5 < p[0] < 0.5:
                return True
        for x in secs:
            if x["startMs"] <= t < x["endMs"]:
                pf = x.get("performer", {})
                return "runway" in str(pf.get("at", "")) or "runway" in json.dumps(pf.get("travel", {}))
        return False

    for hi, h in enumerate(hooks):
        downs = downbeats_in(beats, h["startMs"], h["endMs"])
        if not downs:
            continue
        final = hi == len(hooks) - 1
        if lasers:
            cues.append((downs[0], "co2_front", None, "hook lands: CO2 through the laser haze"))
            for k in (2, 4):
                if k < len(downs) and not on_runway(downs[k]):
                    cues.append((downs[k], "co2_runway", None, "CO2 chases down the runway"))
                    cues.append((downs[k], "co2_bstage", None, "and answers from the B-stage"))
        if dancers and (not lasers or final):
            for k, d in enumerate(downs[::2][:4 if hi else 2]):
                cues.append((d, "flame_front_a" if k % 2 == 0 else "flame_front_b", None, "flame chase on the hook"))
                if final and not on_runway(d):
                    cues.append((d, "flame_runway", None, "runway flames join the last hook"))
        if not dancers and not lasers and final:
            cues.append((downs[0], "gerb_front", len(downs) * bar_ms / 1000.0 * 0.5, "gerbs on the last hook"))
    pd = downbeats_in(beats, peak["startMs"], peak["endMs"])
    if pd:
        if dancers or lasers:
            for g in ("flame_front_a", "flame_front_b", "co2_front"):
                cues.append((pd[0], g, None, "money shot: the loudest moment of the song"))
        else:
            cues.append((pd[0], "co2_front", None, "one CO2 hit at the song's peak"))
    if first and hooks:
        d = downbeats_in(beats, hooks[0]["startMs"], hooks[0]["endMs"])
        if d:
            cues.append((d[0], "waterfall", 4 * bar_ms / 1000.0, "opener: the skyline pours sparks"))
            cues.append((d[0], "flame_front_a", None, "opener: flame line"))
            cues.append((d[0], "flame_front_b", None, "opener: flame line"))
    if last and hooks:
        h = hooks[-1]
        d = downbeats_in(beats, h["startMs"], h["endMs"])
        if d:
            hold = (h["endMs"] - d[0]) / 1000.0
            cues.append((d[0], "waterfall", hold, "closer: waterfalls through the last hook"))
            cues.append((d[0], "gerb_front", hold, "closer: gerbs through the last hook"))
        end = secs[-1]["endMs"]
        fin = [x for x in beats["downbeats"] if x <= end - bar_ms] or [end - bar_ms]
        for g in ("flame_front_a", "flame_front_b", "flame_runway", "co2_front", "co2_runway", "co2_bstage",
                  "confetti"):
            cues.append((fin[-1], g, None, "finale: everything, and confetti"))
    # budget, dedupe (one cue per group per downbeat), time order
    seen, out, co2, flame = set(), [], 0, 0
    for ms, g, hold, why in sorted(cues, key=lambda c: c[0]):
        if (ms, g) in seen:
            continue
        kind = g.split("_")[0]
        if g in ("flame_runway", "co2_runway") and on_runway(ms):  # he is out there: nothing fires round him
            continue
        if kind == "co2":
            if co2 >= CO2_MAX and "finale" not in why:
                continue
            co2 += 1
        if kind == "flame":
            if flame >= FLAME_MAX and "finale" not in why:
                continue
            flame += 1
        seen.add((ms, g))
        out.append((int(ms), g, hold, why))
    return out


def check_on_decks(kit: str, pkg: dict):
    """Every unit box (0.5 m square) must stand on a deck of the kit, at the deck's height: nothing floats."""
    path = REPO / "content/stages/stadium" / f"{kit}.json"
    if not path.exists():
        return
    decks = [e for e in json.loads(path.read_text())["elements"] if e.get("kind") == "deck"]

    def on(x, y, z, e, m=0.25):
        if abs(z - e["z"]) > 0.05:
            return False
        if e.get("shape") == "disc":
            return math.hypot(x - e["x"], y - e["y"]) <= e["r"] - m
        return abs(x - e["x"]) <= e["w"] / 2 - m and abs(y - e["y"]) <= e["d"] / 2 - m
    bad = [(g, u) for g, p in pkg.items() if p["kind"] in ("flame", "co2", "gerb", "confetti")
           for u in p["units"] if not any(on(*u, e) for e in decks)]
    if bad:
        raise SystemExit("sfx units off the decks (they would float): " + ", ".join(f"{g} {u}" for g, u in bad))


def build(artist: Path, kit: str):
    art = json.loads(artist.read_text())
    slug = art["slug"]
    pkg = PACKAGES[kit]
    check_on_decks(kit, pkg)
    songs = art["songs"]
    out = {"artist": art["name"], "stageKit": kit, "package": pkg, "envelope": ENVELOPE, "sounds": SOUNDS, "songs": []}
    sheet = [f"# {art['name']}: pyro and CO2 cue sheet", "",
             "Generated by pipeline/show/sfx.py from the choreography plans. Times are from each song's first sample.",
             "", "| Group | Effect | Units | Reach |", "| --- | --- | --- | --- |"]
    for g, p in pkg.items():
        sheet.append(f"| {g} | {p['kind']} | {len(p['units'])} | {p['height']:g} m |")
    for i, s in enumerate(songs):
        plan = json.loads((REPO / "content/choreo" / slug / (s.get("plan") or f"{s['key']}.json")).read_text())
        beats = json.loads((REPO / "content/analysis" / slug / f"{s['key']}.beats.json").read_text())
        cues = song_cues(s, plan, beats, first=i == 0, last=i == len(songs) - 1)
        bar_ms = 240000.0 / plan["bpm"]
        out["songs"].append({"title": plan["song"], "key": s["key"],
                             "cues": [{"ms": ms, "group": g, "hold": hold, "why": why} for ms, g, hold, why in cues]})
        sheet += ["", f"## {i + 1}. {plan['song']} ({plan['bpm']:.0f} BPM)", ""]
        if not cues:
            sheet.append("No effects (the song carries itself).")
            continue
        sheet += ["| Time | Bar | Effect | Why |", "| --- | --- | --- | --- |"]
        for ms, g, hold, why in cues:
            sheet.append(f"| {ms // 60000}:{ms / 1000 % 60:05.2f} | {int(ms / bar_ms) + 1} | {g}"
                         f"{f' ({hold:.1f} s)' if hold else ''} | {why} |")
    d = REPO / "content/choreo" / slug
    (d / "sfx_cues.json").write_text(json.dumps(out, indent=1) + "\n")
    (d / "sfx_cue_sheet.md").write_text("\n".join(sheet) + "\n")
    n = sum(len(x["cues"]) for x in out["songs"])
    print(f"{n} cues over {len(songs)} songs -> {d / 'sfx_cues.json'}, {d / 'sfx_cue_sheet.md'}")
    return out


# ---- sounds (synthesised) ----
def _write(path: Path, x, sr=48000):
    x = np.clip(x / (np.max(np.abs(x)) + 1e-9) * 0.9, -1, 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    st = np.stack([x, np.roll(x, 37)], 1)  # a hint of width
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((st * 32767).astype("<i2").tobytes())


def _lowpass(x, a):
    y = np.empty_like(x)
    acc = 0.0
    for i, v in enumerate(x):
        acc += a * (v - acc)
        y[i] = acc
    return y


def sounds(out=REPO / "unreal/SourceArt/Audio/SFX", sr=48000):
    rng = np.random.default_rng(85)
    t = np.arange(int(sr * 1.6)) / sr
    # flame: a low whoomp (pressure thump + roaring low noise)
    roar = _lowpass(rng.standard_normal(len(t)), 0.02) * np.exp(-t * 2.2) * (1 - np.exp(-t * 60))
    thump = np.sin(2 * np.pi * (55 - 25 * t) * t) * np.exp(-t * 9)
    _write(out / "SFX_FlameWhoomp.wav", roar * 3 + thump * 0.8, sr)
    # CO2: a hard hiss that cuts off
    t = np.arange(int(sr * 2.6)) / sr
    n = rng.standard_normal(len(t))
    hiss = n - _lowpass(n, 0.15)
    env = (1 - np.exp(-t * 80)) * np.where(t < 1.9, 1.0, np.exp(-(t - 1.9) * 9))
    _write(out / "SFX_CO2Blast.wav", hiss * env, sr)
    # gerb: dense crackle over a soft hiss, loopable for long holds
    t = np.arange(int(sr * 4.0)) / sr
    crack = np.zeros(len(t))
    for i in rng.integers(0, len(t) - 200, 900):
        crack[i:i + 120] += rng.standard_normal(120) * np.exp(-np.arange(120) / 18)
    n = rng.standard_normal(len(t))
    _write(out / "SFX_GerbCrackle.wav", crack + 0.25 * (n - _lowpass(n, 0.3)), sr)
    # confetti cannon: a pop and the paper fluttering after
    t = np.arange(int(sr * 3.0)) / sr
    pop = rng.standard_normal(len(t)) * np.exp(-t * 40)
    n = rng.standard_normal(len(t))
    flutter = (n - _lowpass(n, 0.4)) * 0.15 * np.exp(-t * 0.9) * (1 + 0.5 * np.sin(2 * np.pi * 13 * t))
    _write(out / "SFX_ConfettiCannon.wav", pop + flutter, sr)
    print(f"sounds -> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("artist", type=Path)
    ap.add_argument("--kit", default=None)
    ap.add_argument("--sounds", action="store_true")
    a = ap.parse_args()
    kit = a.kit or json.loads(a.artist.read_text()).get("stageKit", "stadium_horizon")
    build(a.artist, kit)
    if a.sounds:
        sounds()


if __name__ == "__main__":
    main()
