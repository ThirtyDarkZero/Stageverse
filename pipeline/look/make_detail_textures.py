"""Surface detail for the venue's finishes: one small tiling texture per kind of material.

Every hard surface in the venue is a flat colour with a roughness. Real surfaces are not: concrete is blotchy and
pitted, carpet has pile, wood has grain, marble has veins, brushed metal has streaks. Each texture here carries that
for one kind of material, laid over the surface by world position in Unreal (unreal/Scripts/build_look.py), so no
mesh needs new UVs:

  R  tone: 0.5 leaves the colour alone, darker and lighter break it up (marble: the vein mask, 0 = no vein)
  G  slope of the surface height along u  (0.5 = flat)
  B  slope of the surface height along v  (0.5 = flat)

Writes unreal/SourceArt/Look/T_SV_Detail_<kind>.png (512 x 512, tiles in both directions) and look.json, the table of
kinds (how big a tile is, how strong each effect is) and which finish names get which kind.

    python pipeline/look/make_detail_textures.py [--preview out.png] [--heights dir]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

N = 512
REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Look"

# kind -> tile size in metres, tone break-up, roughness break-up, bump (how the engine uses the texture)
KINDS = {
    "none":     {"tile_m": 1.0, "tone": 0.0,  "rough": 0.0,   "bump": 0.0},
    "concrete": {"tile_m": 2.4, "tone": 0.16, "rough": 0.10,  "bump": 0.35},
    "plaster":  {"tile_m": 1.2, "tone": 0.05, "rough": 0.05,  "bump": 0.16},
    "carpet":   {"tile_m": 0.5, "tone": 0.24, "rough": 0.03,  "bump": 0.80},
    "fabric":   {"tile_m": 0.16, "tone": 0.14, "rough": 0.04, "bump": 0.55},
    "leather":  {"tile_m": 0.35, "tone": 0.10, "rough": 0.10, "bump": 0.45},
    "wood":     {"tile_m": 1.2, "tone": 0.30, "rough": 0.08,  "bump": 0.14},
    "marble":   {"tile_m": 2.6, "tone": 0.0,  "rough": 0.0,   "bump": 0.0, "accent": 0.75},
    "brushed":  {"tile_m": 0.4, "tone": 0.05, "rough": 0.10,  "bump": 0.10},
    "polished": {"tile_m": 0.9, "tone": 0.02, "rough": 0.05,  "bump": 0.0},
    "tile":     {"tile_m": 1.2, "tone": 0.22, "rough": -0.18, "bump": 0.50},
    "plastic":  {"tile_m": 0.25, "tone": 0.03, "rough": 0.05, "bump": 0.10},
    # the building itself: cast concrete in formwork panels with joints, tie holes and run-off stains, and seamed
    # metal cladding. "macro" lays the same texture on again 13 times larger, so a whole stand is not one even tone
    "precast":  {"tile_m": 4.8, "tone": 0.30, "rough": 0.12,  "bump": 0.60, "macro": 0.22},
    "panel":    {"tile_m": 2.4, "tone": 0.22, "rough": 0.10,  "bump": 0.45, "macro": 0.10},
    "paint":    {"tile_m": 1.6, "tone": 0.07, "rough": 0.08,  "bump": 0.08, "macro": 0.08},
}
# The stadium's own shell (the purchased model's parts) comes into Unreal with one flat colour per material and no
# surface at all. build_look.py gives each part's materials a finish from this table:
# (part of the venue, the model's material name, our name for the finish, kind, colour, roughness, metallic)
SHELL = [
    ("Bowl", "Sofi_stadium_B_C_Gray", "BowlConcrete", "precast", (0.40, 0.39, 0.375), 0.84, 0.0),
    ("Bowl", "Sofi_stadium_", "BowlConcrete", "precast", (0.40, 0.39, 0.375), 0.84, 0.0),
    ("Bowl", "Sofi_stadium_B_C_Gray.001", "BowlSealed", "concrete", (0.20, 0.20, 0.205), 0.70, 0.0),
    ("Bowl", "Sofi_stadium_B_C_Gray.002", "BowlSealed", "concrete", (0.20, 0.20, 0.205), 0.70, 0.0),
    ("Bowl", "Sofi_stadium_B_C_Gray.003", "BowlSealed", "concrete", (0.20, 0.20, 0.205), 0.70, 0.0),
    ("Bowl", "Sofi_stadium_Matle", "BowlMetal", "brushed", (0.60, 0.60, 0.61), 0.38, 0.9),
    ("BowlFrame", "Sofi_stadium_B_C_", "FramePaint", "paint", (0.020, 0.036, 0.052), 0.42, 0.0),
    ("BowlFrame", "Material_#431", "FramePrecast", "precast", (0.52, 0.515, 0.50), 0.80, 0.0),
    ("BowlFrame", "Sofi_stadium_B_C_White", "FrameWhite", "paint", (0.70, 0.70, 0.68), 0.50, 0.0),
    ("BowlFrame", "Material_#689", "FramePanel", "panel", (0.022, 0.038, 0.055), 0.30, 0.25),
    ("BowlFrame", "Material.001", "LedCabinet", "plastic", (0.012, 0.012, 0.014), 0.42, 0.0),
    ("Canopy", "Sofi_stadium_B_C_Gray", "RoofSteel", "paint", (0.50, 0.51, 0.52), 0.48, 0.0),
    ("Canopy", "Sofi_stadium_", "RoofConcrete", "precast", (0.40, 0.39, 0.375), 0.84, 0.0),
    ("CanopyBody", "Sofi_stadium_Pattern", "RoofPanel", "panel", (0.24, 0.245, 0.25), 0.46, 0.35),
    ("CanopyFrame", "Sofi_stadium_Clading", "RoofCladding", "panel", (0.19, 0.195, 0.20), 0.50, 0.35),
    ("CenterBoard", "Sofi_stadium_Material_Smart", "LedCabinet", "plastic", (0.012, 0.012, 0.014), 0.42, 0.0),
    ("InteriorStructure", "Sofi_stadium_B_C_Gray", "InnerConcrete", "precast", (0.38, 0.375, 0.36), 0.84, 0.0),
    ("InteriorStructure", "Sofi_stadium_B_C_Balak", "InnerBlack", "paint", (0.020, 0.020, 0.022), 0.55, 0.0),
]
# which finish gets which kind. SKIP: names (regular expressions, case kept) that stay as they are: the car has its
# own paint, glass and lights are not surfaces of this kind. RULES: the first word found in the lower-cased name wins.
SKIP = (r"Car[A-Z]", "Mirror", "Glass", "Bottle", r"L[Ee][Dd]", "Glow", "Screen", "Lens", "Beam", "Tape", "Hedge", "Soil",
        "Bulb")
RULES = [
    ("marble", "marble"), ("stone", "marble"), ("obsfloor", "marble"),
    ("storefloor", "concrete"), ("concrete", "concrete"), ("ballast", "concrete"), ("planter", "concrete"),
    ("carpet", "carpet"),
    ("velvet", "fabric"), ("upholstery", "fabric"), ("fabric", "fabric"), ("drape", "fabric"), ("skirt", "fabric"),
    ("rope", "fabric"),
    ("leather", "leather"),
    ("wood", "wood"), ("luxwall", "wood"),
    ("tile", "tile"),
    ("steel", "brushed"), ("alumin", "brushed"), ("duct", "brushed"), ("chain", "brushed"), ("frame", "brushed"),
    ("grille", "brushed"),
    ("gold", "polished"), ("chrome", "polished"), ("gloss", "polished"), ("fascia", "polished"),
    ("porcelain", "polished"),
    ("plaster", "plaster"), ("wall", "plaster"), ("ceiling", "plaster"), ("white", "plaster"), ("charcoal", "plaster"),
    ("plastic", "plastic"), ("console", "plastic"), ("motor", "plastic"), ("pabox", "plastic"), ("fixture", "plastic"),
    ("lid", "plastic"), ("brand", "plastic"), ("kiosk", "plastic"), ("band", "plastic"), ("black", "plastic"),
    ("rubber", "plastic"), ("deck", "plastic"), ("cableramp", "plastic"),
]


def spectrum_noise(rng, shape_fn):
    """Tiling noise: white noise shaped in the frequency domain (periodic by construction), scaled to 0..1."""
    fy = np.fft.fftfreq(N)[:, None] * N
    fx = np.fft.fftfreq(N)[None, :] * N
    amp = shape_fn(fx, fy)
    amp[0, 0] = 0.0
    spec = amp * np.exp(2j * np.pi * rng.random((N, N)))
    img = np.fft.ifft2(spec).real
    lo, hi = np.percentile(img, (0.5, 99.5))
    return np.clip((img - lo) / (hi - lo), 0.0, 1.0)


def fractal(rng, beta, f_lo=1.0, f_hi=N / 2):
    def shape(fx, fy):
        f = np.hypot(fx, fy)
        return np.where((f >= f_lo) & (f <= f_hi), 1.0 / np.maximum(f, 1.0) ** beta, 0.0)
    return spectrum_noise(rng, shape)


def streaks(rng, along, f_across=(20, 200), f_along=6.0, beta=0.6):
    """Noise drawn out along one direction ("u" or "v"): grain, brushing."""
    def shape(fx, fy):
        fa, fc = (fx, fy) if along == "u" else (fy, fx)
        band = (np.abs(fc) >= f_across[0]) & (np.abs(fc) <= f_across[1]) & (np.abs(fa) <= f_along)
        return np.where(band, 1.0 / np.maximum(np.abs(fc), 1.0) ** beta, 0.0)
    return spectrum_noise(rng, shape)


def blur(a, r):
    """Periodic box blur, twice (close to a Gaussian)."""
    for _ in range(2):
        for ax in (0, 1):
            c = np.cumsum(np.concatenate([a, a, a], axis=ax), axis=ax)
            hi = np.take(c, np.arange(N + r, 2 * N + r), axis=ax)
            lo = np.take(c, np.arange(N - r - 1, 2 * N - r - 1), axis=ax)
            a = (hi - lo) / (2 * r + 1)
    return a


def cells(rng, n):
    """Periodic Voronoi: distance to the nearest and second nearest of n points -> (f1, f2, id of the nearest)."""
    pts = rng.random((n, 2)) * N
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float32)
    f1 = np.full((N, N), 1e9, np.float32)
    f2 = np.full((N, N), 1e9, np.float32)
    idx = np.zeros((N, N), np.int32)
    for i, (px, py) in enumerate(pts):
        dx = np.abs(xx - px)
        dy = np.abs(yy - py)
        d = np.hypot(np.minimum(dx, N - dx), np.minimum(dy, N - dy))
        closer = d < f1
        f2 = np.where(closer, f1, np.minimum(f2, d))
        idx = np.where(closer, i, idx)
        f1 = np.where(closer, d, f1)
    return f1, f2, idx


def make(kind):
    """-> (tone 0..1, height 0..1, slope gain)"""
    rng = np.random.default_rng(abs(hash(kind)) % (2 ** 31) if False else sum(map(ord, kind)) * 7919)
    flat = np.full((N, N), 0.5)
    if kind == "none":
        return flat, flat, 0.0
    if kind == "concrete":
        blotch = fractal(rng, 2.3, 1, 24)
        fine = fractal(rng, 0.6, 30, 200)
        pits = blur((rng.random((N, N)) > 0.9985).astype(float), 1)
        pits = np.clip(pits / pits.max(), 0, 1)
        tone = np.clip(0.5 + 0.75 * (blotch - 0.5) + 0.22 * (fine - 0.5) - 0.5 * pits, 0, 1)
        return tone, np.clip(0.55 + 0.35 * (fine - 0.5) - 0.9 * pits, 0, 1), 5.0
    if kind == "plaster":
        peel = fractal(rng, 0.9, 14, 90)
        tone = np.clip(0.5 + 0.8 * (fractal(rng, 2.4, 1, 10) - 0.5), 0, 1)
        return tone, peel, 3.0
    if kind == "carpet":
        pile = fractal(rng, 0.2, 50, 250)
        clump = fractal(rng, 1.4, 6, 50)
        tone = np.clip(0.5 + 0.7 * (pile - 0.5) + 0.5 * (clump - 0.5), 0, 1)
        return tone, np.clip(0.6 * pile + 0.4 * clump, 0, 1), 5.0
    if kind == "fabric":
        t = np.arange(N) / N * 2 * np.pi * 32
        warp, weft = np.abs(np.sin(t))[None, :], np.abs(np.sin(t))[:, None]
        over = (np.sin(t)[None, :] * np.sin(t)[:, None]) > 0
        h = np.where(over, warp ** 0.6, weft ** 0.6) * 0.8 + 0.2 * fractal(rng, 0.5, 40, 250)
        tone = np.clip(0.5 + 0.9 * (h - h.mean()) + 0.3 * (fractal(rng, 2.0, 1, 12) - 0.5), 0, 1)
        return tone, np.clip(h, 0, 1), 2.2
    if kind == "leather":
        f1, f2, idx = cells(rng, 520)
        crease = np.clip((f2 - f1) / 5.0, 0, 1) ** 0.5
        tint = rng.random(520)[idx]
        tone = np.clip(0.5 + 0.35 * (tint - 0.5) + 0.5 * (crease - 0.85) + 0.3 * (fractal(rng, 2.2, 1, 10) - 0.5), 0, 1)
        return tone, blur(crease, 1), 3.0
    if kind == "wood":
        # grain runs along v (up a wall): bands across u, bent a little by slow noise, with fine pores
        bend = blur(fractal(rng, 2.2, 1, 6), 2)
        u = np.arange(N)[None, :] / N
        bands = 0.5 + 0.5 * np.sin(2 * np.pi * (9 * u + 2.2 * bend)) * np.sin(2 * np.pi * (4 * u + 1.3 * bend) + 1.0)
        grain = streaks(rng, "v", (24, 220), 5.0)
        tone = np.clip(0.5 + 0.55 * (bands - 0.5) + 0.6 * (grain - 0.5), 0, 1)
        return tone, grain, 2.0
    if kind == "marble":
        a = fractal(rng, 2.4, 1, 14)
        b = fractal(rng, 2.0, 2, 30)
        warp = a + 0.25 * b
        main = np.clip(1.0 - np.abs(warp - 0.62) / 0.022, 0, 1) ** 1.6
        c = fractal(rng, 2.2, 1, 10)
        thin = np.clip(1.0 - np.abs(warp * 0.6 + c * 0.4 - 0.47) / 0.008, 0, 1) ** 2.0 * 0.3 * np.clip((a - 0.35) * 4, 0, 1)
        cloud = np.clip((fractal(rng, 2.6, 1, 8) - 0.6) * 0.3, 0, 0.06)
        return np.clip(np.maximum(main, thin) + cloud, 0, 1), flat, 0.0
    if kind == "brushed":
        s = streaks(rng, "u", (30, 250), 3.0, beta=0.3)
        return np.clip(0.5 + 0.9 * (s - 0.5), 0, 1), s, 1.6
    if kind == "polished":
        smudge = fractal(rng, 2.0, 2, 30)
        wipe = streaks(rng, "u", (6, 40), 4.0, beta=1.0)
        return np.clip(0.5 + 0.7 * (smudge - 0.5) + 0.4 * (wipe - 0.5), 0, 1), flat, 0.0
    if kind == "tile":
        # 2 x 2 tiles with grout: darker, rougher, sunk
        g = 5
        x = np.arange(N) % (N // 2)
        edge = np.minimum(x, N // 2 - 1 - x)
        d = np.minimum(edge[None, :], edge[:, None]).astype(float)
        body = np.clip((d - g * 0.5) / 4.0, 0, 1)
        ty, tx = np.mgrid[0:N, 0:N] // (N // 2)
        tint = np.array([[0.50, 0.56], [0.58, 0.47]])[ty, tx]
        tone = body * (tint + 0.12 * (fractal(rng, 1.8, 2, 40) - 0.5)) + (1 - body) * 0.12
        return np.clip(tone, 0, 1), blur(body, 1), 3.0
    if kind == "plastic":
        pebble = fractal(rng, 0.3, 40, 160)
        tone = np.clip(0.5 + 0.5 * (fractal(rng, 2.0, 1, 12) - 0.5) + 0.2 * (pebble - 0.5), 0, 1)
        return tone, pebble, 2.5
    if kind == "precast":
        # formwork panels 2.4 m x 1.2 m (2 x 4 to the tile), each cast a slightly different grey, a sunk joint
        # between them, four tie holes a panel, bug holes, and stains that run down from the joints
        pw, ph = N // 2, N // 4
        yy, xx = np.mgrid[0:N, 0:N]
        tint = (rng.random((4, 2)) - 0.5)[yy // ph, xx // pw]
        dx, dy = np.minimum(xx % pw, pw - 1 - xx % pw), np.minimum(yy % ph, ph - 1 - yy % ph)
        joint = np.clip(1.0 - np.minimum(dx, dy) / 1.6, 0, 1)
        ties = np.zeros((N, N))
        for fy in (0.25, 0.75):
            for fx in (0.2, 0.8):
                cx, cy = (xx % pw) - fx * pw, (yy % ph) - fy * ph
                ties = np.maximum(ties, np.clip(1.0 - np.hypot(cx, cy) / 2.6, 0, 1))
        blotch = fractal(rng, 2.3, 1, 20)
        fine = fractal(rng, 0.6, 30, 200)
        pits = blur((rng.random((N, N)) > 0.9988).astype(float), 1)
        pits = np.clip(pits / pits.max(), 0, 1)
        runs = streaks(rng, "v", (10, 90), 2.0, beta=0.9)                 # streaks down the face
        below = np.clip(1.0 - (yy % ph) / (ph * 0.55), 0, 1)             # strongest just under a joint
        stain = np.clip(runs - 0.52, 0, 1) * below * 1.6
        tone = 0.5 + 0.34 * tint + 0.5 * (blotch - 0.5) + 0.16 * (fine - 0.5) - 0.42 * joint - 0.5 * ties \
            - 0.45 * pits - 0.5 * stain
        height = 0.6 + 0.25 * (fine - 0.5) - 0.55 * joint - 0.6 * ties - 0.7 * pits
        return np.clip(tone, 0, 1), np.clip(height, 0, 1), 4.0
    if kind == "panel":
        # metal cladding: standing seams every 0.6 m, a cross joint every 2.4 m, a little oil-canning in each tray
        sw = N // 4
        yy, xx = np.mgrid[0:N, 0:N]
        seam = np.clip(1.0 - np.minimum(xx % sw, sw - 1 - xx % sw) / 2.2, 0, 1)
        cross = np.clip(1.0 - np.minimum(yy, N - 1 - yy) / 1.4, 0, 1)
        tray = (rng.random(4) - 0.5)[xx // sw]
        can = blur(fractal(rng, 2.6, 1, 6), 3)
        grain = streaks(rng, "v", (40, 250), 3.0, beta=0.3)
        tone = 0.5 + 0.28 * tray + 0.35 * (can - 0.5) + 0.25 * (grain - 0.5) - 0.45 * seam - 0.35 * cross
        height = 0.5 + 0.5 * (can - 0.5) + 0.45 * seam - 0.4 * cross
        return np.clip(tone, 0, 1), np.clip(height, 0, 1), 3.0
    if kind == "paint":
        # paint on steel or block: almost even, a soft mottle, a few runs and scuffs
        mottle = fractal(rng, 2.2, 1, 16)
        orange = fractal(rng, 0.4, 40, 180)
        runs = streaks(rng, "v", (8, 60), 2.0, beta=1.0)
        tone = np.clip(0.5 + 0.6 * (mottle - 0.5) + 0.12 * (orange - 0.5) - 0.35 * np.clip(runs - 0.6, 0, 1), 0, 1)
        return tone, orange, 1.5
    raise KeyError(kind)


def pack(tone, height, gain):
    du = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 0.5
    dv = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 0.5
    g = np.clip(0.5 - 0.5 * gain * du, 4 / 255, 251 / 255)
    b = np.clip(0.5 - 0.5 * gain * dv, 4 / 255, 251 / 255)
    return (np.stack([tone, g, b], -1) * 255.0 + 0.5).astype(np.uint8)


def shade(rgb, base, k):
    """How the kind reads on a surface: the tone on a base colour, lit from the upper left (for the preview)."""
    t = rgb[..., 0] / 255.0
    nx, ny = (rgb[..., 1] / 255.0 - 0.5) * 2 * k["bump"], (rgb[..., 2] / 255.0 - 0.5) * 2 * k["bump"]
    n = np.stack([nx, ny, np.ones_like(nx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    lit = np.clip(n @ np.array([0.45, 0.45, 0.77]), 0, 1)
    col = np.array(base)[None, None, :] * (1 + k["tone"] * (2 * t - 1))[..., None]
    if k.get("accent"):
        col = col * (1 - k["accent"] * t)[..., None] + np.array([0.85, 0.72, 0.5]) * (k["accent"] * t)[..., None]
    spec = np.clip(n @ np.array([0.2, 0.5, 0.84]), 0, 1) ** 40 * (0.5 - k["rough"] * (2 * t - 1)) * 0.5
    out = col * (0.35 + 0.75 * lit)[..., None] + spec[..., None]
    return (np.clip(out, 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)


BASES = {"concrete": (0.3, 0.3, 0.29), "plaster": (0.62, 0.6, 0.56), "carpet": (0.12, 0.1, 0.09), "fabric": (0.52, 0.47, 0.4),
         "precast": (0.40, 0.39, 0.375), "panel": (0.24, 0.245, 0.25), "paint": (0.50, 0.51, 0.52),
         "leather": (0.2, 0.1, 0.05), "wood": (0.2, 0.11, 0.055), "marble": (0.02, 0.02, 0.024), "brushed": (0.55, 0.55, 0.56),
         "polished": (0.8, 0.58, 0.27), "tile": (0.42, 0.41, 0.39), "plastic": (0.1, 0.1, 0.11), "none": (0.5, 0.5, 0.5)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview", default="")
    ap.add_argument("--heights", default="", help="also write each kind's height map here (for offline previews)")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    tiles = []
    for kind, k in KINDS.items():
        tone, height, gain = make(kind)
        rgb = pack(tone, height, gain)
        Image.fromarray(rgb, "RGB").save(OUT / f"T_SV_Detail_{kind}.png", optimize=True)
        if a.heights:
            Path(a.heights).mkdir(parents=True, exist_ok=True)
            Image.fromarray((np.clip(height, 0, 1) * 255).astype(np.uint8), "L").save(Path(a.heights) / f"{kind}.png")
        tiles.append(shade(np.tile(rgb, (1, 1, 1)), BASES[kind], k))
        print(f"{kind}: tone {tone.min():.2f}..{tone.max():.2f} mean {tone.mean():.2f}; "
              f"slope {np.abs(rgb[..., 1:].astype(float) / 255 - 0.5).mean() * 2:.3f}")
    table = {"note": "Surface detail kinds for build_look.py. Made by pipeline/look/make_detail_textures.py.",
             "kinds": {k: dict(v, tex=f"T_SV_Detail_{k}") for k, v in KINDS.items()},
             "skip": list(SKIP), "rules": [list(r) for r in RULES],
             "shell": [{"part": pt, "slot": sl, "name": nm, "kind": kd, "color": list(col), "roughness": ro, "metallic": me}
                       for pt, sl, nm, kd, col, ro, me in SHELL]}
    (OUT / "look.json").write_text(json.dumps(table, indent=1) + "\n")
    if a.preview:
        cols = 4
        rows = (len(tiles) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * (N + 8) + 8, rows * (N + 8) + 8), (10, 10, 10))
        for i, t in enumerate(tiles):
            sheet.paste(Image.fromarray(t, "RGB"), (8 + (i % cols) * (N + 8), 8 + (i // cols) * (N + 8)))
        sheet.save(a.preview)
    print(f"{len(KINDS)} detail textures -> {OUT}")


if __name__ == "__main__":
    main()
