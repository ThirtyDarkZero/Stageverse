"""The band's risers and its standing gear, modelled at real size.

Risers are built in the kit frame (metres, +x toward the audience, z 0 = field floor). Each player's gear is built
in that player's own frame: origin on the riser top where they stand, facing -y (the way the scanned people face
in Blender), +x is their left. Placing the gear with the player's own location and yaw lines everything up.
"""
from __future__ import annotations

import math

import numpy as np

from geo import Soup, frame_from, rot_x, rot_z

# ---------------------------------------------------------------- risers
TAPE = 0.05


def riser(s: Soup, r: dict, deck_z: float, stairs_side: int):
    """Rolling-riser block with LED fascia on every face the audience can see, white edge tape, a rail on tall
    ones, and stairs on the outer side (stairs_side +1 = +y, -1 = -y, 0 = none)."""
    x, y, w, d, h = r["x"], r["y"], r["w"], r["d"], r["h"]
    z0, z1 = deck_z, deck_z + h
    # the structure: black carpeted top, black back, LED front/sides set 2 cm into a black frame
    s.box((x, y, z1 - 0.01), (w, d, 0.02), "BandCarpet")
    s.box((x, y, (z0 + z1) / 2), (w - 0.04, d - 0.04, h - 0.02), "BandBlack",
          mats={"+x": "BandLED", "+y": "BandLED", "-y": "BandLED"})
    # frame ribs between LED panels (every 1.2 m) and the edge tape
    for k in np.arange(-d / 2, d / 2 + 1e-6, 1.2 if d > 2.4 else d):
        s.box((x + w / 2 - 0.005, y + k, (z0 + z1) / 2), (0.03, 0.04, h), "BandBlack")
    s.box((x + w / 2, y, z1 - TAPE / 2), (0.02, d, TAPE), "BandTape")
    s.box((x, y + d / 2, z1 - TAPE / 2), (w, 0.02, TAPE), "BandTape")
    s.box((x, y - d / 2, z1 - TAPE / 2), (w, 0.02, TAPE), "BandTape")
    s.box((x + w / 2 - 0.15, y, z1 + 0.002), (0.05, d - 0.1, 0.004), "BandTape")  # front-edge glow-tape line
    if h >= 1.5:  # safety rail on the back and the open (outer) side
        rz = z1 + 1.05
        back = x - w / 2 + 0.06
        for py in np.linspace(y - d / 2 + 0.06, y + d / 2 - 0.06, 5):
            s.tube((back, py, z1), (back, py, rz), 0.025, "Chrome")
        s.tube((back, y - d / 2 + 0.06, rz), (back, y + d / 2 - 0.06, rz), 0.03, "Chrome")
        s.tube((back, y - d / 2 + 0.06, z1 + 0.5), (back, y + d / 2 - 0.06, z1 + 0.5), 0.02, "Chrome")
    if stairs_side:
        n = max(2, round(h / 0.2))
        rise, run = h / n, 0.28
        sy = y + stairs_side * (d / 2)
        for i in range(n):
            zt = z0 + rise * (i + 1)
            yy = sy + stairs_side * run * (n - i - 0.5)
            s.box((x - w / 2 + 0.7, yy, (z0 + zt) / 2), (1.2, run, zt - z0), "BandBlack",
                  mats={"+z": "BandCarpet"})
            s.box((x - w / 2 + 0.7, yy + stairs_side * (run / 2 - 0.02), zt - 0.01), (1.2, 0.03, 0.02), "BandTape")


def risers(band: dict) -> Soup:
    s = Soup()
    for r in band["risers"]:
        side = 0
        if r.get("stairs") == "out":
            side = 1 if r["y"] > 0 else -1
        riser(s, r, band["deck_z"], side)
    return s


