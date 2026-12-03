"""Small source-filter voice, clap and whistle engine for crowd sound (numba).

Everything the crowd library needs is built from three primitives:
  - voice(): a glottal pulse train (jitter, shimmer, breath) through four time-varying formant resonators plus a
    frication branch, driven by control curves (f0, amplitude, formants, noise). Talking, laughing, "woo", "yeah",
    screams and sing-along vowels are all just different curves into it;
  - claps(): hand claps, each a short noise burst through the clapper's two hand-cavity resonances;
  - whistle(): a two-finger whistle, a breathy sine with a pitch glide.
The control curves run at CTRL_HZ and are interpolated per sample inside the kernels.
"""
import math

import numpy as np
from numba import njit

SR = 48000
CTRL_HZ = 500
STEP = SR // CTRL_HZ   # samples per control frame


@njit(cache=True, fastmath=True)
def _res_coef(f, bw, sr):
    r = math.exp(-math.pi * bw / sr)
    c = -r * r
    b = 2.0 * r * math.cos(2.0 * math.pi * f / sr)
    a = 1.0 - b - c   # unity gain at DC (Klatt)
    return a, b, c


@njit(cache=True, fastmath=True)
def voice(f0, amp, F, B, breath, fric, ffric, seed, oq, jitter=0.012):
    """f0, amp, breath, fric, ffric: control curves (n_ctrl). F, B: (n_ctrl, 4) formant freqs / bandwidths.
    oq: open quotient (0.4 pressed/scream .. 0.7 soft/breathy). Returns n_ctrl * STEP samples."""
    np.random.seed(seed)
    nc = f0.shape[0]
    n = nc * STEP
    out = np.zeros(n)
    phase = np.random.random()
    jit = 0.0
    shim = 1.0
    prev_g = 0.0
    y1 = np.zeros(4)
    y2 = np.zeros(4)
    fy1 = 0.0
    fy2 = 0.0
    fx1 = 0.0
    fx2 = 0.0
    coef = np.zeros((4, 3))
    for k in range(nc - 1):
        for j in range(4):
            a, b, c = _res_coef(F[k, j], B[k, j], SR)
            coef[j, 0] = a
            coef[j, 1] = b
            coef[j, 2] = c
        fbw = 0.35 * ffric[k] + 400.0
        fr_ = math.exp(-math.pi * fbw / SR)
        fb = 2.0 * fr_ * math.cos(2.0 * math.pi * ffric[k] / SR)
        fc = -fr_ * fr_
        fa = 1.0 - fr_   # band-pass with zeros at DC and Nyquist: ~unity gain at the centre
        for s in range(STEP):
            t = s / STEP
            f = f0[k] + (f0[k + 1] - f0[k]) * t
            A = amp[k] + (amp[k + 1] - amp[k]) * t
            br = breath[k] + (breath[k + 1] - breath[k]) * t
            fr = fric[k] + (fric[k + 1] - fric[k]) * t
            # glottal cycle: Rosenberg pulse, per-cycle jitter and shimmer
            phase += f * (1.0 + jit) / SR
            if phase >= 1.0:
                phase -= 1.0
                jit = jitter * (np.random.random() - 0.5) * 2.0
                shim = 1.0 + 0.10 * (np.random.random() - 0.5) * 2.0
            tp = oq * 0.62
            if phase < tp:
                g = 0.5 * (1.0 - math.cos(math.pi * phase / tp))
            elif phase < oq:
                g = math.cos(0.5 * math.pi * (phase - tp) / (oq - tp))
            else:
                g = 0.0
            dg = (g - prev_g) * SR / max(f, 60.0) * 0.1   # radiated (differentiated) flow, pitch-independent level
            prev_g = g
            nz = np.random.random() * 2.0 - 1.0
            src = A * (dg * shim + br * nz * (0.35 + g))
            x = src
            for j in range(4):
                y = coef[j, 0] * x + coef[j, 1] * y1[j] + coef[j, 2] * y2[j]
                y2[j] = y1[j]
                y1[j] = y
                x = y   # cascade (Klatt): the formants multiply
            fx = nz * fr
            fz = fa * (fx - fx2) + fb * fy1 + fc * fy2
            fx2 = fx1
            fx1 = fx
            fy2 = fy1
            fy1 = fz
            out[k * STEP + s] = x + fz * 1.5
    return out


@njit(cache=True, fastmath=True)
def _bp_coef(f, q, sr):
    """Two-pole band-pass with zeros at DC and Nyquist, about unity gain at the centre."""
    r = math.exp(-math.pi * (f / q) / sr)
    return 1.0 - r, 2.0 * r * math.cos(2.0 * math.pi * f / sr), -r * r


