"""Obsidian brand art drawn with Pillow: the crest, the wordmark, and one 4096 x 4096 signage atlas that every
Obsidian sign, screen, ribbon board and banner in the stadium samples from (one emissive material in Unreal).

Atlas regions (pixels, x0, y0, x1, y1), also written to the manifest so the meshes and Unreal agree:
  wall      LED video wall: the car, OBSIDIAN V8, FOUNDER EDITION, LAUNCHING 2028
  specs     spec wall: every number from the blueprint
  blueprint the design reveal board: the 3D model's profile, rear three-quarter and rear (backlit display)
  launch    LAUNCHING 2028 strip
  wordmark  crest + OBSIDIAN
  stadium   crest + OBSIDIAN STADIUM
  ribbon    ribbon-board run: wordmark, V8 FOUNDER EDITION, LAUNCHING 2028 between gold rules
  banner0-7 vertical concourse banners
  crest     the crest alone (square)
"""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
SANS = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
SANS_R = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
GOLD = (214, 170, 98)
GOLD_HI = (246, 214, 150)
BRONZE = (150, 104, 60)
INK = (6, 6, 8)

REGIONS = {
    "wall": (0, 0, 4096, 1024),
    "specs": (0, 1024, 2048, 2048),
    "blueprint": (2048, 1024, 3584, 2048),
    "crest": (3584, 1024, 4096, 1536),
    "launch": (0, 2048, 4096, 2304),
    "wordmark": (0, 2304, 4096, 2560),
    "stadium": (0, 2560, 4096, 2816),
    "ribbon": (0, 2816, 4096, 3072),
}
for _k in range(8):
    REGIONS[f"banner{_k}"] = (512 * _k, 3072, 512 * (_k + 1), 4096)

SPECS = [("PLATFORM", "Superlite SLC"), ("LAYOUT", "Mid-engine, rear-wheel drive"), ("ENGINE", "3.8 L twin-turbo V8"),
         ("POWER TARGET", "800+ hp"), ("TRANSMISSION", "7-speed dual-clutch"), ("CURB WEIGHT", "2,450 lb (est.)"),
         ("WEIGHT DISTRIBUTION", "46 / 54"), ("FUEL CAPACITY", "19.2 gal"), ("LENGTH", "164.0 in  |  4,166 mm"),
         ("WIDTH", "74.0 in  |  1,880 mm"), ("HEIGHT", "43.0 in  |  1,092 mm"), ("WHEELBASE", "105.0 in  |  2,667 mm"),
         ("TRACK F / R", "64.5 / 65.5 in"), ("GROUND CLEARANCE", "4.5 in  |  114 mm"),
         ("WHEELS F", "20 x 9.5  |  275/35ZR20"), ("WHEELS R", "21 x 12.5  |  345/30ZR21")]


def font(path, size):
    return ImageFont.truetype(path, size)


def gold_fill(size, horizontal=False):
    """A brushed-gold gradient image of `size`."""
    w, h = size
    t = np.linspace(0, 1, w if horizontal else h)
    k = 0.5 + 0.5 * np.cos((t - 0.35) * math.pi * 1.6)
    c = np.outer(k, np.array(GOLD_HI, float)) + np.outer(1 - k, np.array(BRONZE, float))
    arr = np.repeat(c[None, :, :], h, 0) if horizontal else np.repeat(c[:, None, :], w, 1)
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8), "RGB")


def gold_text(img, xy, text, fnt, tracking=0.0, anchor="la", glow=0):
    """Draw tracked text in brushed gold (optionally with a soft glow) onto an RGB image."""
    widths = [fnt.getlength(ch) for ch in text]
    total = sum(widths) + tracking * fnt.size * (len(text) - 1)
    asc, desc = fnt.getmetrics()
    x, y = xy
    if anchor[0] == "m":
        x -= total / 2
    elif anchor[0] == "r":
        x -= total
    if anchor[1] == "m":
        y -= (asc + desc) / 2
    mask = Image.new("L", img.size, 0)
    d = ImageDraw.Draw(mask)
    cx = x
    for ch, w in zip(text, widths):
        d.text((cx, y), ch, font=fnt, fill=255)
        cx += w + tracking * fnt.size
    if glow:
        g = mask.filter(ImageFilter.GaussianBlur(glow))
        img.paste(Image.new("RGB", img.size, GOLD), (0, 0), g.point(lambda v: int(v * 0.55)))
    img.paste(gold_fill(img.size), (0, 0), mask)
    return total