# ---------------------------------------------------------------- gear (player frame: faces -y, +x = left)
def wedge(s: Soup, c, yaw=0.0):
    """Floor monitor wedge, angled up at the player standing behind it (+y of it)."""
    R = rot_z(yaw) @ rot_x(-35)
    s.box(np.asarray(c) + [0, 0, 0.16], (0.62, 0.42, 0.32), "BandBlack", R=R, mats={"+y": "Speaker"})


def amp(s: Soup, c, stack=1):
    """Guitar/bass cabinet stack with a head on top (faces -y, the player's back is to the LED columns)."""
    x, y, z = c
    for i in range(stack):
        s.box((x, y, z + 0.38 + 0.76 * i), (0.76, 0.36, 0.74), "BandBlack", mats={"-y": "Speaker"})
        s.box((x, y - 0.181, z + 0.38 + 0.76 * i), (0.70, 0.01, 0.68), "Speaker")
    s.box((x, y, z + 0.76 * stack + 0.13), (0.74, 0.28, 0.26), "AmpHead", mats={"-y": "AmpPanel"})
    for k in range(6):
        s.cyl((x - 0.27 + 0.11 * k, y - 0.14, z + 0.76 * stack + 0.1), 0.014, 0.025, "Chrome", axis=(0, -1, 0), seg=10)


def drum_kit() -> tuple[Soup, dict]:
    """A rock kit set up round a drummer sitting at the origin facing -y. Returns the soup and the strike points
    (player frame) the drummer's sticks hit."""
    s = Soup()
    # throne
    s.cyl((0, 0.06, 0), 0.03, 0.5, "Chrome")
    for a in (90, 210, 330):
        d = np.array([math.cos(math.radians(a)), math.sin(math.radians(a)), 0])
        s.tube(np.array([0, 0.06, 0.18]), np.array([0, 0.06, 0.005]) + 0.3 * d, 0.012, "Chrome", seg=6)
    s.cyl((0, 0.06, 0.5), 0.19, 0.08, "DrumThrone")
    # kick: 22" x 18", resonant head toward the audience with the club wordmark (LED ring)
    s.cyl((0.0, -0.42, 0.29), 0.28, 0.46, "DrumShell", axis=(0, -1, 0), cap_mat="DrumHead")
    s.cyl((0.0, -0.885, 0.29), 0.26, 0.004, "KickLogo", axis=(0, -1, 0))
    for sx in (-1, 1):
        s.tube((sx * 0.2, -0.75, 0.12), (sx * 0.32, -0.85, 0.0), 0.012, "Chrome", seg=6)
    # pedal
    s.box((0, -0.3, 0.03), (0.1, 0.25, 0.03), "Chrome")
    s.box((0.34, -0.3, 0.03), (0.1, 0.25, 0.03), "Chrome")
    pts = {}
    # snare (14") between the knees, a little left
    sn = np.array([0.14, -0.36, 0.62])
    s.cyl(sn - [0, 0, 0.14], 0.178, 0.14, "DrumShell", cap_mat="DrumHead")
    s.tube(sn - [0, 0, 0.15], (0.14, -0.36, 0.0), 0.012, "Chrome", seg=6)
    pts["snare"] = sn + [0, 0.02, 0.005]
    # hi-hat (14") left of the snare
    hh = np.array([0.42, -0.36, 0.86])
    s.tube((0.42, -0.36, 0.0), hh, 0.012, "Chrome", seg=6)
    s.cymbal(hh - [0, 0, 0.02], 0.178, "Cymbal", normal=(0, 0, -1), rise=0.02)
    s.cymbal(hh, 0.178, "Cymbal", rise=0.02)
    pts["hihat"] = hh + [-0.06, 0.06, 0.03]
    # rack tom (12") on the kick, floor tom (16") right
    rt = np.array([-0.02, -0.58, 0.72])
    s.cyl(rt, 0.155, 0.22, "DrumShell", axis=(0, 0.42, 0.9), cap_mat="DrumHead")
    pts["tom"] = rt + np.array([0, 0.42, 0.9]) / np.linalg.norm([0, 0.42, 0.9]) * 0.225
    ft = np.array([-0.46, -0.34, 0.2])
    s.cyl(ft, 0.2, 0.4, "DrumShell", cap_mat="DrumHead")
    for k in range(3):
        a = math.radians(60 + 120 * k)
        s.tube(ft + [0.2 * math.cos(a), 0.2 * math.sin(a), 0.2], ft + [0.25 * math.cos(a), 0.25 * math.sin(a), -0.2],
               0.01, "Chrome", seg=6)
    pts["floortom"] = ft + [0.02, 0.04, 0.405]
    # crash (18") high left, ride (20") high right
    cr = np.array([0.34, -0.74, 1.2])
    s.tube((0.48, -0.9, 0.0), cr, 0.012, "Chrome", seg=6)
    s.cymbal(cr, 0.23, "Cymbal", normal=(0.0, 0.45, 0.9))
    pts["crash"] = cr + [-0.03, 0.12, 0.06]
    rd = np.array([-0.52, -0.66, 1.0])
    s.tube((-0.7, -0.85, 0.0), rd, 0.012, "Chrome", seg=6)
    s.cymbal(rd, 0.255, "Cymbal", normal=(-0.2, 0.35, 0.9))
    pts["ride"] = rd + [0.08, 0.1, 0.04]
    # a drum rug under everything
    s.box((0, -0.35, 0.005), (1.9, 1.7, 0.01), "DrumRug")
    return s, {k: [float(x) for x in v] for k, v in pts.items()}


