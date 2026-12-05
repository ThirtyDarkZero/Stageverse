"""Concourse art drawn with Pillow: one 4096 x 4096 atlas every lit sign, menu board, screen, mural and label on the
concourses samples from, plus the tiling surface textures (polished concrete, stainless mosaic, wood slats, paint).

Every name on it is our own: the concession brands are invented for StageVerse (no real venue, team or sponsor
marks). The four concourse quadrants have a wayfinding colour each, used on signs, floor bands, murals and columns.
"""
import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

BLACK = "/usr/share/fonts/opentype/inter/InterDisplay-Black.otf"
BOLD = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
MED = "/usr/share/fonts/opentype/inter/InterDisplay-Medium.otf"
SERIF = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
MONO = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf"
SIZE = 4096

# quadrant: name, sRGB colour. Stage end = north (theta 180), far end = south, theta 90 = east, 270 = west.
QUADS = {"N": ("NORTH", (46, 124, 235)), "E": ("EAST", (226, 52, 134)), "S": ("SOUTH", (20, 178, 156)),
         "W": ("WEST", (244, 160, 28))}

# concession brands: id, name, tagline, sign colours (bg, ink, accent), menu [(item, price)]
BRANDS = [
    ("grill", "ENCORE GRILL", "BURGERS  ·  CHICKEN  ·  FRIES", ((178, 30, 24), (255, 244, 230), (255, 196, 60)),
     [("Smash Burger", "14"), ("Double Encore", "18"), ("Crispy Chicken Sandwich", "15"), ("Chicken Tenders + Fries", "16"),
      ("Loaded Fries", "11"), ("Veggie Burger", "14"), ("Fountain Soda", "7"), ("Bottled Water", "6")]),
    ("pizza", "BACKLINE PIZZA", "HAND-TOSSED  ·  BY THE SLICE", ((24, 92, 58), (250, 244, 226), (222, 60, 40)),
     [("Cheese Slice", "9"), ("Pepperoni Slice", "10"), ("Margherita Slice", "10"), ("Whole Pie", "38"),
      ("Garlic Knots", "8"), ("Caesar Salad", "11"), ("Fountain Soda", "7"), ("Draft Beer", "14")]),
    ("tacos", "HALO TACOS", "STREET TACOS  ·  NACHOS  ·  ELOTE", ((12, 122, 128), (255, 250, 236), (255, 142, 36)),
     [("Carne Asada Tacos (3)", "16"), ("Al Pastor Tacos (3)", "15"), ("Chicken Tinga Tacos (3)", "15"),
      ("Loaded Nachos", "14"), ("Street Corn", "8"), ("Chips + Guac", "10"), ("Agua Fresca", "8"), ("Margarita", "17")]),
    ("dogs", "FRONT ROW DOGS", "HOT DOGS  ·  SAUSAGES  ·  PRETZELS", ((244, 190, 30), (26, 22, 18), (200, 36, 30)),
     [("Stadium Dog", "9"), ("Chili Cheese Dog", "12"), ("Spicy Sausage", "12"), ("Giant Pretzel", "9"),
      ("Popcorn", "8"), ("Peanuts", "7"), ("Fountain Soda", "7"), ("Draft Beer", "14")]),
    ("brews", "SOUNDCHECK BREWS", "DRAFT BEER  ·  SELTZER  ·  CIDER", ((16, 34, 74), (240, 232, 214), (214, 132, 60)),
     [("Domestic Draft 24oz", "15"), ("Craft IPA 20oz", "17"), ("Hazy Pale Ale", "17"), ("Hard Seltzer", "15"),
      ("Cider", "15"), ("Canned Wine", "16"), ("N/A Beer", "9"), ("Bottled Water", "6")]),
    ("bar", "GOLDEN HOUR", "COCKTAILS  ·  WINE  ·  SPIRITS", ((14, 12, 10), (246, 214, 150), (214, 170, 98)),
     [("Golden Hour Spritz", "18"), ("Spicy Margarita", "18"), ("Old Fashioned", "19"), ("Espresso Martini", "19"),
      ("Sparkling Wine", "17"), ("Red / White Wine", "16"), ("Premium Mixed Drink", "17"), ("Mocktail", "11")]),
    ("sweet", "SWEET ENCORE", "SOFT SERVE  ·  CHURROS  ·  SHAKES", ((236, 96, 150), (255, 250, 244), (88, 216, 222)),
     [("Soft Serve Cone", "8"), ("Sundae", "11"), ("Churros (3)", "9"), ("Milkshake", "12"),
      ("Cotton Candy", "8"), ("Funnel Cake", "12"), ("Lemonade", "8"), ("Bottled Water", "6")]),
    ("coffee", "SUB FLOOR COFFEE", "ESPRESSO  ·  COLD BREW  ·  PASTRY", ((62, 40, 26), (244, 232, 210), (198, 142, 84)),
     [("Drip Coffee", "5"), ("Latte", "7"), ("Cold Brew", "7"), ("Iced Matcha", "8"),
      ("Hot Chocolate", "6"), ("Croissant", "6"), ("Cookie", "5"), ("Bottled Water", "6")]),
]
BRAND_IDS = [b[0] for b in BRANDS]
KIOSKS = [("pretzel", "PRETZELS + POPCORN", (200, 120, 40)), ("beer", "ICE COLD BEER", (30, 80, 170)),
          ("lemon", "FRESH LEMONADE", (240, 200, 40))]