@njit(cache=True, fastmath=True)
def claps(out, times, gains, f1, f2, q, decay, seed, crack_gain=0.6):
    """Add hand claps into out (in place). times (samples), gains, f1/f2 (Hz), q, decay (s) per clap.
    A clap: a sharp broadband crack, then the air pocket between the palms ringing at f1 (cupped) and f2 (flat)."""
    np.random.seed(seed)
    n = out.shape[0]
    for i in range(times.shape[0]):
        t0 = int(times[i])
        L = int(decay[i] * SR * 7.0) + 96
        a1, b1, c1 = _bp_coef(f1[i], q[i], SR)
        a2, b2, c2 = _bp_coef(f2[i], q[i] * 0.7, SR)
        x1 = 0.0
        x2 = 0.0
        y11 = 0.0
        y12 = 0.0
        y21 = 0.0
        y22 = 0.0
        hp = 0.0
        for s in range(L):
            idx = (t0 + s) % n            # wraps: loops stay seamless
            e = math.exp(-s / (decay[i] * SR))
            if s < 8:
                e *= s / 8.0
            nz = (np.random.random() * 2.0 - 1.0) * e
            y1 = a1 * (nz - x2) + b1 * y11 + c1 * y12
            y12 = y11
            y11 = y1
            y2 = a2 * (nz - x2) + b2 * y21 + c2 * y22
            y22 = y21
            y21 = y2
            x2 = x1
            x1 = nz
            crack = nz - hp                # first-order high-pass of the burst: the crack
            hp = hp + 0.25 * (nz - hp)
            ec = 1.0 if s < 96 else 0.0
            out[idx] += gains[i] * (2.0 * y1 + 1.2 * y2 + crack_gain * crack * ec)


@njit(cache=True, fastmath=True)
def whistle(f, amp, seed):
    """A whistle from control curves (n_ctrl): breathy sine at f."""
    np.random.seed(seed)
    nc = f.shape[0]
    out = np.zeros(nc * STEP)
    ph = 0.0
    lp = 0.0
    for k in range(nc - 1):
        for s in range(STEP):
            t = s / STEP
            ff = f[k] + (f[k + 1] - f[k]) * t
            A = amp[k] + (amp[k + 1] - amp[k]) * t
            ph += ff / SR
            nz = np.random.random() * 2.0 - 1.0
            lp = lp + 0.2 * (nz - lp)
            out[k * STEP + s] = A * (math.sin(2 * math.pi * ph) * (1.0 + 0.25 * lp) + 0.04 * nz)
    return out


# ---------------- vowels ----------------
# Peterson & Barney (adult male) F1..F3, F4 ~ 3400
VOWELS = {
    "i": (270, 2290, 3010), "I": (390, 1990, 2550), "e": (530, 1840, 2480), "ae": (660, 1720, 2410),
    "a": (730, 1090, 2440), "o": (570, 840, 2410), "U": (440, 1020, 2240), "u": (300, 870, 2240),
    "V": (640, 1190, 2390), "R": (490, 1350, 1690), "ei": (480, 2000, 2600), "ou": (450, 900, 2300),
}
BW = (80.0, 100.0, 150.0, 250.0)


def vowel_formants(v, scale, f0=None):
    f1, f2, f3 = VOWELS[v]
    F = np.array([f1, f2, f3, 3400.0]) * scale
    if f0 is not None:            # high voices (screams): F1 never sits below the pitch
        F[0] = max(F[0], f0 * 1.08)
    return F


def ctrl_len(seconds):
    return int(math.ceil(seconds * CTRL_HZ)) + 2


def smooth(x, ms):
    """Moving-average smoothing of a control curve (ms)."""
    w = max(1, int(ms * CTRL_HZ / 1000.0))
    if w <= 1:
        return x
    k = np.ones(w) / w
    if x.ndim == 1:
        return np.convolve(np.pad(x, (w // 2, w - 1 - w // 2), mode="edge"), k, mode="valid")
    return np.stack([smooth(x[:, j], ms) for j in range(x.shape[1])], axis=1)


def warmup():
    n = 20
    f0 = np.full(n, 120.0)
    a = np.ones(n)
    F = np.tile(np.array([700.0, 1100, 2400, 3400]), (n, 1))
    B = np.tile(np.array(BW), (n, 1))
    voice(f0, a, F, B, a * 0.1, a * 0.0, a * 5000.0, 1, 0.6)
    o = np.zeros(1000)
    claps(o, np.array([10.0]), np.array([1.0]), np.array([1000.0]), np.array([2000.0]), np.array([3.0]), np.array([0.005]), 1, 0.6)
    whistle(f0 * 20, a, 1)
