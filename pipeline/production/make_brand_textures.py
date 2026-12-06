"""StageVerse branding for the production's printed panels (front of house, barricade jackets).

  T_Prod_BrandBanner.png   4:1, the wordmark between two laser marks: repeats along the banner round the FOH roof
  T_Prod_BrandScrim.png    2:1, the mark over the wordmark: barricade jackets and the FOH walls
The brand as approved 2026-11-24: Blackout ground, Wheatpaste type, Riot Red, Laser Ice; the mark is the V as a fan of
laser beams from a red emitter on the floor. Run with any Python that has Pillow:
    python3 pipeline/production/make_brand_textures.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "unreal/SourceArt/Production/Textures"
BLACK, PAPER, RED, ICE = (8, 8, 8), (241, 238, 232), (255, 31, 46), (168, 232, 255)
FONT = "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf"
MONO = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf"
S = 2  # supersample


def wordmark(height, stretch=1.28):
    """STAGEVERSE in the wide wordmark cut, the V in red -> RGBA image `height` pixels high."""
    f = ImageFont.truetype(FONT, int(height * 1.32))
    parts = (("STAGE", PAPER), ("V", RED), ("ERSE", PAPER))
    widths = [f.getlength(t) for t, _ in parts]
    track = height * 0.035
    w = int(sum(widths) + track * 9 + 8)
    im = Image.new("RGBA", (w, int(height * 1.6)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 4
    for t, col in parts:
        for ch in t:
            d.text((x, 0), ch, font=f, fill=col + (255,))
            x += f.getlength(ch) + track
    box = im.getbbox()
    im = im.crop(box)
    return im.resize((int(im.width * stretch * height / im.height), int(height)), Image.LANCZOS)


def mark(size):
    """The laser fan: beams of Laser Ice opening upward from a red emitter."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d, g = ImageDraw.Draw(im), ImageDraw.Draw(glow)
    ox, oy = size / 2, size * 0.90
    for k in range(7):
        t = (k - 3) / 3.0
        ex, ey = ox + t * size * 0.46, size * 0.06 + abs(t) * size * 0.10
        wdt = max(2, int(size * (0.030 if k in (0, 6) else 0.014)))
        g.line((ox, oy, ex, ey), fill=ICE + (150,), width=wdt * 3)
        d.line((ox, oy, ex, ey), fill=ICE + (255,), width=wdt)
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.03))
    r = size * 0.065
    d.ellipse((ox - r, oy - r, ox + r, oy + r), fill=RED + (255,))
    d.rectangle((ox - r * 2.4, oy + r * 0.6, ox + r * 2.4, oy + r * 1.25), fill=RED + (255,))
    return Image.alpha_composite(glow, im)


def weave(im, amount=10):
    """Printed mesh: a faint weave so the panel does not read as a flat graphic up close."""
    import random
    rng = random.Random(3)
    px = im.load()
    for y in range(im.height):
        for x in range(im.width):
            k = (1 if (x // S + y // S) % 2 else -1) * amount // 2 + rng.randint(-amount // 3, amount // 3)
            r, g, b = px[x, y][:3]
            px[x, y] = (max(0, min(255, r + k)), max(0, min(255, g + k)), max(0, min(255, b + k)))
    return im


def banner():
    W, H = 2048 * S, 512 * S
    im = Image.new("RGBA", (W, H), BLACK + (255,))
    wm = wordmark(int(H * 0.40))
    mk = mark(int(H * 0.62))
    room = int(W * 0.90) - mk.width - int(H * 0.12)
    if wm.width > room:                                   # the banner repeats: the whole word has to fit one tile
        wm = wm.resize((room, int(wm.height * room / wm.width)), Image.LANCZOS)
    total = mk.width + int(H * 0.12) + wm.width
    x = (W - total) // 2
    im.alpha_composite(mk, (x, int(H * 0.17)))
    im.alpha_composite(wm, (x + mk.width + int(H * 0.12), int(H * 0.47) - wm.height // 2))
    d = ImageDraw.Draw(im)
    d.rectangle((0, H - int(H * 0.07), W, H), fill=RED + (255,))
    d.rectangle((0, 0, W, int(H * 0.018)), fill=ICE + (255,))
    f = ImageFont.truetype(MONO, int(H * 0.075))
    d.text((x + mk.width + int(H * 0.13), int(H * 0.74)), "LIVE  /  FRONT OF HOUSE  /  SV-001", font=f, fill=(150, 148, 144, 255))
    return weave(im.convert("RGB")).resize((W // S, H // S), Image.LANCZOS)


def scrim():
    W, H = 1024 * S, 512 * S
    im = Image.new("RGBA", (W, H), BLACK + (255,))
    mk = mark(int(H * 0.50))
    wm = wordmark(int(H * 0.17))
    if wm.width > W * 0.86:
        wm = wm.resize((int(W * 0.86), int(wm.height * W * 0.86 / wm.width)), Image.LANCZOS)
    im.alpha_composite(mk, ((W - mk.width) // 2, int(H * 0.08)))
    im.alpha_composite(wm, ((W - wm.width) // 2, int(H * 0.64)))
    d = ImageDraw.Draw(im)
    d.rectangle((0, H - int(H * 0.06), W, H), fill=RED + (255,))
    return weave(im.convert("RGB")).resize((W // S, H // S), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    banner().save(OUT / "T_Prod_BrandBanner.png", optimize=True)
    scrim().save(OUT / "T_Prod_BrandScrim.png", optimize=True)
    print("wrote", OUT / "T_Prod_BrandBanner.png", OUT / "T_Prod_BrandScrim.png")


if __name__ == "__main__":
    main()