def keys_rig() -> tuple[Soup, dict]:
    """Two-tier keyboard stand: an 88 below and a synth above, played standing at the origin facing -y."""
    s = Soup()
    pts = {}
    for tier, (z, y, length, depth) in enumerate(((0.98, -0.42, 1.30, 0.32), (1.18, -0.56, 0.95, 0.30))):
        s.box((0, y, z - 0.05), (length, depth, 0.1), "KeysBody")
        n = 52 if tier == 0 else 36
        kw = (length - 0.1) / n
        for i in range(n):  # white keys
            s.box((-length / 2 + 0.05 + kw * (i + 0.5), y + depth / 2 - 0.08, z + 0.006), (kw * 0.92, 0.14, 0.012),
                  "KeysWhite", R=rot_x(-8 if tier else 0))
        for i in range(n):  # black keys: 2-3 pattern
            if i % 7 in (2, 6):
                continue
            s.box((-length / 2 + 0.05 + kw * (i + 1), y + depth / 2 - 0.11, z + 0.02), (kw * 0.55, 0.085, 0.016),
                  "KeysBlack", R=rot_x(-8 if tier else 0))
        s.box((0, y - depth / 2 + 0.06, z + 0.02), (length - 0.1, 0.08, 0.02), "KeysPanel")
        pts[f"tier{tier}"] = [0.0, y + depth / 2 - 0.08, z + 0.02]
    # X-stand
    for sx in (-0.45, 0.45):
        for a in (-1, 1):
            s.tube((sx, -0.5 + a * 0.28, 0.0), (sx, -0.5 - a * 0.1, 1.15), 0.018, "BandBlack", seg=8)
    s.box((0, -0.38, 0.5), (0.95, 0.02, 0.5), "BoothFacade")  # a small LED skirt with the club crest
    return s, pts