def crest(size=512):
    """The Obsidian crest: a gold heater shield with a faceted obsidian shard rising through it (RGBA)."""
    S = size
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    def shield(inset):
        cx, top, bot, w = S / 2, 0.10 * S + inset, 0.92 * S - 1.6 * inset, 0.36 * S - inset
        right = [(cx + w * (1 - t ** 2.4) ** 0.9, top + (bot - top) * t) for t in np.linspace(0, 1, 40)]
        left = [(2 * cx - x, y) for x, y in right[::-1]]
        return right + left[1:]
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    d.polygon(shield(0), fill=255)
    d.polygon(shield(0.035 * S), fill=0)
    d.polygon(shield(0.06 * S), fill=255)
    d.polygon(shield(0.075 * S), fill=0)
    # the shard: a tall faceted blade
    cx = S / 2
    shard = [(cx, 0.17 * S), (cx + 0.085 * S, 0.42 * S), (cx + 0.03 * S, 0.80 * S), (cx, 0.84 * S),
             (cx - 0.03 * S, 0.80 * S), (cx - 0.085 * S, 0.42 * S)]
    d.polygon(shard, fill=255)
    d.line([(cx, 0.17 * S), (cx, 0.84 * S)], fill=0, width=max(2, S // 120))
    d.line([(cx - 0.085 * S, 0.42 * S), (cx + 0.085 * S, 0.42 * S)], fill=0, width=max(2, S // 160))
    gold = gold_fill((S, S)).convert("RGBA")
    img.paste(gold, (0, 0), m)
    return img


def paste_rgba(dst, src, xy):
    dst.paste(src.convert("RGB"), xy, src.split()[-1])


def wordmark(w, h, text="OBSIDIAN", sub=None, bg=INK):
    img = Image.new("RGB", (w, h), bg)
    c = crest(int(h * 0.9))
    f = font(SERIF, int(h * (0.50 if sub else 0.62)))
    tw = sum(f.getlength(ch) for ch in text) + 0.45 * f.size * (len(text) - 1)
    total = c.width + h * 0.25 + tw
    x0 = (w - total) / 2
    paste_rgba(img, c, (int(x0), int(h * 0.05)))
    gold_text(img, (x0 + c.width + h * 0.25, h * (0.42 if sub else 0.5)), text, f, tracking=0.45, anchor="lm", glow=6)
    if sub:
        fs = font(SANS, int(h * 0.16))
        gold_text(img, (x0 + c.width + h * 0.25 + tw / 2, h * 0.80), sub, fs, tracking=0.6, anchor="mm")
    return img


def hero_wall(car_img, w=4096, h=1024, studio=False):
    """The LED wall: night-black with a gold horizon, the car on the left, the launch on the right."""
    img = Image.new("RGB", (w, h), INK)
    arr = np.zeros((h, w, 3), float)
    yy, xx = np.mgrid[0:h, 0:w]
    glow = np.exp(-((yy - h * 0.70) / (h * 0.10)) ** 2) * np.exp(-((xx - w * 0.30) / (w * 0.35)) ** 2)
    arr += glow[..., None] * np.array(GOLD) * 0.35
    img = Image.fromarray(np.clip(arr + np.array(INK), 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    d.line([(0, int(h * 0.82)), (w, int(h * 0.82))], fill=BRONZE, width=3)
    if car_img is not None and studio:
        # a studio render of the 3D model, floor and all: full height on the left, dissolving into the wall
        c = car_img.convert("RGB")
        c = c.crop((0, int(c.height * 0.11), c.width, int(c.height * 0.95)))
        c = c.resize((int(c.width * h / c.height), h), Image.LANCZOS)
        ramp = np.clip((c.width - np.arange(c.width)) / 420.0, 0, 1) * np.clip((np.arange(c.width) + 60) / 200.0, 0, 1)
        m = Image.fromarray((np.repeat(ramp[None, :], h, 0) * 255).astype(np.uint8), "L")
        img.paste(c, (0, 0), m)
    elif car_img is not None:
        c = car_img.convert("RGB")
        s = (w * 0.52) / c.width
        c = c.resize((int(c.width * s), int(c.height * s)), Image.LANCZOS)
        # fade the render's edges into the wall
        m = Image.new("L", c.size, 0)
        md = ImageDraw.Draw(m)
        md.rounded_rectangle([40, 40, c.width - 40, c.height - 40], radius=120, fill=255)
        m = m.filter(ImageFilter.GaussianBlur(60))
        img.paste(c, (int(w * 0.02), int(h * 0.5 - c.height / 2)), m)
    x = w * 0.80
    paste_rgba(img, crest(220), (int(x - 110), 40))
    gold_text(img, (x, h * 0.36), "OBSIDIAN V8", font(SERIF, 150), tracking=0.25, anchor="mm", glow=10)
    gold_text(img, (x, h * 0.50), "FOUNDER EDITION", font(SANS, 62), tracking=0.55, anchor="mm")
    d.line([(int(x - 420), int(h * 0.585)), (int(x + 420), int(h * 0.585))], fill=GOLD, width=3)
    gold_text(img, (x, h * 0.68), "LAUNCHING 2028", font(SANS, 96), tracking=0.30, anchor="mm", glow=14)
    f = font(SANS_R, 40)
    d.text((x, h * 0.78), "800+ HP   |   3.8 L TWIN-TURBO V8   |   MID-ENGINE   |   2,450 LB", font=f, fill=(200, 196, 188),
           anchor="mm")
    return img


def spec_sheet(w=2048, h=1024):
    img = Image.new("RGB", (w, h), (10, 10, 12))
    d = ImageDraw.Draw(img)
    d.rectangle([12, 12, w - 13, h - 13], outline=BRONZE, width=4)
    paste_rgba(img, crest(150), (60, 44))
    gold_text(img, (240, 100), "OBSIDIAN V8  FOUNDER EDITION", font(SERIF, 70), tracking=0.12, anchor="lm", glow=6)
    gold_text(img, (243, 172), "SPECIFICATIONS", font(SANS, 36), tracking=0.5, anchor="lm")
    d.line([(60, 220), (w - 60, 220)], fill=GOLD, width=3)
    fl, fv = font(SANS, 30), font(SANS_R, 44)
    half = (len(SPECS) + 1) // 2
    for i, (k, v) in enumerate(SPECS):
        col, row = divmod(i, half)
        x = 70 + col * (w // 2)
        y = 248 + row * 82
        d.text((x, y), k, font=fl, fill=GOLD)
        d.text((x, y + 34), v, font=fv, fill=(238, 236, 230))
        d.line([(x, y + 80), (x + w // 2 - 140, y + 80)], fill=(48, 44, 40), width=2)
    gold_text(img, (w / 2, h - 42), "LAUNCHING 2028", font(SANS, 40), tracking=0.6, anchor="mm")
    return img


def reveal_board(side, rear34, rear, w=1536, h=1024):
    """The design reveal board: three studio renders of the 3D model in gold-edged frames."""
    img = Image.new("RGB", (w, h), (10, 10, 12))
    d = ImageDraw.Draw(img)
    d.rectangle([10, 10, w - 11, h - 11], outline=BRONZE, width=4)
    paste_rgba(img, crest(84), (40, 30))
    gold_text(img, (150, 62), "OBSIDIAN V8  FOUNDER EDITION", font(SERIF, 44), tracking=0.12, anchor="lm", glow=5)
    gold_text(img, (w - 44, 64), "DESIGN REVEAL", font(SANS, 22), tracking=0.5, anchor="rm")
    d.line([(40, 124), (w - 40, 124)], fill=GOLD, width=3)

    def panel(im, box, crop, label):
        x0, y0, x1, y1 = box
        c = im.convert("RGB")
        cw, ch = c.size
        c = c.crop((int(crop[0] * cw), int(crop[1] * ch), int(crop[2] * cw), int(crop[3] * ch)))
        # fill the frame, trimming whichever way the picture overhangs
        k = max((x1 - x0) / c.width, (y1 - y0) / c.height)
        c = c.resize((int(math.ceil(c.width * k)), int(math.ceil(c.height * k))), Image.LANCZOS)
        ox, oy = (c.width - (x1 - x0)) // 2, (c.height - (y1 - y0)) // 2
        c = np.asarray(c.crop((ox, oy, ox + x1 - x0, oy + y1 - y0)), float)
        c[-70:] *= np.linspace(1.0, 0.35, 70)[:, None, None]      # a shaded foot, so the caption reads on a pale floor
        img.paste(Image.fromarray(c.astype(np.uint8)), (x0, y0))
        d.rectangle([x0, y0, x1 - 1, y1 - 1], outline=BRONZE, width=2)
        gold_text(img, (x0 + 22, y1 - 28), label, font(SANS, 22), tracking=0.45, anchor="lm")

    panel(side, (40, 146, w - 40, 566), (0.0, 0.24, 1.0, 0.80), "PROFILE")
    panel(rear34, (40, 584, w // 2 - 9, h - 40), (0.04, 0.06, 0.98, 0.98), "REAR THREE-QUARTER")
    panel(rear, (w // 2 + 9, 584, w - 40, h - 40), (0.04, 0.10, 0.96, 0.98), "REAR")
    return img


def banner(kind, car_img=None, w=512, h=1024, studio=False):
    img = Image.new("RGB", (w, h), INK)
    d = ImageDraw.Draw(img)
    d.rectangle([10, 10, w - 11, h - 11], outline=BRONZE, width=3)
    if kind == "crest":
        paste_rgba(img, crest(380), (66, 120))
        gold_text(img, (w / 2, 640), "OBSIDIAN", font(SERIF, 66), tracking=0.18, anchor="mm", glow=6)
        gold_text(img, (w / 2, 740), "STADIUM", font(SANS, 44), tracking=0.6, anchor="mm")
    elif kind == "car" and car_img is not None:
        box = (0.10, 0.20, 0.97, 0.96) if studio else (0.12, 0.0, 0.88, 1.0)
        c = car_img.convert("RGB").crop((int(car_img.width * box[0]), int(car_img.height * box[1]),
                                         int(car_img.width * box[2]), int(car_img.height * box[3])))
        c = c.resize((w - 40, int(c.height * (w - 40) / c.width)), Image.LANCZOS)
        if studio:      # the render has its own floor: let its edges melt into the banner
            m = Image.new("L", c.size, 0)
            ImageDraw.Draw(m).rectangle([26, 20, c.width - 27, c.height - 21], fill=255)
            img.paste(c, (20, 430 - c.height // 2), m.filter(ImageFilter.GaussianBlur(14)))
        else:
            img.paste(c, (20, 330))
        gold_text(img, (w / 2, 150), "OBSIDIAN", font(SERIF, 66), tracking=0.18, anchor="mm", glow=6)
        gold_text(img, (w / 2, 230), "V8", font(SERIF, 70), tracking=0.2, anchor="mm")
        gold_text(img, (w / 2, 820), "LAUNCHING", font(SANS, 52), tracking=0.35, anchor="mm")
        gold_text(img, (w / 2, 900), "2028", font(SANS, 110), tracking=0.15, anchor="mm", glow=10)
    elif kind == "founder":
        gold_text(img, (w / 2, 260), "FOUNDER", font(SERIF, 76), tracking=0.12, anchor="mm", glow=6)
        gold_text(img, (w / 2, 360), "EDITION", font(SERIF, 76), tracking=0.12, anchor="mm", glow=6)
        d.line([(110, 450), (w - 110, 450)], fill=GOLD, width=3)
        for i, t in enumerate(["800+ HP", "TWIN-TURBO V8", "MID-ENGINE", "2,450 LB"]):
            gold_text(img, (w / 2, 540 + i * 90), t, font(SANS, 38), tracking=0.22, anchor="mm")
        paste_rgba(img, crest(140), (186, 870))
    elif kind == "home":
        paste_rgba(img, crest(220), (146, 90))
        for i, t in enumerate(["HOME", "OF", "THE", "SHOW"]):
            gold_text(img, (w / 2, 420 + i * 120), t, font(SERIF, 100), tracking=0.25, anchor="mm", glow=8)
    return img


def atlas(car_hero, car_side, board=None, studio=False):
    """studio: the car pictures are studio renders of the 3D model (floor included), not cut-outs.
    board: the picture for the backlit display (the "blueprint" region)."""
    A = Image.new("RGB", (4096, 4096), INK)
    def put(name, im):
        x0, y0, x1, y1 = REGIONS[name]
        A.paste(im.resize((x1 - x0, y1 - y0), Image.LANCZOS) if im.size != (x1 - x0, y1 - y0) else im, (x0, y0))
    put("wall", hero_wall(car_hero, studio=studio))
    if board is not None:
        put("blueprint", board)
    put("specs", spec_sheet())
    put("crest", Image.alpha_composite(Image.new("RGBA", (512, 512), INK + (255,)), crest(512)).convert("RGB"))
    put("launch", wordmark(4096, 256, "LAUNCHING 2028"))
    put("wordmark", wordmark(4096, 256, "OBSIDIAN"))
    put("stadium", wordmark(4096, 256, "OBSIDIAN STADIUM"))
    rib = Image.new("RGB", (4096, 256), INK)
    rib.paste(wordmark(1600, 256, "OBSIDIAN"), (0, 0))
    gold_text(rib, (2300, 128), "V8 FOUNDER EDITION", font(SANS, 70), tracking=0.4, anchor="mm")
    gold_text(rib, (3500, 128), "LAUNCHING 2028", font(SANS, 80), tracking=0.35, anchor="mm", glow=8)
    rd = ImageDraw.Draw(rib)
    for y in (14, 241):
        rd.line([(0, y), (4096, y)], fill=GOLD, width=5)
    put("ribbon", rib)
    for k, kind in enumerate(["crest", "car", "founder", "home", "crest", "car", "founder", "home"]):
        put(f"banner{k}", banner(kind, car_hero if studio else car_side, studio=studio))
    return A


def uv_rect(name, size=4096):
    """Region as UV (u0, v0, u1, v1) with v up (Unreal/Blender UV origin bottom left)."""
    x0, y0, x1, y1 = REGIONS[name]
    return (x0 / size, 1 - y1 / size, x1 / size, 1 - y0 / size)