POSTERS = ["tour", "obsidian", "merch", "single", "stageverse", "golden"]
TVS = ["now", "times", "sponsor", "merch"]

_sizes = {}
for _b in BRAND_IDS:
    _sizes[f"sign_{_b}"] = (1536, 192)
    _sizes[f"menu_{_b}_a"] = (512, 288)
    _sizes[f"menu_{_b}_b"] = (512, 288)
for _q in QUADS:
    _sizes[f"way_{_q}_a"] = (1024, 192)
    _sizes[f"way_{_q}_b"] = (1024, 192)
    _sizes[f"band_{_q}"] = (64, 64)
for _k in KIOSKS:
    _sizes[f"kiosk_{_k[0]}"] = (512, 192)
for _p in POSTERS:
    _sizes[f"poster_{_p}"] = (384, 576)
for _t in TVS:
    _sizes[f"tv_{_t}"] = (512, 288)
_sizes.update({"rest_m": (384, 384), "rest_w": (384, 384), "rest_all": (768, 192), "bin_trash": (192, 256),
               "bin_recycle": (192, 256), "bin_compost": (192, 256), "digits": (1280, 192), "sec_label": (512, 96),
               "atm": (256, 384), "water": (256, 384), "exit": (384, 128), "level6": (1024, 256)})


def pack(sizes, size=SIZE, pad=4):
    """Shelf-pack name -> (w, h) into the atlas (first fit, tallest first): name -> (x0, y0, x1, y1)."""
    out, shelves, y = {}, [], 0          # shelves: [y, height, x used]
    for name, (w, h) in sorted(sizes.items(), key=lambda kv: (-kv[1][1], -kv[1][0], kv[0])):
        sh = next((s for s in shelves if s[1] >= h and s[2] + w <= size), None)
        if sh is None:
            if y + h > size:
                raise RuntimeError("atlas full")
            sh = [y, h, 0]
            shelves.append(sh)
            y += h + pad
        out[name] = (sh[2], sh[0], sh[2] + w, sh[0] + h)
        sh[2] += w + pad
    return out


REGIONS = pack(_sizes)


