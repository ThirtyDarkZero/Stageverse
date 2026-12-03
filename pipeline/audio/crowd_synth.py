"""The crowd sound library for the stadium, synthesised from scratch (no samples, so we own every second of it).

  python pipeline/audio/crowd_synth.py [--setlist content/choreo/arizona_rae/setlist.json] [--out unreal/SourceArt/Audio/Crowd]
         [--only walla_bowl,cheer] [--quick]

Every sound is a crowd of individual people rendered one by one with the voice engine (voice_engine.py): talkers with
real phrase and syllable timing, "woo"s, "yeah"s, screams, laughs, whistles and thousands of individual hand claps.
Each person sits at a distance from the listener (near, mid, far, across the bowl); far people are quieter, duller
and wetter. The building is a convolution reverb: the bowl (long, open, slap echo off the far stands) or the
concourse (short, hard concrete).

Library (mono 48 kHz 16-bit WAV, one file per variant; loops are seamless):
  walla_bowl_*      pre-show and between-song chatter in the bowl, loop
  walla_concourse_* concourse: people talking close by, laughs, footsteps, loop
  bed_low/mid/high_* the crowd under the music while a song plays (hushed / into it / going off), loop
  cheer_*           lights go down / a song starts: the house screams
  hit_*             a blinder hit, pyro or a drop: a sharp "WOAH" swell
  roar_*            a song ends: roar, applause, whistles, tailing off
  ovation_*         the end of the show: long ovation that falls into rhythmic encore clapping
  clap_<bpm>_*      the crowd clapping along on the beat at one song's tempo, loop of 8 bars
Writes crowd_sounds.json next to them: file, kind, loop, seconds and the playback volume each needs so the library
sits at its designed level (files are peak-normalised for bit depth).
"""
import argparse
import json
import math
import os
import sys
import time
import wave
from multiprocessing import Pool

import numpy as np
from scipy import signal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_engine as ve  # noqa: E402
from voice_engine import SR, CTRL_HZ  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

# distance buses: (name, metres range, low-pass Hz, reverb send)
BUSES = {
    "near": ((3.5, 10.0), 16000.0, 0.06),
    "mid": ((10.0, 35.0), 11000.0, 0.15),
    "far": ((35.0, 90.0), 7000.0, 0.28),
    "vfar": ((90.0, 220.0), 4500.0, 0.40),
}
# per-bus lift (1 = plain inverse distance). Lifting the far buses to stand for the whole house turned the roar into
# engine / radio noise on the classifier, so they stay at 1: the reverb carries the size of the room.
BUS_WEIGHT = {"near": 1.0, "mid": 1.0, "far": 1.0, "vfar": 1.0}
# voice tuning for cheering (chosen by scoring renders with an AudioSet sound classifier, see README)
TUNE = {"vib": 0.0, "breath_add": 0.1, "dur_scale": 1.0, "mass_share": {"near": 0.03, "mid": 0.2, "far": 0.37, "vfar": 0.4}}
# designed level of each kind (RMS dBFS before the per-file normalisation); UE plays each file at this level
TARGET_DB = {"walla_bowl": -27.0, "walla_concourse": -25.0, "bed_low": -44.0, "bed_mid": -38.0, "bed_high": -33.0,
             "cheer": -27.0, "hit": -29.0, "roar": -25.0, "ovation": -25.0, "clap": -34.0}
# (the show sounds play from 4 emitters at once, about +6 dB together, so each sits 6 dB under the house level)


# ---------------- one person ----------------
def _curves(n):
    return dict(f0=np.full(n, 120.0), amp=np.zeros(n), F=np.tile(np.array([500.0, 1500, 2500, 3400]), (n, 1)),
                breath=np.full(n, 0.08), fric=np.zeros(n), ffric=np.full(n, 5000.0))


# consonants: (kind, F2 locus Hz for the transition into the vowel, frication centre Hz, voiced)
CONS = {"": ("none", 0, 0, 1), "s": ("fric", 1800, 6200, 0), "z": ("fric", 1800, 5800, 1), "sh": ("fric", 2000, 3200, 0),
        "f": ("fric", 1100, 5000, 0), "v": ("fric", 1100, 4500, 1), "h": ("asp", 0, 0, 0), "th": ("fric", 1500, 6500, 0),
        "t": ("stop", 1800, 4200, 0), "d": ("stop", 1800, 3800, 1), "k": ("stop", 2300, 2200, 0), "g": ("stop", 2300, 2000, 1),
        "p": ("stop", 900, 1500, 0), "b": ("stop", 900, 1200, 1), "m": ("nasal", 1000, 0, 1), "n": ("nasal", 1700, 0, 1),
        "l": ("liquid", 1100, 0, 1), "r": ("liquid", 1300, 0, 1), "w": ("liquid", 700, 0, 1), "y": ("liquid", 2200, 0, 1)}
CONS_P = {"": 10, "s": 8, "z": 3, "sh": 2, "f": 3, "v": 3, "h": 4, "th": 4, "t": 9, "d": 7, "k": 6, "g": 2, "p": 3, "b": 4,
          "m": 6, "n": 8, "l": 6, "r": 6, "w": 4, "y": 2}