def dj_booth() -> tuple[Soup, dict]:
    """A DJ booth: LED-faced plinth, two decks and a mixer, laptop stand. Player at the origin facing -y."""
    s = Soup()
    top = 1.0
    s.box((0, -0.62, top / 2), (1.9, 0.75, top), "BandBlack", mats={"-y": "BoothFacade", "+x": "BoothFacade",
                                                                     "-x": "BoothFacade"})
    s.box((0, -0.62, top + 0.01), (1.92, 0.77, 0.02), "BandTape")
    pts = {}
    for side, x in (("deck_l", 0.52), ("deck_r", -0.52)):
        s.box((x, -0.5, top + 0.05), (0.4, 0.46, 0.08), "DJGear")
        s.cyl((x, -0.52, top + 0.09), 0.1, 0.012, "Chrome")
        pts[side] = [x, -0.43, top + 0.11]
    s.box((0, -0.5, top + 0.05), (0.42, 0.42, 0.08), "DJGear")
    for i in range(4):
        for j in range(5):
            s.cyl((-0.15 + 0.1 * i, -0.62 + 0.06 * j, top + 0.09), 0.012, 0.02, "KeysWhite", seg=8)
    s.box((0, -0.36, top + 0.095), (0.3, 0.05, 0.01), "BandLED")
    pts["mixer"] = [0.0, -0.4, top + 0.12]
    # laptop on a stand, upstage of the decks' line toward the audience? no: on the player's right
    s.box((-0.86, -0.6, top + 0.12), (0.05, 0.2, 0.24), "Chrome")
    s.box((-0.86, -0.6, top + 0.25), (0.36, 0.26, 0.015), "DJGear", R=rot_x(-20))
    s.box((-0.86, -0.52, top + 0.38), (0.36, 0.015, 0.24), "Screen", R=rot_x(-10))
    return s, pts


# ---------------------------------------------------------------- the Hyper3D touring gear (hyper_gear.py)
# Per rig: the pieces to place, in the player frame: (name, bottom-centre point, {turn, tilt, size}). The procedural
# soup keeps what Hyper3D does not make: throne, rug, stands, booth plinth, wedges, mic stand, road case.
HYPER = {
    "DJBooth": [("dj_deck", (0.43, -0.58, 1.0), {}), ("dj_deck", (-0.43, -0.58, 1.0), {}),
                ("dj_mixer", (0.0, -0.55, 1.0), {}), ("laptop_stand", (-0.85, -0.62, 1.0), {"turn": -20})],
    "KeysRig": [("stage_piano", (0.0, -0.55, 0.86), {}), ("synth", (0.0, -0.68, 1.13), {})],
    "DrumKit": [("drum_kit", (-0.08, -0.64, 0.0), {"size": 1.75}),
                ("sample_pad", (0.66, -0.2, 0.66), {"tilt": 50})],
    "GuitarAmp": [("combo_amp", (-0.5, 1.0, 0.42), {}), ("modeller", (0.5, -0.25, 0.0), {})],
    "BassAmp": [("bass_stack", (-0.45, 1.1, 0.0), {}), ("modeller", (0.5, -0.25, 0.0), {})],
}
# where hands and sticks go on the Hyper3D pieces (read off top and side renders of the placed models)
HYPER_PTS = {
    "DJBooth": {"deck_l": [0.43, -0.44, 1.12], "deck_r": [-0.43, -0.44, 1.12], "mixer": [0.0, -0.44, 1.12]},
    "KeysRig": {"tier0": [0.0, -0.34, 0.95], "tier1": [0.0, -0.51, 1.20]},
    "DrumKit": {"snare": [0.18, -0.38, 0.73], "hihat": [0.42, -0.48, 0.90], "crash": [0.64, -0.57, 1.02],
                "ride": [-0.58, -0.54, 1.08], "floortom": [-0.49, -0.31, 0.72], "tom": [0.08, -0.74, 0.90]},
}