MURAL_SIZE = (4096, 1024)     # T_CC_Murals: the four quadrant murals, 2 x 2
MURALS = {q: (2048 * (i % 2), 512 * (i // 2), 2048 * (i % 2) + 2048, 512 * (i // 2) + 512) for i, q in enumerate(QUADS)}


def uv_rect(name):
    """UV rectangle (u0, v0, u1, v1; v up) of an atlas region, or of a mural in the mural sheet (mural_N ...)."""
    e = 1.5   # half-texel inset so neighbours never bleed
    if name.startswith("mural_"):
        x0, y0, x1, y1 = MURALS[name[6:]]
        return ((x0 + e) / MURAL_SIZE[0], 1 - (y1 - e) / MURAL_SIZE[1], (x1 - e) / MURAL_SIZE[0], 1 - (y0 + e) / MURAL_SIZE[1])
    x0, y0, x1, y1 = REGIONS[name]
    return ((x0 + e) / SIZE, 1 - (y1 - e) / SIZE, (x1 - e) / SIZE, 1 - (y0 + e) / SIZE)


def font(path, size):
    return ImageFont.truetype(path, int(size))


def text_w(d, s, f, tracking=0.0):
    return sum(d.textlength(ch, font=f) for ch in s) + tracking * f.size * max(0, len(s) - 1)


def tracked(d, xy, s, f, fill, tracking=0.0, anchor="l"):
    """Text with letter spacing; anchor l / m / r horizontally, vertically centred on xy[1]."""
    w = text_w(d, s, f, tracking)
    x = xy[0] - (w / 2 if anchor == "m" else w if anchor == "r" else 0)
    for ch in s:
        d.text((x, xy[1]), ch, font=f, fill=fill, anchor="lm")
        x += d.textlength(ch, font=f) + tracking * f.size
    return w


def fit(d, s, path, max_w, size, tracking=0.0):
    f = font(path, size)
    while text_w(d, s, f, tracking) > max_w and size > 8:
        size -= 2
        f = font(path, size)
    return f


def glow(img, radius, strength=0.9):
    g = img.filter(ImageFilter.GaussianBlur(radius))
    return Image.fromarray(np.clip(np.asarray(img, float) + np.asarray(g, float) * strength, 0, 255).astype(np.uint8))


def sign(brand):
    _, name, tag, (bg, ink, acc), _ = brand
    w, h = 1536, 192
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 9], fill=acc)
    d.rectangle([0, h - 10, w, h], fill=acc)
    f = fit(d, name, SERIF if brand[0] == "bar" else BLACK, w * 0.56, 118, 0.06)
    nw = tracked(d, (44, h / 2 - 2), name, f, ink, 0.06)
    d.rectangle([44 + nw + 34, 46, 44 + nw + 40, h - 46], fill=acc)
    ft = fit(d, tag, BOLD, w - (44 + nw + 74) - 40, 44, 0.12)
    tracked(d, (44 + nw + 74, h / 2), tag, ft, acc if brand[0] != "dogs" else ink, 0.12)
    return glow(img, 6, 0.35)


def menu(brand, page):
    _, name, _tag, (bg, ink, acc), items = brand
    w, h = 512, 288
    dark = tuple(int(c * 0.22) for c in bg) if brand[0] != "bar" else (10, 9, 8)
    img = Image.new("RGB", (w, h), dark)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 44], fill=bg)
    tracked(d, (16, 23), name if page == "a" else "DRINKS + SIDES", font(BLACK, 24), ink, 0.08)
    tracked(d, (w - 14, 23), "MENU", font(BOLD, 16), acc if brand[0] != "dogs" else ink, 0.3, "r")
    rows = items[:4] if page == "a" else items[4:]
    for i, (it, pr) in enumerate(rows):
        y = 78 + i * 52
        d.text((18, y), it, font=fit(d, it, BOLD, 370, 26), fill=(244, 240, 232), anchor="lm")
        d.text((w - 18, y), pr, font=font(BLACK, 30), fill=acc, anchor="rm")
        d.line([(18, y + 25), (w - 18, y + 25)], fill=tuple(int(c * 0.6) for c in bg) if brand[0] != "bar" else (60, 48, 30), width=1)
    return img


def wayfinding(q, page):
    name, col = QUADS[q]
    w, h = 1024, 192
    img = Image.new("RGB", (w, h), (14, 15, 18))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 170, h], fill=col)
    d.text((85, h / 2), q, font=font(BLACK, 130), fill=(255, 255, 255), anchor="mm")
    if page == "a":
        tracked(d, (200, 58), f"{name} CONCOURSE", font(BLACK, 54), (255, 255, 255), 0.04)
        tracked(d, (200, 132), "LEVEL 6   ·   SECTIONS 300   ·   SUITES", font(BOLD, 30), col, 0.08)
    else:
        rows = (("←", "FOOD + DRINK", "RESTROOMS"), ("→", "MERCH", "OBSIDIAN SHOWROOM"))
        for i, (ar, a, b) in enumerate(rows):
            y = 56 + i * 80
            d.text((228, y - 4), ar, font=font(BLACK, 60), fill=col, anchor="mm")
            tracked(d, (280, y), a, font(BLACK, 44), (255, 255, 255), 0.04)
            tracked(d, (w - 24, y), b, font(BOLD, 30), (190, 196, 206), 0.06, "r")
    return img


