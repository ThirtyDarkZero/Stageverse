"""Textures for the stadium show floor: interlocking grey turf-protection panels (1 m squares), like the floor in the
reference photos. One tile = 2 x 2 m (four panels), 2048 px (about 1 mm per pixel).

Writes T_Prod_FloorPanel_{BaseColor,Normal,Roughness}.png into unreal/SourceArt/Production/Textures.
    python3 pipeline/production/make_floor_textures.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
N = 2048
PANEL = N // 2  # px per 1 m panel


def noise(n, scale, seed):
    """Smooth value noise in [0, 1] at a given feature size (px), tiling."""
    rng = np.random.default_rng(seed)
    g = max(2, n // scale)
    grid = rng.random((g, g))
    x = np.linspace(0, g, n, endpoint=False)
    i0 = np.floor(x).astype(int) % g
    i1 = (i0 + 1) % g
    f = x - np.floor(x)
    f = f * f * (3 - 2 * f)
    a = grid[i0][:, i0] * (1 - f)[None, :] + grid[i0][:, i1] * f[None, :]
    b = grid[i1][:, i0] * (1 - f)[None, :] + grid[i1][:, i1] * f[None, :]
    return a * (1 - f)[:, None] + b * f[:, None]


def main() -> None:
    out = REPO / "unreal/SourceArt/Production/Textures"
    out.mkdir(parents=True, exist_ok=True)
    y, x = np.mgrid[0:N, 0:N]
    px, py = x % PANEL, y % PANEL
    edge = np.minimum(np.minimum(px, PANEL - 1 - px), np.minimum(py, PANEL - 1 - py)).astype(float)
    # height: seam groove (6 mm), bevel, a moulded diamond grip pattern every 40 mm, slight panel warp
    h = np.clip(edge / 10.0, 0, 1)
    grip = (np.abs(((px + py) % 40) - 20) < 3) | (np.abs(((px - py) % 40) - 20) < 3)
    h = h * (0.85 + 0.15 * grip)
    pid = (x // PANEL) + 2 * (y // PANEL)
    warp = noise(N, 512, 7) * 0.08
    h = h + warp
    # normal from height
    dx = np.roll(h, -1, 1) - np.roll(h, 1, 1)
    dy = np.roll(h, -1, 0) - np.roll(h, 1, 0)
    k = 2.5
    nrm = np.dstack([-dx * k, dy * k, np.ones_like(h)])
    nrm /= np.linalg.norm(nrm, axis=2, keepdims=True)
    Image.fromarray(((nrm * 0.5 + 0.5) * 255).astype(np.uint8)).save(out / "T_Prod_FloorPanel_Normal.png")
    # colour: cool light grey plastic, each panel a touch different, scuffs and dirt in the seams
    base = np.array([0.46, 0.47, 0.48])
    tint = (np.array([0.0, 0.012, -0.008, 0.006])[pid % 4])[..., None]
    dirt = noise(N, 128, 3) * 0.06 + noise(N, 32, 5) * 0.03
    seam = np.clip(1 - edge / 6.0, 0, 1) * 0.25
    scuff = np.clip(noise(N, 24, 11) - 0.75, 0, 1) * 0.08  # soft scuffs
    col = base[None, None, :] + tint - (dirt + seam + scuff)[..., None]
    srgb = np.clip(col, 0, 1) ** (1 / 2.2)
    Image.fromarray((srgb * 255).astype(np.uint8)).save(out / "T_Prod_FloorPanel_BaseColor.png")
    rough = np.clip(0.62 + noise(N, 64, 13) * 0.18 - grip * 0.05 + seam * 0.3, 0, 1)
    Image.fromarray((rough * 255).astype(np.uint8)).save(out / "T_Prod_FloorPanel_Roughness.png")
    print(f"floor textures -> {out}")


if __name__ == "__main__":
    main()
