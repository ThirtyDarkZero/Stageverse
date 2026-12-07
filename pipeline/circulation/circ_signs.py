"""Wayfinding sign art for the stadium's stairs, elevators and tunnels, drawn with Pillow into one atlas.

Every sign is a dark panel with white lettering and a colour bar that says where it leads: green for the lower bowl
and the floor, gold for every level. Arrows and pictograms are drawn as shapes, so no font has to carry them.
    atlas(), regions = build()      regions: art name -> (x0, y0, x1, y1) pixels in the atlas
"""
from PIL import Image, ImageDraw, ImageFont

SANS = "/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
SANS_FALLBACK = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
SIZE = 4096         # the atlas is this wide
HEIGHT = 4096       # and this tall
PANEL = (16, 18, 22)
WHITE = (244, 244, 240)
GREY = (170, 174, 180)
GREEN = (22, 178, 96)
GOLD = (214, 170, 98)
BLUE = (60, 140, 230)
PX = 400            # pixels per metre


def font(size):
    try:
        return ImageFont.truetype(SANS, size)
    except OSError:
        return ImageFont.truetype(SANS_FALLBACK, size)


def fit(d, text, box_w, size):
    """The largest font up to `size` at which text fits box_w."""
    while size > 8:
        f = font(size)
        if d.textlength(text, font=f) <= box_w:
            return f
        size -= 2
    return font(8)


def arrow(d, c, r, way, fill):
    """A bold arrow in a circle of radius r at c; way: 'L', 'R', 'U', 'D'."""
    x, y = c
    pts = [(-0.9, 0.0), (-0.1, -0.8), (-0.1, -0.3), (0.9, -0.3), (0.9, 0.3), (-0.1, 0.3), (-0.1, 0.8)]   # points left
    rot = {"L": lambda p: p, "R": lambda p: (-p[0], p[1]), "U": lambda p: (p[1], p[0]), "D": lambda p: (p[1], -p[0])}[way]
    d.polygon([(x + rot(p)[0] * r, y + rot(p)[1] * r) for p in pts], fill=fill)


def icon_stairs(d, box, fill):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    n = 4
    pts = [(x0, y1)]
    for i in range(n):
        pts += [(x0 + w * i / n, y1 - h * (i + 1) / (n + 1)), (x0 + w * (i + 1) / n, y1 - h * (i + 1) / (n + 1))]
    pts += [(x1, y1)]
    d.polygon(pts, fill=fill)
    r = h * 0.11
    d.ellipse([x0 + w * 0.30 - r, y0 - r * 0.2, x0 + w * 0.30 + r, y0 + r * 1.8], fill=fill)


def icon_lift(d, box, fill):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    t = max(int(h * 0.09), 3)
    d.rectangle([x0, y0, x1, y1], outline=fill, width=t)
    cx = (x0 + x1) / 2
    d.polygon([(cx, y0 + h * 0.16), (cx - w * 0.24, y0 + h * 0.44), (cx + w * 0.24, y0 + h * 0.44)], fill=fill)
    d.polygon([(cx, y1 - h * 0.16), (cx - w * 0.24, y1 - h * 0.44), (cx + w * 0.24, y1 - h * 0.44)], fill=fill)


def panel(w_m, h_m, bar=GOLD):
    w, h = int(round(w_m * PX)), int(round(h_m * PX))
    img = Image.new("RGB", (w, h), PANEL)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, max(int(h * 0.07), 6), h], fill=bar)
    d.rectangle([0, 0, w - 1, h - 1], outline=(52, 56, 62), width=2)
    return img, d, w, h