def mural(q):
    """Street-edgy supergraphic for the concourse wall: laser slashes in the quadrant colour and its name."""
    name, col = QUADS[q]
    w, h = 2048, 512
    rng = random.Random(hash(q) % 1000 + 7)
    base = np.zeros((h, w, 3), np.float32) + np.array([16, 17, 21], np.float32)
    img = Image.fromarray(base.astype(np.uint8))
    d = ImageDraw.Draw(img)
    for _ in range(26):   # diagonal bands
        x = rng.uniform(-300, w)
        ww = rng.choice([14, 22, 40, 90, 160])
        k = rng.choice([1.0, 0.55, 0.3, 0.16])
        c = tuple(int(v * k + 17 * (1 - k)) for v in col)
        d.polygon([(x, h), (x + ww, h), (x + ww + 300, 0), (x + 300, 0)], fill=c)
    lay = Image.new("RGB", (w, h), (0, 0, 0))
    dl = ImageDraw.Draw(lay)
    for _ in range(9):    # thin laser lines
        x = rng.uniform(0, w)
        dl.line([(x, h), (x + 300 + rng.uniform(-40, 40), 0)], fill=(255, 255, 255), width=3)
    img = Image.fromarray(np.clip(np.asarray(img, float) + np.asarray(lay.filter(ImageFilter.GaussianBlur(5)), float) * 0.9
                                  + np.asarray(lay, float) * 0.6, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    f = font(BLACK, 330)
    tracked(d, (60, h / 2 + 6), name, f, (10, 10, 12), 0.02)
    tracked(d, (48, h / 2 - 6), name, f, (255, 255, 255), 0.02)
    tracked(d, (w - 50, h - 54), "STAGEVERSE  ·  LEVEL 6", font(BOLD, 40), (255, 255, 255), 0.2, "r")
    return img


def restroom(kind):
    w, h = (384, 384) if kind != "all" else (768, 192)
    blue = (26, 84, 190)
    img = Image.new("RGB", (w, h), blue)
    d = ImageDraw.Draw(img)

    def person(cx, top, s, dress):
        d.ellipse([cx - 16 * s, top, cx + 16 * s, top + 32 * s], fill=(255, 255, 255))
        if dress:
            d.polygon([(cx - 20 * s, top + 40 * s), (cx + 20 * s, top + 40 * s), (cx + 44 * s, top + 130 * s),
                       (cx - 44 * s, top + 130 * s)], fill=(255, 255, 255))
        else:
            d.rounded_rectangle([cx - 30 * s, top + 40 * s, cx + 30 * s, top + 130 * s], 8 * s, fill=(255, 255, 255))
        d.rectangle([cx - 20 * s, top + 126 * s, cx - 4 * s, top + 200 * s], fill=(255, 255, 255))
        d.rectangle([cx + 4 * s, top + 126 * s, cx + 20 * s, top + 200 * s], fill=(255, 255, 255))

    if kind == "all":
        person(70, 26, 0.68, False)
        person(140, 26, 0.68, True)
        tracked(d, (200, h / 2), "RESTROOMS", fit(d, "RESTROOMS", BLACK, w - 224, 84, 0.06), (255, 255, 255), 0.06)
    else:
        person(w / 2, 40, 1.15, kind == "w")
        tracked(d, (w / 2, h - 44), "MEN" if kind == "m" else "WOMEN", font(BLACK, 54), (255, 255, 255), 0.14, "m")
    return img


def bin_label(kind):
    col, word = {"trash": ((40, 42, 46), "LANDFILL"), "recycle": ((24, 96, 196), "RECYCLE"),
                 "compost": ((36, 140, 62), "COMPOST")}[kind]
    w, h = 192, 256
    img = Image.new("RGB", (w, h), col)
    d = ImageDraw.Draw(img)
    d.ellipse([w / 2 - 50, 34, w / 2 + 50, 134], outline=(255, 255, 255), width=9)
    if kind == "recycle":
        for a in (90, 210, 330):
            x, y = w / 2 + 50 * math.cos(math.radians(a)), 84 - 50 * math.sin(math.radians(a))
            d.regular_polygon((x, y, 15), 3, rotation=a, fill=(255, 255, 255))
    elif kind == "compost":
        d.ellipse([w / 2 - 22, 52, w / 2 + 22, 116], fill=(255, 255, 255))
        d.line([(w / 2, 60), (w / 2, 122)], fill=col, width=5)
    else:
        d.rectangle([w / 2 - 20, 66, w / 2 + 20, 112], fill=(255, 255, 255))
        d.rectangle([w / 2 - 26, 56, w / 2 + 26, 64], fill=(255, 255, 255))
    f = fit(d, word, BLACK, w - 24, 34, 0.06)
    tracked(d, (w / 2, 190), word, f, (255, 255, 255), 0.06, "m")
    return img


def kiosk(k):
    _, words, col = k
    w, h = 512, 192
    img = Image.new("RGB", (w, h), col)
    d = ImageDraw.Draw(img)
    for i in range(0, w, 64):   # awning stripes
        d.rectangle([i, 0, i + 32, 34], fill=(255, 255, 255))
    f = fit(d, words, BLACK, w - 40, 70, 0.04)
    tracked(d, (w / 2, 112), words, f, (255, 255, 255), 0.04, "m")
    return glow(img, 4, 0.25)


def poster(kind):
    w, h = 384, 576
    spec = {"tour": ((12, 6, 22), (255, 64, 170), ["ARIZONA", "RAE"], "LIVE  ·  HEAVEN IN HIGH HEELS TOUR"),
            "obsidian": ((6, 6, 8), (214, 170, 98), ["OBSIDIAN", "V8"], "FOUNDER EDITION  ·  LAUNCHING 2028"),
            "merch": ((240, 236, 226), (20, 20, 22), ["OFFICIAL", "MERCH"], "LEVEL 6  ·  EAST + WEST STORES"),
            "single": ((10, 26, 52), (90, 220, 255), ["DIGITAL", "HALO"], "ARIZONA RAE  ·  OUT NOW"),
            "stageverse": ((14, 14, 16), (170, 255, 60), ["STAGE", "VERSE"], "EVERY SHOW, FRONT ROW"),
            "golden": ((20, 14, 8), (246, 214, 150), ["GOLDEN", "HOUR"], "COCKTAILS ON EVERY CONCOURSE")}[kind]
    bg, acc, words, sub = spec
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    rng = random.Random(len(kind) * 31 + ord(kind[0]))
    for _ in range(12):
        x = rng.uniform(-200, w)
        ww = rng.choice([6, 12, 30, 70])
        k = rng.choice([0.5, 0.25, 0.12])
        c = tuple(int(a * k + b * (1 - k)) for a, b in zip(acc, bg))
        d.polygon([(x, h), (x + ww, h), (x + ww + 220, 0), (x + 220, 0)], fill=c)
    ink = (255, 255, 255) if sum(bg) < 380 else (16, 16, 18)
    for i, wd in enumerate(words):
        f = fit(d, wd, BLACK, w - 44, 118, 0.0)
        d.text((24, 230 + i * 108), wd, font=f, fill=ink, anchor="lm")
    d.rectangle([24, 440, 120, 448], fill=acc)
    f = fit(d, sub, BOLD, w - 48, 22, 0.1)
    tracked(d, (24, 482), sub, f, acc if sum(bg) < 380 else ink, 0.1)
    tracked(d, (24, 536), "STAGEVERSE PRESENTS", font(BOLD, 15), ink, 0.3)
    d.rectangle([0, 0, w - 1, h - 1], outline=tuple(int(c * 0.5 + 60) for c in bg), width=4)
    return img


def tv(kind):
    w, h = 512, 288
    img = Image.new("RGB", (w, h), (8, 9, 12))
    d = ImageDraw.Draw(img)
    if kind == "now":
        for i in range(h):
            d.line([(0, i), (w, i)], fill=(int(60 + 120 * i / h), 10, int(90 + 60 * i / h)))
        d.rectangle([18, 18, 104, 48], fill=(230, 30, 40))
        tracked(d, (61, 33), "LIVE", font(BLACK, 22), (255, 255, 255), 0.12, "m")
        d.text((20, 150), "ARIZONA RAE", font=font(BLACK, 66), fill=(255, 255, 255), anchor="lm")
        tracked(d, (22, 214), "ON STAGE NOW  ·  MAIN STAGE", font(BOLD, 22), (255, 220, 240), 0.14)
    elif kind == "times":
        d.rectangle([0, 0, w, 50], fill=(46, 124, 235))
        tracked(d, (18, 26), "TONIGHT", font(BLACK, 28), (255, 255, 255), 0.14)
        for i, (t, s) in enumerate((("6:00", "DOORS"), ("7:30", "OPENING SET"), ("9:00", "ARIZONA RAE"), ("11:00", "CURFEW"))):
            y = 88 + i * 50
            d.text((22, y), t, font=font(MONO, 30), fill=(120, 190, 255), anchor="lm")
            d.text((150, y), s, font=font(BLACK, 30), fill=(255, 255, 255), anchor="lm")
    elif kind == "sponsor":
        img = Image.new("RGB", (w, h), (6, 6, 8))
        d = ImageDraw.Draw(img)
        tracked(d, (w / 2, 110), "OBSIDIAN", font(SERIF, 70), (232, 196, 130), 0.22, "m")
        tracked(d, (w / 2, 176), "STADIUM", font(BOLD, 30), (214, 170, 98), 0.6, "m")
        d.line([(110, 214), (w - 110, 214)], fill=(150, 104, 60), width=2)
        tracked(d, (w / 2, 244), "V8 FOUNDER EDITION  ·  LAUNCHING 2028", font(BOLD, 16), (214, 170, 98), 0.2, "m")
    else:
        img = Image.new("RGB", (w, h), (240, 236, 226))
        d = ImageDraw.Draw(img)
        d.text((22, 86), "OFFICIAL", font=font(BLACK, 70), fill=(16, 16, 18), anchor="lm")
        d.text((22, 156), "MERCH", font=font(BLACK, 70), fill=(226, 52, 134), anchor="lm")
        tracked(d, (24, 232), "LEVEL 6  ·  EAST + WEST STORES", font(BOLD, 20), (16, 16, 18), 0.12)
    return img


def small(name):
    if name == "digits":      # 0-9 in ten 128 px cells: section numbers are built from these
        img = Image.new("RGB", (1280, 192), (14, 15, 18))
        d = ImageDraw.Draw(img)
        f = font(BLACK, 168)
        for i in range(10):
            d.text((64 + 128 * i, 100), str(i), font=f, fill=(255, 255, 255), anchor="mm")
        return img
    if name == "sec_label":
        img = Image.new("RGB", (512, 96), (14, 15, 18))
        tracked(ImageDraw.Draw(img), (256, 50), "SECTION", font(BOLD, 56), (190, 196, 206), 0.3, "m")
        return img
    if name in ("atm", "water"):
        col = (20, 150, 90) if name == "atm" else (30, 140, 220)
        img = Image.new("RGB", (256, 384), col)
        d = ImageDraw.Draw(img)
        if name == "atm":
            tracked(d, (128, 110), "ATM", font(BLACK, 96), (255, 255, 255), 0.06, "m")
            tracked(d, (128, 200), "CASH TO CARD", font(BOLD, 24), (255, 255, 255), 0.1, "m")
        else:
            d.ellipse([88, 96, 168, 176], fill=(255, 255, 255))
            d.polygon([(128, 36), (94, 120), (162, 120)], fill=(255, 255, 255))
            tracked(d, (128, 232), "WATER", font(BLACK, 54), (255, 255, 255), 0.08, "m")
            tracked(d, (128, 290), "REFILL STATION", font(BOLD, 20), (255, 255, 255), 0.1, "m")
        return img
    if name == "exit":
        img = Image.new("RGB", (384, 128), (16, 130, 60))
        tracked(ImageDraw.Draw(img), (192, 66), "EXIT", font(BLACK, 100), (255, 255, 255), 0.14, "m")
        return img
    if name == "level6":
        img = Image.new("RGB", (1024, 256), (14, 15, 18))
        d = ImageDraw.Draw(img)
        d.text((40, 128), "6", font=font(BLACK, 250), fill=(255, 255, 255), anchor="lm")
        tracked(d, (220, 92), "LEVEL SIX", font(BLACK, 88), (255, 255, 255), 0.06)
        tracked(d, (224, 178), "MAIN CONCOURSE", font(BOLD, 44), (150, 158, 172), 0.2)
        return img
    raise KeyError(name)


def atlas():
    img = Image.new("RGB", (SIZE, SIZE), (10, 10, 12))
    by_id = {b[0]: b for b in BRANDS}

    def put(name, im):
        x0, y0, x1, y1 = REGIONS[name]
        img.paste(im.resize((x1 - x0, y1 - y0), Image.LANCZOS) if im.size != (x1 - x0, y1 - y0) else im, (x0, y0))

    for b in BRAND_IDS:
        put(f"sign_{b}", sign(by_id[b]))
        put(f"menu_{b}_a", menu(by_id[b], "a"))
        put(f"menu_{b}_b", menu(by_id[b], "b"))
    for q in QUADS:
        put(f"way_{q}_a", wayfinding(q, "a"))
        put(f"way_{q}_b", wayfinding(q, "b"))
        put(f"band_{q}", Image.new("RGB", (64, 64), QUADS[q][1]))
    for k in KIOSKS:
        put(f"kiosk_{k[0]}", kiosk(k))
    for p in POSTERS:
        put(f"poster_{p}", poster(p))
    for t in TVS:
        put(f"tv_{t}", tv(t))
    for k in ("m", "w", "all"):
        put(f"rest_{k}", restroom(k))
    for k in ("trash", "recycle", "compost"):
        put(f"bin_{k}", bin_label(k))
    for n in ("digits", "sec_label", "atm", "water", "exit", "level6"):
        put(n, small(n))
    return img


def murals():
    img = Image.new("RGB", MURAL_SIZE, (16, 17, 21))
    for q, (x0, y0, _x1, _y1) in MURALS.items():
        img.paste(mural(q), (x0, y0))
    return img


# ---------------- tiling surfaces ----------------
def _noise(n, octaves, seed, persistence=0.55):
    """Tileable value noise in 0..1 (n x n)."""
    rng = np.random.default_rng(seed)
    out = np.zeros((n, n), np.float32)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        k = 2 ** (o + 2)
        g = rng.random((k, k)).astype(np.float32)
        im = Image.fromarray((np.tile(g, (3, 3)) * 255).astype(np.uint8)).resize((3 * n, 3 * n), Image.BICUBIC)
        out += amp * np.asarray(im, np.float32)[n:2 * n, n:2 * n] / 255.0
        tot += amp
        amp *= persistence
    return out / tot


def concrete(n=1024, seed=3, joints=2):
    """Polished concrete, tile = 6 m: mottled grey, fine aggregate, saw-cut joints every 3 m."""
    m = _noise(n, 6, seed)
    fine = np.random.default_rng(seed + 1).random((n, n)).astype(np.float32)
    v = 0.52 + (m - 0.5) * 0.30 + (fine - 0.5) * 0.05
    warm = _noise(n, 3, seed + 2) - 0.5
    rgb = np.stack([v + warm * 0.03, v + warm * 0.012, v - warm * 0.03], -1)
    step = n // joints
    for k in range(joints):
        rgb[k * step:k * step + 3, :, :] *= 0.55
        rgb[:, k * step:k * step + 3, :] *= 0.55
    return Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8))