def hyper_rig(kind: str) -> tuple[Soup, dict, list]:
    """The procedural parts that go with the Hyper3D pieces: (soup, named points, pieces to place)."""
    s = Soup()
    if kind == "DrumKit":
        s.cyl((0, 0.06, 0), 0.03, 0.5, "Chrome")
        for a in (90, 210, 330):
            d = np.array([math.cos(math.radians(a)), math.sin(math.radians(a)), 0])
            s.tube(np.array([0, 0.06, 0.18]), np.array([0, 0.06, 0.005]) + 0.3 * d, 0.012, "Chrome", seg=6)
        s.cyl((0, 0.06, 0.5), 0.19, 0.08, "DrumThrone")
        s.box((0, -0.45, 0.005), (2.0, 1.8, 0.01), "DrumRug")
        s.tube((0.66, -0.12, 0.0), (0.66, -0.2, 0.66), 0.012, "Chrome", seg=6)  # the pad's stand
        wedge(s, (0.95, -0.75, 0.0), yaw=-35)
    elif kind == "KeysRig":
        for sx in (-0.45, 0.45):  # X-stand under the 88, a second tier on posts behind
            for a in (-1, 1):
                s.tube((sx, -0.55 + a * 0.26, 0.0), (sx, -0.55 - a * 0.1, 0.86), 0.018, "BandBlack", seg=8)
            s.tube((sx, -0.9, 0.0), (sx, -0.9, 1.13), 0.02, "BandBlack", seg=8)
            s.tube((sx, -0.9, 1.12), (sx, -0.68, 1.12), 0.015, "BandBlack", seg=8)
        s.box((0, -0.86, 0.45), (0.95, 0.02, 0.5), "BoothFacade")  # LED skirt with the crest, audience side
        wedge(s, (0.0, -1.25, 0.0))
    elif kind == "DJBooth":
        top = 1.0
        s.box((0, -0.62, top / 2), (2.2, 0.8, top), "BandBlack", mats={"-y": "BoothFacade", "+x": "BoothFacade",
                                                                        "-x": "BoothFacade"})
        s.box((0, -0.62, top + 0.01), (2.22, 0.82, 0.02), "BandTape")
        wedge(s, (1.0, -0.2, 0.0), yaw=-80)
    elif kind in ("GuitarAmp", "BassAmp"):
        if kind == "GuitarAmp":
            s.box((-0.5, 1.0, 0.21), (0.72, 0.46, 0.42), "BandBlack", mats={"+z": "Chrome"})  # road case
        wedge(s, (0.0, -1.0, 0.0))
        s.tube((0.0, -0.45, 0.0), (0.0, -0.45, 1.45), 0.01, "BandBlack")
        s.cyl((0.0, -0.45, 0.0), 0.14, 0.02, "BandBlack")
        s.tube((0.0, -0.45, 1.45), (0.0, -0.32, 1.52), 0.008, "BandBlack")
        s.cyl((0.0, -0.32, 1.52), 0.022, 0.16, "Chrome", axis=(0, 0.6, 0.8))
    else:
        raise ValueError(kind)
    return s, {k: list(v) for k, v in HYPER_PTS.get(kind, {}).items()}, HYPER[kind]


def gear(kind: str) -> tuple[Soup, dict]:
    """The standing gear for one player (their frame). Returns (soup, named points)."""
    if kind == "DrumKit":
        s, pts = drum_kit()
        wedge(s, (0.75, -0.75, 0.0), yaw=-35)
    elif kind == "KeysRig":
        s, pts = keys_rig()
        wedge(s, (0.0, -1.15, 0.0))
    elif kind == "DJBooth":
        s, pts = dj_booth()
        wedge(s, (0.9, -0.2, 0.0), yaw=-80)
    elif kind in ("GuitarAmp", "BassAmp"):
        s, pts = Soup(), {}
        amp(s, (-0.45, 1.1, 0.0), stack=2 if kind == "BassAmp" else 1)
        s.box((0.55, -0.15, 0.03), (0.5, 0.18, 0.05), "DJGear")  # pedal board
        wedge(s, (0.0, -1.0, 0.0))
        s.tube((0.0, -0.45, 0.0), (0.0, -0.45, 1.45), 0.01, "BandBlack")  # mic stand for backing vocals
        s.cyl((0.0, -0.45, 0.0), 0.14, 0.02, "BandBlack")
        s.tube((0.0, -0.45, 1.45), (0.0, -0.32, 1.52), 0.008, "BandBlack")
        s.cyl((0.0, -0.32, 1.52), 0.022, 0.16, "Chrome", axis=(0, 0.6, 0.8))
    else:
        raise ValueError(kind)
    return s, pts
