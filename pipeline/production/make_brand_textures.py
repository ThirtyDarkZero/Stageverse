"""StageVerse branding for the production's printed panels (front of house, barricade jackets).

  T_Prod_BrandBanner.png   4:1, the wordmark between two laser marks: repeats along the banner round the FOH roof
  T_Prod_BrandScrim.png    2:1, the mark over the wordmark: barricade jackets and the FOH walls
  T_Prod_BrandVIP.png      4:1, the wordmark with VIP in red: the VIP riser's fascia, bar and entrance header
  T_Prod_BrandCase.png     road case stencils, 2 columns x 4 rows of 2:1 labels: the wordmark sprayed in white over
                           a department line (AUDIO, LIGHTING, VIDEO, RIGGING, WARDROBE, BACKLINE, PRODUCTION, FX)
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


def vip():
    """The VIP riser's print: the mark, the wordmark, and VIP in a red block."""
    W, H = 2048 * S, 512 * S
    im = Image.new("RGBA", (W, H), BLACK + (255,))
    mk = mark(int(H * 0.60))
    wm = wordmark(int(H * 0.34))
    f = ImageFont.truetype(FONT, int(H * 0.40))
    vw = int(f.getlength("VIP"))
    pad = int(H * 0.10)
    room = int(W * 0.92) - mk.width - vw - pad * 5
    if wm.width > room:
        wm = wm.resize((room, int(wm.height * room / wm.width)), Image.LANCZOS)
    total = mk.width + pad + wm.width + pad * 2 + vw + pad * 2
    x = (W - total) // 2
    im.alpha_composite(mk, (x, int(H * 0.18)))
    x += mk.width + pad
    im.alpha_composite(wm, (x, int(H * 0.47) - wm.height // 2))
    x += wm.width + pad * 2
    d = ImageDraw.Draw(im)
    d.rectangle((x, int(H * 0.24), x + vw + pad * 2, int(H * 0.70)), fill=RED + (255,))
    box = d.textbbox((0, 0), "VIP", font=f)
    d.text((x + pad - box[0], int(H * 0.47) - (box[1] + box[3]) // 2), "VIP", font=f, fill=BLACK + (255,))
    d.rectangle((0, H - int(H * 0.07), W, H), fill=RED + (255,))
    d.rectangle((0, 0, W, int(H * 0.018)), fill=ICE + (255,))
    fm = ImageFont.truetype(MONO, int(H * 0.07))
    d.text((int(W * 0.04) + mk.width, int(H * 0.76)), "HOSPITALITY  /  GUESTS OF THE HOUSE  /  SV-VIP", font=fm, fill=(150, 148, 144, 255))
    return weave(im.convert("RGB")).resize((W // S, H // S), Image.LANCZOS)


CASE_DEPTS = ("AUDIO", "LIGHTING", "VIDEO", "RIGGING", "WARDROBE", "BACKLINE", "PRODUCTION", "FX")
CASE_GROUND = (9, 9, 10)     # the case's black laminate, so the label panel disappears into the case face


def case_labels():
    """Road case stencils: white spray paint on black laminate, a little uneven like a real stencil, each with a
    department line and a case number. 2 columns x 4 rows; label k sits at column k % 2, row k // 2 from the top."""
    import random
    cw, chh = 1024 * S, 512 * S
    im = Image.new("RGBA", (cw * 2, chh * 4), CASE_GROUND + (255,))
    rng = random.Random(85)
    for k, dept in enumerate(CASE_DEPTS):
        cell = Image.new("RGBA", (cw, chh), (0, 0, 0, 0))
        wm = wordmark(int(chh * 0.26))
        if wm.width > cw * 0.84:
            wm = wm.resize((int(cw * 0.84), int(wm.height * cw * 0.84 / wm.width)), Image.LANCZOS)
        white = Image.new("RGBA", wm.size, PAPER + (255,))          # one colour of paint: the stencil is all white
        white.putalpha(wm.getchannel("A"))
        cell.alpha_composite(white, ((cw - wm.width) // 2, int(chh * 0.20)))
        d = ImageDraw.Draw(cell)
        f = ImageFont.truetype(MONO, int(chh * 0.15))
        line = f"{dept}  {k * 7 + 3:02d}"
        tw = f.getlength(line)
        d.text(((cw - tw) / 2, int(chh * 0.56)), line, font=f, fill=PAPER + (255,))
        d.rectangle((int(cw * 0.08), int(chh * 0.50), int(cw * 0.92), int(chh * 0.515)), fill=RED + (255,))
        f2 = ImageFont.truetype(MONO, int(chh * 0.07))
        note = "THIS SIDE UP   /   FRAGILE   /   TOUR PROPERTY"
        d.text(((cw - f2.getlength(note)) / 2, int(chh * 0.80)), note, font=f2, fill=(190, 188, 182, 255))
        # stencil wear: thin the paint unevenly
        a = cell.getchannel("A")
        noise = Image.effect_noise((cw // 8, chh // 8), 60).resize((cw, chh), Image.BILINEAR)
        a = Image.composite(a, Image.new("L", a.size, 0), noise.point(lambda v: 255 if v > 86 + rng.randint(-4, 4) else 150))
        cell.putalpha(a.filter(ImageFilter.GaussianBlur(S * 0.6)))
        im.alpha_composite(cell, ((k % 2) * cw, (k // 2) * chh))
    return im.convert("RGB").resize((cw * 2 // S, chh * 4 // S), Image.LANCZOS)


SIGNS = (("GATE A", "ENTRY  /  ALL TICKETS", "gate"), ("GATE B", "ENTRY  /  ALL TICKETS", "gate"),
         ("GATE C", "ENTRY  /  ALL TICKETS", "gate"), ("GATE D", "ENTRY  /  ALL TICKETS", "gate"),
         ("GATE E", "ENTRY  /  ALL TICKETS", "gate"), ("GATE F", "ENTRY  /  ALL TICKETS", "gate"),
         ("BAG CHECK", "CLEAR BAGS ONLY  /  ALL BAGS ARE SEARCHED", "plain"),
         ("TICKETS", "HAVE YOUR TICKET READY TO SCAN", "plain"),
         ("BOX OFFICE", "WILL CALL  /  TICKET HELP", "plain"),
         ("OFFICIAL MERCHANDISE", "TOUR EXCLUSIVES  /  CARDS ONLY", "red"),
         ("FOOD + DRINK", "HOT FOOD  /  COLD DRINKS  /  OPEN ALL NIGHT", "plain"),
         ("TOURING", "LIVE PRODUCTION  /  SV-TOUR", "mark"),
         ("ARIZONA RAE", "LIVE TONIGHT  /  A STAGEVERSE PRODUCTION", "red"),
         ("ARTIST + CREW ONLY", "NO PUBLIC ACCESS  /  PASSES MUST BE SHOWN", "plain"),
         ("EXIT", "NO RE-ENTRY  /  THANK YOU FOR COMING", "plain"),
         ("ACCESSIBLE ENTRY", "STEP-FREE  /  ASK ANY STEWARD", "plain"))


def signs():
    """The signs outside the building, one sheet: 2 columns x 8 rows of 8:1 strips (sign k at column k % 2, row
    k // 2 from the top). Gate headers A to F, bag check, tickets, box office, merchandise, food, the trucks'
    livery strip, tonight's bill, crew only, exit, accessible entry."""
    cw, chh = 2048 * S, 256 * S
    im = Image.new("RGBA", (cw * 2, chh * 8), BLACK + (255,))
    for k, (big, small, kind) in enumerate(SIGNS):
        cell = Image.new("RGBA", (cw, chh), BLACK + (255,))
        d = ImageDraw.Draw(cell)
        x = int(chh * 0.30)
        if kind in ("gate", "mark"):                       # the mark and the wordmark lead the strip
            mk = mark(int(chh * 0.74))
            cell.alpha_composite(mk, (x - int(chh * 0.12), int(chh * 0.08)))
            x += mk.width
            wm = wordmark(int(chh * 0.30))
            cell.alpha_composite(wm, (x, int(chh * 0.24)))
            x += wm.width + int(chh * 0.35)
        col = BLACK if kind == "red" else PAPER
        f = ImageFont.truetype(FONT, int(chh * (0.60 if kind == "gate" else 0.46)))
        room = cw - x - int(chh * 0.35)
        while f.getlength(big) > room:
            f = ImageFont.truetype(FONT, int(f.size * 0.94))
        box = d.textbbox((0, 0), big, font=f)
        y = int(chh * (0.40 if kind != "gate" else 0.44)) - (box[1] + box[3]) // 2
        if kind == "red":
            d.rectangle((x - int(chh * 0.12), y + box[1] - int(chh * 0.07), x + box[2] + int(chh * 0.12),
                         y + box[3] + int(chh * 0.07)), fill=RED + (255,))
        if kind == "gate":                                 # the gate letter in red
            head = big[:-1]
            d.text((x, y), head, font=f, fill=PAPER + (255,))
            d.text((x + f.getlength(head), y), big[-1], font=f, fill=RED + (255,))
        else:
            d.text((x, y), big, font=f, fill=col + (255,))
        fm = ImageFont.truetype(MONO, int(chh * 0.105))
        if kind != "gate":
            d.text((x, int(chh * 0.74)), small, font=fm, fill=(168, 166, 160, 255))
        else:
            d.text((int(chh * 0.30) + int(chh * 0.74), int(chh * 0.66)), small, font=fm, fill=(168, 166, 160, 255))
        d.rectangle((0, chh - int(chh * 0.05), cw, chh), fill=RED + (255,))
        d.rectangle((0, 0, cw, int(chh * 0.02)), fill=ICE + (255,))
        im.alpha_composite(cell, ((k % 2) * cw, (k // 2) * chh))
    return im.convert("RGB").resize((cw * 2 // S, chh * 8 // S), Image.LANCZOS)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    signs().save(OUT / "T_Prod_BrandSigns.png", optimize=True)
    banner().save(OUT / "T_Prod_BrandBanner.png", optimize=True)
    scrim().save(OUT / "T_Prod_BrandScrim.png", optimize=True)
    vip().save(OUT / "T_Prod_BrandVIP.png", optimize=True)
    case_labels().save(OUT / "T_Prod_BrandCase.png", optimize=True)
    print("wrote", ", ".join(f"T_Prod_Brand{n}.png" for n in ("Banner", "Scrim", "VIP", "Case")), "in", OUT)


if __name__ == "__main__":
    main()