def mosaic(n=512, cells=16, seed=5):
    """Stainless mosaic tile for bar and counter fronts, tile = 0.8 m."""
    rng = np.random.default_rng(seed)
    img = np.zeros((n, n, 3), np.float32) + 0.16
    s = n // cells
    for i in range(cells):
        for j in range(cells):
            v = 0.50 + rng.random() * 0.34
            y0, x0 = i * s + 2, j * s + 2
            g = np.linspace(1.12, 0.86, s - 4)[:, None]
            img[y0:y0 + s - 4, x0:x0 + s - 4, :] = (v * g)[:, :, None] * np.array([0.96, 0.98, 1.0])
    return Image.fromarray(np.clip(img * 255, 0, 255).astype(np.uint8))


def wood(n=512, slats=8, seed=9):
    """Vertical oak slats with dark gaps, tile = 1 m."""
    rng = np.random.default_rng(seed)
    img = np.zeros((n, n, 3), np.float32)
    w = n // slats
    grain = np.asarray(Image.fromarray((_noise(n, 5, seed) * 255).astype(np.uint8)).resize((n // 8, n)).resize((n, n)), np.float32) / 255
    for k in range(slats):
        tone = 0.80 + rng.random() * 0.3
        col = np.array([0.56, 0.38, 0.22]) * tone
        x0 = k * w
        img[:, x0 + 3:x0 + w - 3, :] = col * (0.82 + 0.36 * grain[:, x0 + 3:x0 + w - 3, None])
        img[:, x0:x0 + 3, :] = 0.03
        img[:, x0 + w - 3:x0 + w, :] = 0.03
    return Image.fromarray(np.clip(img * 255, 0, 255).astype(np.uint8))


def ceiling(n=512, seed=13):
    """Sprayed dark acoustic ceiling, tile = 4 m."""
    m = _noise(n, 6, seed, 0.7)
    fine = np.random.default_rng(seed).random((n, n)).astype(np.float32)
    v = 0.085 + (m - 0.5) * 0.05 + (fine - 0.5) * 0.04
    return Image.fromarray(np.clip(np.stack([v, v, v * 1.04], -1) * 255, 0, 255).astype(np.uint8))


# ---------------- LED: the ribbon board along the concourse wall and round the columns, the ceiling light chase ----------------
RIBBON_SIZE = (8192, 256)     # T_CC_Ribbon: one run of the ribbon, 1 m high (256 px to the metre); it repeats and scrolls
RIBBON_M = 32.0
CHASE_SIZE = (2048, 16)       # T_CC_Chase: one run of the ceiling light lines; pulses of colour travel along the white
CHASE_M = 48.0
GOLD, CYAN, MAGENTA, WHITE = (236, 188, 98), (48, 214, 240), (236, 56, 140), (250, 250, 250)


def led_dots(img, pitch=8, lit=6):
    """The picture as an LED board shows it: a grid of lit squares on black."""
    a = np.asarray(img, np.uint8).copy()
    yy, xx = np.mgrid[0:a.shape[0], 0:a.shape[1]]
    a[((yy % pitch) >= lit) | ((xx % pitch) >= lit)] = 0
    return Image.fromarray(a)


def ribbon():
    W, H = RIBBON_SIZE
    img = Image.new("RGB", (W, H), (3, 3, 5))
    d = ImageDraw.Draw(img)
    cy = H // 2

    def diamond(x, c):
        d.polygon([(x, cy - 44), (x + 44, cy), (x, cy + 44), (x - 44, cy)], fill=c)
        return 44

    def chevrons(x, c):
        for i in range(4):
            x0 = x + i * 70
            d.polygon([(x0, cy - 62), (x0 + 30, cy - 62), (x0 + 84, cy), (x0 + 30, cy + 62), (x0, cy + 62), (x0 + 54, cy)],
                      fill=tuple(int(v * (0.35 + 0.65 * i / 3)) for v in c))
        return 4 * 70 + 30

    items = [("t", "OBSIDIAN STADIUM", BLACK, 146, GOLD, 0.06), ("d", GOLD), ("t", "ARIZONA RAE", BLACK, 168, WHITE, 0.04),
             ("t", "LIVE TONIGHT", BOLD, 122, MAGENTA, 0.08), ("c", CYAN), ("t", "WELCOME", MED, 122, WHITE, 0.14),
             ("d", CYAN), ("t", "STAGEVERSE", BLACK, 146, CYAN, 0.12), ("c", MAGENTA)]
    widths = []
    for it in items:
        widths.append(text_w(d, it[1], font(it[2], it[3]), it[5]) if it[0] == "t" else 88 if it[0] == "d" else 310)
    gap = (W - sum(widths)) / len(items)
    assert gap > 60, f"the ribbon's messages do not fit ({gap:.0f} px between them)"
    x = gap / 2
    for it, w in zip(items, widths):
        if it[0] == "t":
            tracked(d, (x, cy - 4), it[1], font(it[2], it[3]), it[4], it[5])
        elif it[0] == "d":
            diamond(x + 44, it[1])
        else:
            chevrons(x, it[1])
        x += w + gap
    for y0 in (10, H - 22):                                     # a gold line top and bottom, unbroken round the building
        d.rectangle([0, y0, W, y0 + 11], fill=GOLD)
    return led_dots(glow(img, 7, 0.55))


def chase():
    W, H = CHASE_SIZE
    a = np.zeros((H, W, 3), float)
    a[:] = np.array((255, 246, 232)) * 0.5
    x = np.arange(W)
    for at, c in ((0.06, GOLD), (0.31, CYAN), (0.56, MAGENTA), (0.81, WHITE)):
        dx = (x - at * W) % W                                    # a bright head with a long tail behind it
        tail = np.exp(-dx / (0.085 * W)) * (dx < 0.2 * W)
        a = a * (1.0 - tail[None, :, None]) + tail[None, :, None] * np.array(c, float)[None, None, :]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


TILES = {"T_CC_Concrete": concrete, "T_CC_Mosaic": mosaic, "T_CC_Wood": wood, "T_CC_Ceiling": ceiling}