def header(w_m, h_m, icon, title, sub, chip=None, way=None):
    """Over a door: pictogram, a title, a line under it, and (green) where it also leads, with an arrow if it is
    along the concourse."""
    img, d, w, h = panel(w_m, h_m, GREEN if chip and not way else GOLD)
    pad = int(h * 0.2)
    isz = int(h * (0.40 if way else 0.60))
    ib = (pad + int(h * 0.1), (h - isz) // 2, pad + int(h * 0.1) + isz, (h + isz) // 2)
    (icon_stairs if icon == "stairs" else icon_lift)(d, ib, WHITE)
    x = ib[2] + int(h * (0.14 if way else 0.22))
    right = w - pad
    if chip:
        cw = int(w * (0.46 if way else 0.40))
        cx0 = w - pad - cw
        d.rounded_rectangle([cx0, pad, w - pad, h - pad], radius=int(h * 0.12), fill=GREEN)
        ax = 0
        if way:
            ax = int(h * 0.34)
            arrow(d, (cx0 + ax * 0.8 if way == "L" else w - pad - ax * 0.8, h / 2), ax * 0.5, way, WHITE)
        tx0 = cx0 + (ax * 1.45 if way == "L" else int(h * 0.10))
        tw = cw - int(h * 0.20) - (ax * 1.35 if way else 0)
        lines = chip.split("\n")
        fs = min(fit(d, ln, tw, int(h * 0.26)).size for ln in lines)
        f = font(fs)
        y = h / 2 - (len(lines) - 1) * fs * 0.6
        for ln in lines:
            d.text((tx0 + tw / 2, y), ln, font=f, fill=WHITE, anchor="mm")
            y += fs * 1.2
        right = cx0 - int(h * 0.15)
    f1 = fit(d, title, right - x, int(h * 0.44))
    d.text((x, h * 0.40), title, font=f1, fill=WHITE, anchor="lm")
    f2 = fit(d, sub, right - x, int(h * 0.20))
    d.text((x, h * 0.74), sub, font=f2, fill=GREY, anchor="lm")
    return img


def blade(w_m, h_m, icon, line1, line2, bar=GOLD, way=None):
    img, d, w, h = panel(w_m, h_m, bar)
    pad = int(h * 0.16)
    x = pad + int(h * 0.08)
    if way:
        r = h * 0.26
        arrow(d, (x + r, h / 2), r, way, GREEN if bar == GREEN else WHITE)
        x += int(2 * r + h * 0.12)
    elif icon:
        ib = (x, pad + int(h * 0.04), x + int(h * 0.56), h - pad - int(h * 0.04))
        (icon_stairs if icon == "stairs" else icon_lift)(d, ib, WHITE)
        x = ib[2] + int(h * 0.16)
    f1 = fit(d, line1, w - pad - x, int(h * 0.34))
    d.text((x, h * 0.36), line1, font=f1, fill=WHITE, anchor="lm")
    f2 = fit(d, line2, w - pad - x, int(h * 0.22))
    d.text((x, h * 0.72), line2, font=f2, fill=GREEN if bar == GREEN else GREY, anchor="lm")
    return img


def plate(w_m, h_m, text, bar=GOLD):
    img, d, w, h = panel(w_m, h_m, bar)
    f = fit(d, text, w - h * 0.6, int(h * 0.5))
    d.text((w / 2 + h * 0.04, h / 2), text, font=f, fill=WHITE, anchor="mm")
    return img


def directory(w_m, h_m, rows, title):
    """A list of where a stair leads: rows of (way, text, colour)."""
    img, d, w, h = panel(w_m, h_m)
    pad = int(w * 0.06)
    f = fit(d, title, w - 2 * pad, int(h * 0.11))
    d.text((pad + 6, h * 0.10), title, font=f, fill=GREY, anchor="lm")
    d.line([(pad, h * 0.19), (w - pad, h * 0.19)], fill=(70, 74, 80), width=2)
    rh = (h * 0.78) / len(rows)
    fs = min(fit(d, t, w - 2 * pad - rh * 0.9, int(rh * 0.5)).size for _, t, _ in rows)
    for i, (way, text, col) in enumerate(rows):
        y = h * 0.21 + rh * (i + 0.5)
        arrow(d, (pad + rh * 0.36, y), rh * 0.3, way, col)
        d.text((pad + rh * 0.9, y), text, font=font(fs), fill=WHITE if col != GREEN else GREEN, anchor="lm")
    return img


def totem(w_m, h_m):
    img, d, w, h = panel(w_m, h_m, GREEN)
    arrow(d, (w / 2 + 4, h * 0.12), w * 0.2, "U", GREEN)
    for text, size, col, y in (("EXIT", 0.30, WHITE, 0.29), ("STAIRS", 0.20, WHITE, 0.42), ("+", 0.14, GREY, 0.50),
                               ("ELEVATOR", 0.20, WHITE, 0.58), ("ALL LEVELS", 0.15, GREEN, 0.70)):
        f = fit(d, text, w * 0.78, int(w * size))
        d.text((w / 2 + 4, h * y), text, font=f, fill=col, anchor="mm")
    icon_stairs(d, (w * 0.20, h * 0.81, w * 0.44, h * 0.92), GREY)
    icon_lift(d, (w * 0.58, h * 0.81, w * 0.80, h * 0.92), GREY)
    return img


LOWER = "LOWER BOWL\n& FLOOR SEATS"
LIME = (170, 255, 60)           # StageVerse


def stageverse(w_px, h_px):
    """The StageVerse wordmark: lime on near-black, with its line under it."""
    img = Image.new("RGB", (w_px, h_px), (14, 14, 16))
    d = ImageDraw.Draw(img)
    for k in range(9):                                        # a fan of light from the lower left, as on its posters
        x = -h_px * 0.6 + k * w_px * 0.13
        c = tuple(int(a * t + b * (1 - t)) for a, b, t in zip(LIME, (14, 14, 16), [0.05 + 0.012 * (k % 3)] * 3))
        d.polygon([(x, h_px), (x + w_px * 0.035, h_px), (x + w_px * 0.035 + h_px * 0.9, 0), (x + h_px * 0.9, 0)], fill=c)
    f = fit(d, "STAGEVERSE", w_px * 0.80, int(h_px * 0.42))
    wd_ = d.textlength("STAGE", font=f)
    x0 = (w_px - d.textlength("STAGEVERSE", font=f)) / 2
    d.text((x0, h_px * 0.42), "STAGE", font=f, fill=WHITE, anchor="lm")
    d.text((x0 + wd_, h_px * 0.42), "VERSE", font=f, fill=LIME, anchor="lm")
    d.rectangle([x0, h_px * 0.66, x0 + w_px * 0.09, h_px * 0.66 + max(h_px * 0.02, 3)], fill=LIME)
    f2 = fit(d, "EVERY SHOW, FRONT ROW", w_px * 0.5, int(h_px * 0.11))
    d.text((x0, h_px * 0.80), "EVERY SHOW, FRONT ROW", font=f2, fill=GREY, anchor="lm")
    d.rectangle([0, 0, w_px - 1, h_px - 1], outline=(60, 64, 60), width=3)
    return img


def daysheet(w_px, h_px):
    """The production office's day sheet: the running order of a show day."""
    img = Image.new("RGB", (w_px, h_px), (236, 232, 222))
    d = ImageDraw.Draw(img)
    ink, soft = (18, 18, 20), (110, 106, 100)
    pad = int(w_px * 0.07)
    d.rectangle([0, 0, w_px, int(h_px * 0.15)], fill=ink)
    d.text((pad, h_px * 0.055), "DAY SHEET", font=fit(d, "DAY SHEET", w_px * 0.6, int(h_px * 0.07)), fill=WHITE, anchor="lm")
    d.text((pad, h_px * 0.115), "ARIZONA RAE  ·  HEAVEN IN HIGH HEELS TOUR", font=fit(d, "ARIZONA RAE  ·  HEAVEN IN HIGH HEELS TOUR", w_px - 2 * pad, int(h_px * 0.03)), fill=GOLD, anchor="lm")
    rows = [("08:00", "LOAD IN  ·  RIGGING"), ("11:00", "LIGHTS, VIDEO, AUDIO"), ("13:00", "CREW LUNCH  ·  CATERING"),
            ("15:00", "SOUND CHECK"), ("16:30", "DANCERS  ·  STAGE BLOCKING"), ("17:30", "WARDROBE  ·  HAIR + MAKE-UP"),
            ("18:30", "DOORS"), ("19:45", "DJ SET"), ("21:00", "ARIZONA RAE"), ("22:45", "CURFEW  ·  LOAD OUT")]
    y0, rh = h_px * 0.20, h_px * 0.071
    fs = min(fit(d, t, w_px * 0.60, int(rh * 0.42)).size for _, t in rows)
    for i, (t, what) in enumerate(rows):
        y = y0 + rh * (i + 0.5)
        hot = what in ("DOORS", "ARIZONA RAE")
        if hot:
            d.rectangle([pad * 0.5, y - rh * 0.42, w_px - pad * 0.5, y + rh * 0.42], fill=ink)
        d.text((pad, y), t, font=font(fs), fill=GOLD if hot else soft, anchor="lm")
        d.text((pad + w_px * 0.22, y), what, font=font(fs), fill=WHITE if hot else ink, anchor="lm")
        d.line([(pad, y + rh * 0.5), (w_px - pad, y + rh * 0.5)], fill=(200, 196, 186), width=1)
    d.text((pad, h_px * 0.955), "STAGEVERSE PRODUCTION  ·  ALL TIMES LOCAL", font=fit(d, "STAGEVERSE PRODUCTION  ·  ALL TIMES LOCAL", w_px - 2 * pad, int(h_px * 0.022)), fill=soft, anchor="lm")
    return img


def brand_arts():
    """The naming sponsor's, StageVerse's and the tour's boards for the bare walls of the stairs, tunnels and
    backstage: the same art the concourse and the showrooms carry (obsidian_art, concourse_art)."""
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    for sub in ("obsidian", "concourse"):
        if str(root / sub) not in sys.path:
            sys.path.insert(0, str(root / sub))
    import concourse_art
    import obsidian_art
    big = lambda im, k=2: im.resize((im.width * k, im.height * k), Image.LANCZOS)  # noqa: E731

    def obsidian(w_px, h_px):
        img = Image.new("RGB", (w_px, h_px), obsidian_art.INK)
        img.paste(obsidian_art.wordmark(w_px, int(h_px * 0.44)).convert("RGB"), (0, int(h_px * 0.14)))
        obsidian_art.gold_text(img, (w_px / 2, h_px * 0.78), "3.8 L TWIN-TURBO V8  ·  LAUNCHING 2028",
                               obsidian_art.font(obsidian_art.SANS, int(h_px * 0.07)), tracking=0.3, anchor="mm")
        ImageDraw.Draw(img).rectangle([0, 0, w_px - 1, h_px - 1], outline=obsidian_art.BRONZE, width=3)
        return img
    return {"brand_obsidian": obsidian(960, 320),
            "brand_crest": obsidian_art.banner("crest").convert("RGB"),
            "brand_obsidian_v8": big(concourse_art.poster("obsidian")).convert("RGB"),
            "brand_stageverse": stageverse(960, 320),
            "brand_stageverse_poster": big(concourse_art.poster("stageverse")).convert("RGB"),
            "brand_tour": big(concourse_art.poster("tour")).convert("RGB"),
            "bs_daysheet": daysheet(600, 800)}


def arts():
    """art name -> image. Sizes in metres are the sizes the signs are hung at."""
    a = {
        "door_stairs_link": header(1.8, 0.5, "stairs", "STAIRS", "ALL LEVELS", LOWER),
        "door_stairs_L": header(1.8, 0.5, "stairs", "STAIRS", "UPPER LEVELS", LOWER, "L"),
        "door_stairs_R": header(1.8, 0.5, "stairs", "STAIRS", "UPPER LEVELS", LOWER, "R"),
        "door_stairs": header(1.8, 0.5, "stairs", "STAIRS", "SUITES  MAIN CONCOURSE  300"),
        "door_lift": header(2.0, 0.5, "lift", "ELEVATOR", "ALL LEVELS", LOWER),
        "blade_stairs_link": blade(1.2, 0.45, "stairs", "STAIRS", "LOWER BOWL & FLOOR", GREEN),
        "blade_stairs": blade(1.2, 0.45, "stairs", "STAIRS", "200  SUITES  300"),
        "blade_ahead": blade(1.2, 0.45, None, "LOWER BOWL & FLOOR", "STAIRS + ELEVATOR AHEAD", GREEN, "U"),
        "blade_lift": blade(1.2, 0.45, "lift", "ELEVATOR", "LOWER BOWL & FLOOR", GREEN),
        "plate_lift": None,
        "well_dir_link": directory(1.4, 0.9, [("U", "300 LEVEL", GOLD), ("D", "SUITE LEVELS 5 AND 4", GOLD),
                                              ("D", "200 LEVEL", GOLD), ("D", "LOWER BOWL & FLOOR SEATS", GREEN)],
                                   "MAIN CONCOURSE"),
        "well_dir": directory(1.4, 0.9, [("U", "300 LEVEL", GOLD), ("D", "SUITE LEVELS 5 AND 4", GOLD),
                                         ("D", "200 LEVEL", GOLD)], "MAIN CONCOURSE"),
        "well_down": blade(1.4, 0.45, None, "LOWER BOWL & FLOOR SEATS", "KEEP GOING DOWN", GREEN, "D"),
        "to_bowl": blade(1.6, 0.4, None, "LOWER BOWL & FLOOR SEATS", "THROUGH THE TUNNEL", GREEN, "U"),
        "to_bowl_L": blade(2.0, 0.5, None, "LOWER BOWL & FLOOR SEATS", "THIS WAY", GREEN, "L"),
        "to_bowl_R": blade(2.0, 0.5, None, "LOWER BOWL & FLOOR SEATS", "THIS WAY", GREEN, "R"),
        "bowl_door": blade(1.6, 0.4, None, "LOWER BOWL", "FLOOR SEATS: DOWN ANY AISLE", GREEN, "U"),
        "totem_up": totem(0.6, 1.2),
        # backstage (pipeline/circulation/backstage.py)
        "bs_stage_ahead": blade(1.6, 0.4, None, "STAGE", "THIS WAY", GREEN, "U"),
        "bs_stage_L": blade(1.6, 0.45, None, "STAGE", "THIS WAY", GREEN, "L"),
        "bs_stage_R": blade(1.6, 0.45, None, "STAGE", "THIS WAY", GREEN, "R"),
        "bs_backstage": blade(1.6, 0.4, None, "BACKSTAGE", "ARTISTS AND CREW ONLY"),
        "bs_artist": plate(1.6, 0.4, "ARIZONA RAE"),
        "bs_dancers": plate(1.2, 0.3, "DANCERS"),
        "bs_wardrobe": plate(1.2, 0.3, "WARDROBE"),
        "bs_catering": plate(1.2, 0.3, "CATERING"),
        "bs_production": plate(1.2, 0.3, "PRODUCTION OFFICE"),
    }
    img, d, w, h = panel(0.5, 0.5)
    icon_lift(d, (w * 0.28, h * 0.2, w * 0.76, h * 0.8), WHITE)
    a["plate_lift"] = img
    a.update(brand_arts())
    for key, text, col in (("level_lower_bowl", "LOWER BOWL & FLOOR", GREEN), ("level_200_concourse", "200 LEVEL", GOLD),
                           ("level_suite_level_4", "SUITE LEVEL 4", GOLD), ("level_suite_level_5", "SUITE LEVEL 5", GOLD),
                           ("level_main_concourse", "MAIN CONCOURSE", GOLD), ("level_300_level", "300 LEVEL", GOLD)):
        a[key] = plate(1.2, 0.3, text, col)
    return a


def build():
    """-> (atlas image, {art: (x0, y0, x1, y1)}), packed in rows."""
    A = Image.new("RGB", (SIZE, HEIGHT), PANEL)
    regions = {}
    x = y = row = 0
    gap = 8
    for name, img in sorted(arts().items(), key=lambda kv: (-kv[1].height, kv[0])):
        if x + img.width > SIZE:
            x, y, row = 0, y + row + gap, 0
        if y + img.height > HEIGHT:
            raise RuntimeError("the sign atlas is full")
        A.paste(img, (x, y))
        regions[name] = (x, y, x + img.width, y + img.height)
        x += img.width + gap
        row = max(row, img.height)
    return A, regions


def lace(n=512):
    """One tile of black floral lace as a cut-out: white is thread, black is open. It repeats in both directions
    (the wardrobe's sheer pieces, slot WardrobeLace)."""
    import math
    img = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(img)
    step = n // 16
    for k in range(-n, 2 * n, step):                                 # the net
        d.line([(k, 0), (k + n, n)], fill=255, width=3)
        d.line([(k, n), (k + n, 0)], fill=255, width=3)

    def petal(cx, cy, ang, r0, r1, wide, fill):
        pts = []
        for t in range(0, 361, 20):
            a = math.radians(t)
            x, y = (r0 + r1) / 2 + (r1 - r0) / 2 * math.cos(a), wide * math.sin(a)
            pts.append((cx + x * math.cos(ang) - y * math.sin(ang), cy + x * math.sin(ang) + y * math.cos(ang)))
        d.polygon(pts, fill=fill)

    def flower(cx, cy, r, turn, petals=6):
        for i in range(petals):
            a = turn + i * 2 * math.pi / petals
            petal(cx, cy, a, r * 0.18, r, r * 0.30, 255)
            petal(cx, cy, a, r * 0.42, r * 0.80, r * 0.12, 0)        # each petal is worked open
        d.ellipse([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2], fill=255)
        d.ellipse([cx - r * 0.08, cy - r * 0.08, cx + r * 0.08, cy + r * 0.08], fill=0)

    def leaf(x0, y0, x1, y1):
        a = math.atan2(y1 - y0, x1 - x0)
        L = math.hypot(x1 - x0, y1 - y0)
        petal(x0, y0, a, 0, L, L * 0.22, 255)
        d.line([(x0, y0), (x1, y1)], fill=0, width=2)

    for ox in (-n, 0, n):
        for oy in (-n, 0, n):
            for fx, fy, r, turn in ((0.25, 0.25, 0.20, 0.2), (0.75, 0.75, 0.20, 0.7), (0.75, 0.22, 0.11, 0.0), (0.25, 0.78, 0.11, 0.4)):
                flower(ox + fx * n, oy + fy * n, r * n, turn)
            for x0, y0, x1, y1 in ((0.47, 0.30, 0.60, 0.44), (0.53, 0.70, 0.40, 0.56), (0.02, 0.50, 0.14, 0.60), (0.98, 0.50, 0.86, 0.40),
                                   (0.50, 0.02, 0.60, 0.12), (0.50, 0.98, 0.40, 0.88)):
                leaf(ox + x0 * n, oy + y0 * n, ox + x1 * n, oy + y1 * n)
    return img.convert("RGB")


def uv_rect(region):
    x0, y0, x1, y1 = region
    return (x0 / SIZE, 1 - y1 / HEIGHT, x1 / SIZE, 1 - y0 / HEIGHT)


if __name__ == "__main__":
    import sys
    A, R = build()
    A.save(sys.argv[1] if len(sys.argv) > 1 else "T_Circ_Signs.png")
    print(len(R), "signs")