def talker(seed, seconds, sex, lively=1.0, effort=0.0):
    """A person talking: phrases of syllables (consonant + vowel with real formant transitions), a pitch contour that
    moves inside every syllable and falls across the phrase, pauses while the other person talks, the odd laugh."""
    rng = np.random.default_rng(seed)
    n = ve.ctrl_len(seconds)
    c = _curves(n)
    base = (rng.uniform(95, 140) if sex == "m" else rng.uniform(175, 235)) * (1 + effort * rng.uniform(0.7, 1.3))
    scale = rng.uniform(0.95, 1.06) * (1.0 if sex == "m" else 1.16)
    vowels = list(ve.VOWELS)
    w = np.array([3, 4, 3, 2, 3, 2, 2, 2, 5, 2, 2, 2], float)
    if effort > 0.5:          # yelling: open vowels
        w = np.array([2, 1, 3, 4, 5, 3, 1, 2, 3, 0.5, 4, 3], float)
    w /= w.sum()
    cons_k = list(CONS)
    cons_p = np.array([CONS_P[k] for k in cons_k], float)
    cons_p /= cons_p.sum()
    F = np.tile(ve.vowel_formants("V", scale), (n, 1))
    f0 = np.full(n, base)
    amp = np.zeros(n)
    fric = np.zeros(n)
    ffric = np.full(n, 5000.0)
    breath = np.full(n, 0.07 if sex == "m" else 0.11)
    t = rng.uniform(0, 1.5)
    range_ = rng.uniform(0.25, 0.5) * lively      # how animated this person's pitch is
    while t < seconds:
        laugh = rng.random() < 0.05 * lively
        nsyl = int(rng.integers(4, 9)) if laugh else int(rng.integers(1, 5)) if effort > 0.5 else int(rng.integers(2, 16))
        hi = rng.uniform(1.1, 1.3)
        accent = set(rng.choice(nsyl, size=min(nsyl, int(rng.integers(1, 4))), replace=False).tolist())
        question = rng.random() < 0.2
        for si in range(nsyl):
            prog = si / max(1, nsyl - 1)
            if laugh:
                d = rng.uniform(0.13, 0.19)
                con, v = "h", ("a" if rng.random() < 0.7 else "ae")
            else:
                stressed = si in accent
                d = rng.uniform(0.07, 0.16) + (rng.uniform(0.06, 0.12) if stressed else 0.0) + effort * rng.uniform(0.05, 0.25)
                if si == nsyl - 1:
                    d *= 1.4          # phrase-final lengthening
                con = cons_k[int(rng.choice(len(cons_k), p=cons_p))]
                v = rng.choice(vowels, p=w) if stressed or rng.random() < 0.5 else rng.choice(["V", "I", "R", "U"])
            i0, i1 = int(t * CTRL_HZ), min(n, int((t + d) * CTRL_HZ))
            k = i1 - i0
            if k < 6:
                t += d
                continue
            kind, locus, fc, voiced = CONS[con]
            tgt = ve.vowel_formants(v, scale)
            tgt[0] *= 1 + 0.2 * effort          # a shouting mouth opens wider
            # pitch: phrase declination, accents, a rise or fall inside the syllable
            p0 = base * (hi - 0.3 * prog) * (1 + range_ * (0.6 if si in accent else 0.0))
            if laugh:
                p0 = base * rng.uniform(1.5, 1.9) * (1.0 - 0.05 * si)
            if question and si == nsyl - 1:
                p1 = p0 * (1 + range_ * 0.9)
            elif si == nsyl - 1:
                p1 = p0 * 0.78
            else:
                p1 = p0 * rng.uniform(0.85, 1.08)
            f0[i0:i1] = np.linspace(p0, p1, k)
            # consonant part
            cn = min(k // 2, max(3, int(rng.uniform(0.035, 0.075) * CTRL_HZ))) if kind != "none" else 0
            g = (1.3 if si in accent else 0.9) * (1.0 - 0.35 * prog) * rng.uniform(0.85, 1.1)
            if laugh:
                g = 1.1 * (1.0 - 0.1 * si)
            env = np.ones(k) * g
            r = max(1, min(int(0.025 * CTRL_HZ), k // 3))
            env[-r:] *= np.linspace(1.0, 0.2, r)
            start_F = tgt.copy()
            if locus:
                start_F[1] = locus * scale * 0.9 + tgt[1] * 0.1
                start_F[0] = min(tgt[0], 350.0 * scale)
            if kind == "fric":
                env[:cn] *= 0.25 if voiced else 0.0
                fric[i0:i0 + cn] = (0.18 if not voiced else 0.1) * g
                ffric[i0:i0 + cn] = fc * rng.uniform(0.9, 1.1)
            elif kind == "asp":
                env[:cn] *= 0.15
                breath[i0:i0 + cn] = 0.9
            elif kind == "stop":
                env[:cn] *= 0.12 if voiced else 0.0
                b = max(1, min(4, cn // 3))
                fric[i0 + cn - b:i0 + cn] = 0.55 * g
                ffric[i0:i0 + cn] = fc
            elif kind == "nasal":
                env[:cn] *= 0.45
                start_F = np.array([270.0, locus, 2300.0, 3300.0]) * scale
            elif kind == "liquid":
                env[:cn] *= 0.6
                start_F = np.array([330.0, locus, 2500.0 if con != "r" else 1600.0, 3300.0]) * scale
            ramp_in = max(2, min(cn + int(0.04 * CTRL_HZ), k - 1))
            seg = np.zeros((k, 4))
            for j in range(4):
                seg[:, j] = np.interp(np.arange(k), [0, max(1, cn), ramp_in, k - 1], [start_F[j], start_F[j], tgt[j], tgt[j]])
            # the vowel drifts toward a neutral tongue at the end (coarticulation)
            seg[-r:] = seg[-r:] * 0.8 + ve.vowel_formants("V", scale) * 0.2
            seg[:, 0] = np.maximum(seg[:, 0], f0[i0:i1] * 1.05)
            F[i0:i1] = seg
            amp[i0:i1] = env
            if laugh:
                breath[i0:i1] = 0.4
            t += d
        # end of phrase: a breath, then the other person talks
        t += (rng.uniform(0.2, 2.0) / lively) * (1 - 0.7 * min(effort, 1.0))
    # micro-prosody: real voices wobble in pitch all the time; without it a few talkers together sound like a choir
    drift = ve.smooth(rng.normal(0, 0.025, n), 60) + 3.0 * ve.smooth(rng.normal(0, 0.08, n), 25)
    c.update(f0=ve.smooth(f0, 18) * (1 + drift), F=ve.smooth(F, 12), amp=ve.smooth(amp, 6), fric=ve.smooth(fric, 4),
             ffric=ffric, breath=ve.smooth(breath, 10) + 0.12)
    return _render(c, seed, rng.uniform(0.55, 0.68) - 0.12 * min(effort, 1.0), jitter=0.04 + 0.02 * effort)


def exclaim(seed, kind, sex, dur=None, energy=1.0):
    """A cheer from one person: woo, yeah, hey, scream, oh (the "WOAH" on a hit)."""
    rng = np.random.default_rng(seed)
    base = rng.uniform(105, 150) if sex == "m" else rng.uniform(200, 270)
    scale = rng.uniform(0.95, 1.06) * (1.0 if sex == "m" else 1.17)
    if dur is None:
        dur = {"woo": rng.uniform(0.6, 1.8), "yeah": rng.uniform(0.4, 0.9), "hey": rng.uniform(0.2, 0.35),
               "scream": rng.uniform(0.9, 2.8), "oh": rng.uniform(0.8, 1.8)}[kind]
    n = ve.ctrl_len(dur)
    tt = np.linspace(0, dur, n)
    c = _curves(n)
    vib = 1 + TUNE["vib"] * rng.uniform(0.3, 1.0) * np.sin(2 * np.pi * rng.uniform(4.5, 6.5) * tt + rng.uniform(0, 6.28))
    if kind == "woo":
        peak = base * rng.uniform(1.9, 2.8) * (0.85 + 0.25 * energy)
        rise = min(0.3, dur * 0.3)
        f0 = np.interp(tt, [0, rise, dur * 0.8, dur], [base * 1.3, peak, peak * 0.95, peak * 0.7])
        F = np.array([np.interp(tt, [0, rise, dur], [a, b, b]) for a, b in
                      zip(ve.vowel_formants("u", scale), ve.vowel_formants("ou", scale))]).T
        amp = np.interp(tt, [0, 0.06, dur * 0.7, dur], [0, 1, 0.85, 0])
        br, oq = 0.18, 0.5
    elif kind == "yeah":
        peak = base * rng.uniform(1.6, 2.3)
        f0 = np.interp(tt, [0, dur * 0.3, dur], [peak * 0.85, peak, peak * 0.6])
        F = np.array([np.interp(tt, [0, dur * 0.25, dur * 0.6, dur], [a, b, c2, c2]) for a, b, c2 in
                      zip(ve.vowel_formants("i", scale), ve.vowel_formants("e", scale), ve.vowel_formants("ae", scale))]).T
        amp = np.interp(tt, [0, 0.04, dur * 0.6, dur], [0, 1, 0.9, 0])
        br, oq = 0.15, 0.5
    elif kind == "hey":
        peak = base * rng.uniform(1.5, 2.0)
        f0 = np.interp(tt, [0, dur * 0.4, dur], [peak, peak * 1.05, peak * 0.8])
        F = np.tile(ve.vowel_formants("ei", scale), (n, 1))
        amp = np.interp(tt, [0, 0.03, dur * 0.5, dur], [0, 1, 0.8, 0])
        c["fric"][: max(2, int(0.04 * CTRL_HZ))] = 0.3
        c["ffric"][:] = 1800.0
        br, oq = 0.12, 0.48
    elif kind == "scream":
        hi = rng.uniform(520, 1050) if sex == "f" else rng.uniform(330, 560)
        hi *= (0.8 + 0.25 * energy)
        f0 = np.interp(tt, [0, 0.15, dur * 0.85, dur], [hi * 0.8, hi, hi * rng.uniform(0.92, 1.05), hi * 0.75])
        v = rng.choice(["a", "ae", "i", "e"])
        F = np.tile(ve.vowel_formants(v, scale * 1.08), (n, 1))
        amp = np.interp(tt, [0, 0.1, dur * 0.75, dur], [0, 1, 0.9, 0]) * 1.2
        br, oq = 0.32, 0.42
    else:  # "oh": the WOAH on a hit, mid pitch, open
        peak = base * rng.uniform(1.4, 2.1)
        f0 = np.interp(tt, [0, 0.1, dur], [peak * 0.85, peak, peak * 0.75])
        F = np.array([np.interp(tt, [0, 0.15, dur], [a, b, b]) for a, b in
                      zip(ve.vowel_formants("o", scale), ve.vowel_formants("a", scale))]).T
        amp = np.interp(tt, [0, 0.05, dur * 0.4, dur], [0, 1, 0.7, 0])
        br, oq = 0.2, 0.48
    # a voice pushed hard is never steady: pitch wobble, a rough edge, breath
    wob = 3.0 * ve.smooth(rng.normal(0, 0.05, n), 30) + ve.smooth(rng.normal(0, 0.03, n), 120)
    f0 = f0 * vib * (1 + wob)
    amp = amp * (1 + 0.5 * ve.smooth(rng.normal(0, 0.2, n), 40))
    F = F.copy()
    F[:, 0] = np.maximum(F[:, 0], f0 * 1.08)
    c.update(f0=f0, amp=np.clip(amp, 0, None), F=F, breath=np.full(n, br + TUNE["breath_add"]))
    return _render(c, seed, oq, jitter=0.05 if kind == "scream" else 0.035)


def _render(c, seed, oq, jitter=0.012):
    n = len(c["f0"])
    B = np.tile(np.array(ve.BW), (n, 1))
    B[:, 0] = np.maximum(B[:, 0], c["f0"] * 0.25)      # high voices: wider F1 so the pitch does not ring
    y = ve.voice(c["f0"].astype(np.float64), c["amp"].astype(np.float64), c["F"].astype(np.float64), B,
                 c["breath"].astype(np.float64), c["fric"].astype(np.float64), c["ffric"].astype(np.float64),
                 int(seed % 2**31), float(oq), float(jitter))
    # radiation / mouth: gentle high shelf, remove DC
    y = signal.lfilter([1, -0.95], [1], y)
    pk = np.max(np.abs(y)) or 1.0
    return (y / pk).astype(np.float32)


def whistler(seed, energy=1.0):
    rng = np.random.default_rng(seed)
    dur = rng.uniform(0.5, 1.6)
    n = ve.ctrl_len(dur)
    tt = np.linspace(0, dur, n)
    f = rng.uniform(2000, 3300)
    kind = rng.integers(0, 3)
    if kind == 0:     # straight blast
        fc = np.interp(tt, [0, 0.08, dur], [f * 0.8, f, f * 0.97])
    elif kind == 1:   # wolf whistle: up, then up-and-down
        fc = np.interp(tt, [0, dur * 0.3, dur * 0.4, dur * 0.6, dur], [f * 0.7, f * 1.1, f * 0.8, f * 1.15, f * 0.6])
    else:             # rising
        fc = np.interp(tt, [0, dur], [f * 0.75, f * 1.12])
    fc = fc * (1 + 0.006 * np.sin(2 * np.pi * 6 * tt))
    amp = np.interp(tt, [0, 0.03, dur * 0.85, dur], [0, 1, 0.9, 0])
    y = ve.whistle(fc.astype(np.float64), amp.astype(np.float64), int(seed % 2**31))
    return (y / (np.max(np.abs(y)) or 1)).astype(np.float32)


def footsteps(seed, seconds):
    """One person walking past on concrete: heel thump + scuff, ~1.8 steps a second."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(seconds * SR) + SR, np.float32)
    t = rng.uniform(0, 0.6)
    rate = rng.uniform(1.6, 2.0)
    heel = rng.uniform(0.6, 1.0)
    while t < seconds:
        i = int(t * SR)
        L = int(0.09 * SR)
        k = np.arange(L) / SR
        thump = rng.normal(0, 1, L) * np.exp(-k / 0.004)
        scuff = rng.normal(0, 1, L) * np.exp(-k / 0.012)
        scuff = signal.lfilter(*signal.butter(2, [900 / (SR / 2), 6000 / (SR / 2)], "band"), scuff)
        thump = signal.lfilter(*signal.butter(2, [400 / (SR / 2), 3000 / (SR / 2)], "band"), thump)
        out[i:i + L] += (heel * thump + 0.6 * scuff).astype(np.float32) * rng.uniform(0.7, 1.0)
        t += (1.0 / rate) * rng.uniform(0.95, 1.05)
    return out[: int(seconds * SR)] / (np.max(np.abs(out)) or 1)


def _job(args):
    fn, kw = args
    return {"talker": talker, "exclaim": exclaim, "whistle": whistler, "footsteps": footsteps}[fn](**kw)


# ---------------- a scene: people at distances, then the room ----------------
class Scene:
    def __init__(self, seconds, loop, room, seed):
        self.n = int(round(seconds * SR))
        self.loop = loop
        self.room = room
        self.tail = 0 if loop else int(3.0 * SR)
        self.bus = {b: np.zeros(self.n + self.tail + SR * 4, np.float64) for b in BUSES}
        self.rng = np.random.default_rng(seed)
        self.jobs = []      # (fn, kw, t0, bus, gain)
        self.claps = {b: [] for b in BUSES}

    def dist(self, bus):
        lo, hi = BUSES[bus][0]
        return math.exp(self.rng.uniform(math.log(lo), math.log(hi)))

    def dist_gain(self, bus, d=None):
        d = d or self.dist(bus)
        return 3.0 / d * BUS_WEIGHT[bus]

    def add(self, fn, t0, bus, gain=1.0, **kw):
        kw.setdefault("seed", int(self.rng.integers(1, 2**31 - 1)))
        self.jobs.append((fn, kw, t0, bus, gain * self.dist_gain(bus)))

    def add_claps(self, bus, times_s, gain, f1, f2, q, decay):
        # sound takes time to cross a stadium: a clapper 150 m away is heard 0.44 s late. That smear is what turns a
        # clap-along of thousands into a wash instead of one gunshot per beat.
        d = self.dist(bus)
        self.claps[bus].append((np.asarray(times_s, float) + d / 343.0, gain * self.dist_gain(bus, d), f1, f2, q, decay))

    def _place(self, buf, sig, t0):
        i0 = int(round(t0 * SR))
        if self.loop:
            idx = (np.arange(len(sig)) + i0) % self.n
            np.add.at(buf, idx, sig)
        else:
            i0 = max(0, i0)
            m = min(len(sig), len(buf) - i0)
            buf[i0:i0 + m] += sig[:m]

    def render(self, pool):
        sigs = pool.map(_job, [(fn, kw) for fn, kw, *_ in self.jobs], chunksize=4)
        for (fn, kw, t0, bus, g), s in zip(self.jobs, sigs):
            self._place(self.bus[bus], s * g, t0)
        for bus, lst in self.claps.items():
            if not lst:
                continue
            T = np.concatenate([x[0] for x in lst])
            G = np.concatenate([np.full(len(x[0]), x[1]) for x in lst])
            F1 = np.concatenate([np.full(len(x[0]), x[2]) for x in lst])
            F2 = np.concatenate([np.full(len(x[0]), x[3]) for x in lst])
            Q = np.concatenate([np.full(len(x[0]), x[4]) for x in lst])
            D = np.concatenate([np.full(len(x[0]), x[5]) for x in lst])
            G = G * self.rng.uniform(0.6, 1.0, len(G))
            buf = np.zeros(self.n if self.loop else len(self.bus[bus]))
            ve.claps(buf, T * SR, G * 0.5, F1, F2, Q, D, int(self.rng.integers(1, 2**31 - 1)), CLAP_TONE["crack"])
            if self.loop:
                self.bus[bus][: self.n] += buf
            else:
                self.bus[bus] += buf
        return self.mix()

    def mix(self):
        L = self.n if self.loop else self.n + self.tail
        dry = np.zeros(L)
        wet = np.zeros(L)
        for b, (_, lp, send) in BUSES.items():
            x = self.bus[b][:L] if not self.loop else self.bus[b][: self.n]
            x = _lowpass(x, lp, self.loop)
            dry += x * (1 - send * 0.6)
            wet += x * send
        ir = room_ir(self.room, int(self.rng.integers(1, 1000)))
        y = dry + _convolve(wet, ir, self.loop)
        y = _highpass(y, 45.0, self.loop)
        if not self.loop:
            fade = int(0.5 * SR)
            y[-fade:] *= np.linspace(1, 0, fade)
        return y


def _lowpass(x, hz, loop):
    sos = signal.butter(2, min(hz, SR / 2 * 0.95) / (SR / 2), "low", output="sos")
    return _filt(sos, x, loop)


def _highpass(x, hz, loop):
    sos = signal.butter(2, hz / (SR / 2), "high", output="sos")
    return _filt(sos, x, loop)


def _filt(sos, x, loop):
    if not loop:
        return signal.sosfilt(sos, x)
    pre = min(len(x), SR)                        # run in from the end so the loop point is seamless
    return signal.sosfilt(sos, np.concatenate([x[-pre:], x]))[pre:]


def _convolve(x, ir, loop):
    if loop:                                     # circular: the reverb tail wraps into the loop start
        n = len(x)
        h = np.zeros(n)
        m = min(n, len(ir))
        h[:m] = ir[:m]
        return np.fft.irfft(np.fft.rfft(x) * np.fft.rfft(h), n)
    return signal.fftconvolve(x, ir)[: len(x)]


def room_ir(room, seed):
    """Synthetic impulse response. bowl: 2.6 s open bowl under a canopy, slap echoes off the far stands.
    concourse: 1.1 s hard concrete corridor, dense early reflections."""
    rng = np.random.default_rng(seed)
    if room == "bowl":
        rt = {(0, 250): 2.9, (250, 1000): 2.5, (1000, 4000): 1.9, (4000, 20000): 1.0}
        pre, slaps = 0.025, [(0.19, 0.35), (0.31, 0.28), (0.47, 0.18), (0.62, 0.1)]
        length = 3.5
    else:
        rt = {(0, 250): 1.3, (250, 1000): 1.2, (1000, 4000): 1.0, (4000, 20000): 0.6}
        pre, slaps = 0.008, [(0.021, 0.45), (0.037, 0.35), (0.055, 0.3), (0.08, 0.2)]
        length = 1.6
    n = int(length * SR)
    t = np.arange(n) / SR
    ir = np.zeros(n)
    for (lo, hi), r in rt.items():
        nz = rng.normal(0, 1, n)
        if lo == 0:
            sos = signal.butter(4, hi / (SR / 2), "low", output="sos")
        elif hi >= 20000:
            sos = signal.butter(4, lo / (SR / 2), "high", output="sos")
        else:
            sos = signal.butter(4, [lo / (SR / 2), hi / (SR / 2)], "band", output="sos")
        ir += signal.sosfilt(sos, nz) * np.exp(-6.91 * t / r)
    ir *= np.clip((t - pre) / 0.04, 0, 1)        # build-up after the pre-delay
    for d, g in slaps:
        i = int(d * SR)
        k = np.arange(int(0.03 * SR))
        burst = rng.normal(0, 1, len(k)) * np.exp(-k / (0.006 * SR))
        burst = signal.lfilter(*signal.butter(2, 3000 / (SR / 2)), burst)
        ir[i:i + len(k)] += g * burst * 4
    ir /= np.sqrt(np.sum(ir ** 2))
    return ir


# ---------------- crowd behaviours ----------------
SEXES = ("f", "f", "f", "m", "m")   # a pop show crowd: more women than men


def sex(rng):
    return SEXES[int(rng.integers(0, len(SEXES)))]


def chatter(sc, seconds, counts, lively=1.0):
    for bus, k in counts.items():
        for _ in range(k):
            sc.add("talker", 0.0 if sc.loop else sc.rng.uniform(-0.5, 0.5), bus, 1.0,
                   seconds=seconds + (0 if sc.loop else 1.0), sex=sex(sc.rng), lively=lively)


def cheers(sc, t0, t1, rate_per_s, mix, energy=1.0, spread=None, gain=1.0):
    """Scattered or massed cheers between t0 and t1 (rate per second, mix = {kind: weight}, by bus share)."""
    kinds = list(mix)
    w = np.array([mix[k] for k in kinds], float)
    w /= w.sum()
    share = {"near": 0.03, "mid": 0.17, "far": 0.35, "vfar": 0.45}
    total = int(rate_per_s * (t1 - t0))
    for _ in range(total):
        bus = sc.rng.choice(list(share), p=list(share.values()))
        t = spread(sc.rng) if spread else sc.rng.uniform(t0, t1)
        k = kinds[int(sc.rng.choice(len(kinds), p=w))]
        if k == "whistle":
            sc.add("whistle", t, bus, gain * 0.5, energy=energy)
        elif k == "yell":
            sc.add("talker", t, bus, gain, seconds=float(sc.rng.uniform(0.6, 1.8)), sex=sex(sc.rng), lively=1.0, effort=1.0)
        else:
            sc.add("exclaim", t, bus, gain, kind=k, sex=sex(sc.rng), energy=energy)


CLAP_TONE = {"crack": 0.1, "f1": (500, 1000), "q": (3.0, 8.0), "decay": (0.006, 0.012)}   # cupped hands
CLAP_SHARE = {"near": 0.01, "mid": 0.15, "far": 0.4, "vfar": 0.44}


def mass(sc, t0, t1, people, mix, env, energy=1.0, onset_tau=0.3, gain=1.0):
    """A crowd cheering for a stretch: every person screams / woos / yells again and again (a breath between),
    starting within onset_tau of t0; env(t) 0..1 is how many are still going at time t."""
    kinds = list(mix)
    w = np.array([mix[k] for k in kinds], float)
    w /= w.sum()
    share = TUNE["mass_share"]
    buses = list(share)
    for _ in range(people):
        bus = buses[int(sc.rng.choice(len(buses), p=list(share.values())))]
        sx = sex(sc.rng)
        t = t0 + sc.rng.exponential(onset_tau)
        while t < t1:
            if sc.rng.random() > env(t):
                t += sc.rng.uniform(0.3, 1.2)
                continue
            k = kinds[int(sc.rng.choice(len(kinds), p=w))]
            if k == "whistle":
                sc.add("whistle", t, bus, gain * 0.45, energy=energy)
                t += sc.rng.uniform(0.8, 2.0)
            else:
                d = {"scream": sc.rng.uniform(1.0, 3.5), "woo": sc.rng.uniform(0.6, 1.6), "yeah": sc.rng.uniform(0.4, 0.9),
                     "hey": sc.rng.uniform(0.2, 0.35), "oh": sc.rng.uniform(0.8, 1.8), "yell": sc.rng.uniform(0.6, 2.0)}[k]
                d *= TUNE["dur_scale"]
                if k == "yell":
                    sc.add("talker", t, bus, gain * env(t) ** 0.5, seconds=d, sex=sx, lively=1.0, effort=1.0)
                else:
                    sc.add("exclaim", t, bus, gain * env(t) ** 0.5, kind=k, sex=sx, dur=d, energy=energy)
                t += d + sc.rng.uniform(0.15, 0.7)


def applause(sc, t0, t1, clappers, env, sync_bpm=None, sync_from=None, gain=1.0):
    """clappers people clapping between t0 and t1; env(t) 0..1 scales the density. sync_bpm: from sync_from on the
    applause falls into rhythmic clapping at that tempo (the encore clap)."""
    share = CLAP_SHARE
    for _ in range(clappers):
        bus = sc.rng.choice(list(share), p=list(share.values()))
        rate = sc.rng.uniform(3.2, 6.0)
        start = t0 + abs(sc.rng.normal(0, 0.4))
        stop = t1 - abs(sc.rng.normal(0, 1.5)) * (t1 - t0) * 0.15
        ts = []
        t = start
        while t < stop:
            if sc.rng.random() < env(t):
                ts.append(t)
            if sync_bpm and t >= sync_from:
                beat = 60.0 / sync_bpm
                t = (math.floor((t - sync_from) / beat) + 1) * beat + sync_from + sc.rng.normal(0, 0.018)
            else:
                t += (1.0 / rate) * sc.rng.uniform(0.9, 1.1)
        f1 = sc.rng.uniform(*CLAP_TONE["f1"])
        sc.add_claps(bus, ts, gain, f1, f1 * sc.rng.uniform(1.6, 2.6), sc.rng.uniform(*CLAP_TONE["q"]), sc.rng.uniform(*CLAP_TONE["decay"]))


def clap_along(sc, bpm, seconds, clappers):
    """The crowd clapping on every beat (loop: seconds is a whole number of bars)."""
    beat = 60.0 / bpm
    nb = int(round(seconds / beat))
    share = CLAP_SHARE
    for _ in range(clappers):
        bus = sc.rng.choice(list(share), p=list(share.values()))
        bias = sc.rng.normal(-0.008, 0.015)        # crowds rush a little
        out_bar = set(sc.rng.choice(nb // 4, size=int(sc.rng.integers(0, 3)), replace=False).tolist()) if nb >= 8 else set()
        ts = [b * beat + bias + sc.rng.normal(0, 0.022) for b in range(nb) if b // 4 not in out_bar]
        f1 = sc.rng.uniform(*CLAP_TONE["f1"])
        sc.add_claps(bus, ts, 1.0, f1, f1 * sc.rng.uniform(1.6, 2.6), sc.rng.uniform(*CLAP_TONE["q"]), sc.rng.uniform(*CLAP_TONE["decay"]))


def onset_spread(t0, tau):
    return lambda rng: t0 + rng.exponential(tau)


# what a cheering crowd is made of. Shouted words ("yell", "yeah", "hey") carry it; held synthetic screams and woos
# read as opera / animals on the classifier, so they are a seasoning
CHEER_MIX = {"yell": 3, "yeah": 1, "hey": 1, "woo": 0.3, "scream": 0.3, "whistle": 0.3}


# ---------------- the library ----------------
def build_walla_bowl(seed, seconds, q):
    sc = Scene(seconds, True, "bowl", seed)
    chatter(sc, seconds, {"near": 3, "mid": 14, "far": int(45 * q), "vfar": int(90 * q)}, lively=1.0)
    cheers(sc, 0, seconds, 0.5, {"yell": 2, "yeah": 1, "hey": 1, "woo": 0.5, "whistle": 1}, energy=0.6, gain=0.8)
    return sc


def build_walla_concourse(seed, seconds, q):
    sc = Scene(seconds, True, "concourse", seed)
    chatter(sc, seconds, {"near": 5, "mid": int(22 * q), "far": int(30 * q), "vfar": 0}, lively=1.15)
    for bus, k in {"near": 1, "mid": 3}.items():       # footsteps sit far under the talk (rhythmic = a shaker)
        for _ in range(k):
            sc.add("footsteps", sc.rng.uniform(0, seconds), bus, 0.12, seconds=sc.rng.uniform(4, 9))
    cheers(sc, 0, seconds, 0.12, {"yell": 2, "hey": 2, "yeah": 1}, energy=0.5, gain=0.7)
    return sc


def build_bed(seed, seconds, level, q):
    sc = Scene(seconds, True, "bowl", seed)
    on = lambda t: 1.0  # noqa: E731
    if level == "low":       # hushed: a ballad, a breakdown. Murmur, the odd "I love you" scream and whistle
        chatter(sc, seconds, {"mid": 4, "far": int(14 * q), "vfar": int(30 * q)}, lively=0.6)
        cheers(sc, 0, seconds, 0.5, {"yell": 2, "yeah": 1, "woo": 0.5, "scream": 0.5, "whistle": 1}, energy=0.6)
    elif level == "mid":     # into it: steady woos and screams over a murmur
        chatter(sc, seconds, {"far": int(10 * q), "vfar": int(25 * q)}, lively=0.6)
        mass(sc, -2, seconds + 2, int(40 * q), {"yell": 3, "yeah": 1, "hey": 1, "whistle": 0.8},
             lambda t: 0.35, energy=0.8, onset_tau=seconds)
    else:                    # going off: a wall of screaming
        mass(sc, -2, seconds + 2, int(140 * q), CHEER_MIX, on, onset_tau=1.0)
    return sc


def build_cheer(seed, q):
    """Lights go down / a song starts: a scream that builds over a second and holds, then settles."""
    seconds = 9.0
    sc = Scene(seconds, False, "bowl", seed)
    env = lambda t: 1.0 if t < 4.5 else max(0.0, 1 - (t - 4.5) / 4.0)  # noqa: E731
    mass(sc, 0.0, seconds, int(200 * q), CHEER_MIX, env, onset_tau=0.45)
    applause(sc, 0.5, 7.5, int(700 * q), lambda t: 1.0 if t < 4 else max(0.0, 1 - (t - 4) / 3.5))
    return sc


def build_hit(seed, q):
    """A blinder hit, pyro or a drop: everyone goes "WOAH" at once, then screams on for a moment."""
    seconds = 4.5
    sc = Scene(seconds, False, "bowl", seed)
    cheers(sc, 0, 2, 100 * q, {"yeah": 2, "hey": 2, "yell": 2, "oh": 0.3}, energy=1.0, spread=onset_spread(0.03, 0.1))
    mass(sc, 0.3, seconds, int(80 * q), CHEER_MIX, lambda t: max(0.0, 1 - t / 4.0), onset_tau=0.3)
    return sc


def build_roar(seed, q):
    """A song ends: the house roars, applause, whistles, and it tails off as the next one starts."""
    seconds = 13.0
    sc = Scene(seconds, False, "bowl", seed)
    env = lambda t: 1.0 if t < 5 else max(0.0, 1 - (t - 5) / 7.0)  # noqa: E731
    mass(sc, 0.0, seconds, int(240 * q), CHEER_MIX, env, onset_tau=0.4)
    applause(sc, 0.3, 12.0, int(1600 * q), lambda t: 1.0 if t < 6 else max(0.0, 1 - (t - 6) / 6.0))
    return sc


def build_ovation(seed, q, bpm=126.0):
    """The end of the show: a long ovation that falls into rhythmic encore clapping."""
    seconds = 32.0
    sc = Scene(seconds, False, "bowl", seed)
    env = lambda t: 1.0 if t < 10 else max(0.25, 1 - (t - 10) / 10.0) if t < 28 else max(0.0, 0.25 * (1 - (t - 28) / 4))  # noqa: E731
    mass(sc, 0.0, seconds, int(240 * q), CHEER_MIX, env, onset_tau=0.6)
    applause(sc, 0.2, 31.0, int(1800 * q), lambda t: 1.0 if t < 26 else max(0.0, 1 - (t - 26) / 5.0),
             sync_bpm=bpm, sync_from=16.0)
    return sc


def build_clap(seed, bpm, q):
    beat = 60.0 / bpm
    seconds = 32 * beat       # 8 bars
    sc = Scene(seconds, True, "bowl", seed)
    clap_along(sc, bpm, seconds, int(1400 * q))
    cheers(sc, 0, seconds, 1.0, {"yell": 2, "yeah": 1, "woo": 0.5, "whistle": 1}, energy=0.8, gain=0.7)
    return sc, seconds


def write_wav(path, y):
    y = np.asarray(y, np.float64)
    pk = np.max(np.abs(y)) or 1.0
    y = y / pk * 0.891          # -1 dBFS peak
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return 20 * math.log10(np.sqrt(np.mean(y ** 2)) + 1e-12)


def bpms_from_setlist(path):
    sl = json.load(open(path))
    base = os.path.dirname(os.path.abspath(path))
    return sorted({round(float(json.load(open(os.path.join(base, s["plan"])))["bpm"]), 2) for s in sl["songs"]})


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setlist", default=os.path.join(REPO, "content/choreo/arizona_rae/setlist.json"))
    ap.add_argument("--out", default=os.path.join(REPO, "unreal/SourceArt/Audio/Crowd"))
    ap.add_argument("--only", default="", help="comma list of kinds to (re)build")
    ap.add_argument("--quick", action="store_true", help="fewer people, shorter loops (for testing)")
    ap.add_argument("--variants", type=int, default=0, help="override the variant count")
    ap.add_argument("--relevel", action="store_true", help="only re-work the playback volumes from TARGET_DB")
    a = ap.parse_args()
    if a.relevel:
        man_path = os.path.join(a.out, "crowd_sounds.json")
        man = json.load(open(man_path))
        for e in man["sounds"].values():
            fam = "clap" if e["kind"].startswith("clap") else e["kind"]
            e["volume"] = round(min(10 ** ((TARGET_DB[fam] - e["rms_db"]) / 20.0), 2.0), 4)
        man["levels_db"] = TARGET_DB
        json.dump(man, open(man_path, "w"), indent=1)
        print(f"re-levelled {len(man['sounds'])} sounds")
        return
    os.makedirs(a.out, exist_ok=True)
    q = 0.35 if a.quick else 1.0
    loop_s = 20.0 if a.quick else 40.0
    nv = lambda d: a.variants or d  # noqa: E731
    plan = []
    for v in range(nv(4)):
        plan.append(("walla_bowl", v, lambda s: build_walla_bowl(s, loop_s, q)))
        plan.append(("walla_concourse", v, lambda s: build_walla_concourse(s, loop_s, q)))
    # one variant per show emitter (sv_crowd_sound.py places 4), so no two emitters ever play the same take at once
    for lvl in ("low", "mid", "high"):
        for v in range(nv(4)):
            plan.append((f"bed_{lvl}", v, lambda s, lvl=lvl: build_bed(s, loop_s * 0.75, lvl, q)))
    for v in range(nv(4)):
        plan.append(("cheer", v, lambda s: build_cheer(s, q)))
        plan.append(("hit", v, lambda s: build_hit(s, q)))
        plan.append(("roar", v, lambda s: build_roar(s, q)))
    for v in range(nv(4)):
        plan.append(("ovation", v, lambda s: build_ovation(s, q)))
    bpms = bpms_from_setlist(a.setlist) if os.path.exists(a.setlist) else []
    for bpm in bpms:
        for v in range(nv(4)):
            plan.append((f"clap_{bpm:g}".replace(".", "p"), v, lambda s, bpm=bpm: build_clap(s, bpm, q)[0]))
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    man_path = os.path.join(a.out, "crowd_sounds.json")
    man = json.load(open(man_path)) if os.path.exists(man_path) and only else {"sounds": {}}
    ve.warmup()
    with Pool(os.cpu_count()) as pool:
        for kind, v, fn in plan:
            if only and kind not in only and kind.split("_")[0] not in only:
                continue
            t = time.time()
            seed = int.from_bytes(kind.encode(), "little") % 100003 * 31 + v * 7919 + 17
            sc = fn(seed)
            y = sc.render(pool)
            name = f"SW_Crowd_{''.join(p.title() for p in kind.split('_'))}_{v + 1:02d}"
            rms = write_wav(os.path.join(a.out, name + ".wav"), y)
            fam_key = "clap" if kind.startswith("clap") else kind
            vol = 10 ** ((TARGET_DB[fam_key] - rms) / 20.0)
            entry = {"file": name + ".wav", "kind": kind, "variant": v + 1, "loop": sc.loop,
                     "seconds": round(len(y) / SR, 4), "volume": round(min(vol, 2.0), 4), "rms_db": round(rms, 2),
                     "people": len(sc.jobs) + sum(len(x) for x in sc.claps.values())}
            if kind.startswith("clap"):
                entry["bpm"] = float(kind.split("_")[1].replace("p", "."))
                entry["bars"] = 8
            man["sounds"][name] = entry
            print(f"{name}: {entry['seconds']:.1f}s, {entry['people']} people/clappers, rms {rms:.1f} dB, "
                  f"volume {entry['volume']}  ({time.time() - t:.0f}s)", flush=True)
    man.update(sample_rate=SR, channels=1, licence="Synthesised by StageVerse (pipeline/audio/crowd_synth.py); no "
               "recordings or samples used. Owned by the project, free to use and ship.",
               levels_db=TARGET_DB)
    json.dump(man, open(man_path, "w"), indent=1)
    print(f"{len(man['sounds'])} sounds -> {man_path}")


if __name__ == "__main__":
    main()
