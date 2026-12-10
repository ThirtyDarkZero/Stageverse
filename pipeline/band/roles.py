"""How each band member plays: per-frame targets for rigpose.Poser, and the instrument each one holds.

All loops are 2 bars (8 beats) at 120 BPM, 30 fps = 120 frames; the show plays them at song BPM / 120 from the
song's first downbeat, so every strum, hit and nod lands on the music. t is in beats (0..8), integer = on the beat.
Person frame: facing -y, +x is their left, z up, metres. Each role also gives the held instrument (skinned to a
bone so it moves with them) and named contact points.
"""
from __future__ import annotations

import math

import numpy as np
from mathutils import Matrix, Vector  # type: ignore

from geo import Soup, frame_from
from rigpose import Poser, V, euler_world

BEATS, FPS, BPM = 8, 30, 120.0
FRAMES = int(BEATS * 60 / BPM * FPS)  # 120


def pulse(t, width=0.18):
    """1 right on each beat, falling off quickly (a hit), 0 between."""
    ph = t - math.floor(t + 0.5)
    return math.exp(-(ph / width) ** 2)


def bob(t, phase=0.0):
    """0..1, 1 on the beat (down), smooth."""
    return 0.5 + 0.5 * math.cos(2 * math.pi * (t - phase))


def smooth(a, b, x):
    x = min(max((x - a) / (b - a), 0.0), 1.0)
    return x * x * (3 - 2 * x)


class Body:
    """Rest measurements of one person."""

    def __init__(self, p: Poser):
        self.p = p
        self.H = p.rest_head("pelvis").z
        self.foot = {s: p.rest_head(f"foot_{s}") for s in "lr"}
        self.shoulder = {s: p.rest_head(f"upperarm_{s}") for s in "lr"}
        self.chest = p.rest_head("spine_03")
        self.head = p.rest_head("head")
        self.arm_len = {s: (p.rest_head(f"lowerarm_{s}") - p.rest_head(f"upperarm_{s}")).length
                        + (p.rest_head(f"hand_{s}") - p.rest_head(f"lowerarm_{s}")).length for s in "lr"}


def stand(p: Poser, b: Body, t, down=0.02, nod=6.0, sway=0.0, lean=0.0, feet=((0.17, 0.0), (-0.17, -0.1)),
          spine_twist=0.0, head_turn=0.0, knee=0.01):
    """Feet planted, a bounce on every beat, head nod, a little sway."""
    p.reset()
    s = math.sin(math.pi * t / 2) * sway  # side-to-side over two beats
    p.set_pelvis((s * 0.03, 0.0, -down * bob(t) - knee), euler_world(rx=lean * 0.3, ry=s * 3, rz=spine_twist * 0.3))
    p.set_world_rot("spine_01", euler_world(rx=lean * 0.3, rz=spine_twist * 0.3))
    p.set_world_rot("spine_02", euler_world(rx=lean * 0.3 + 1.5 * bob(t), ry=-s * 2, rz=spine_twist * 0.3))
    p.set_world_rot("spine_03", euler_world(rx=lean * 0.2 + 1.5 * bob(t)))
    p.set_world_rot("neck_01", euler_world(rx=nod * 0.4 * bob(t, 0.06)))
    p.set_world_rot("head", euler_world(rx=nod * 0.6 * bob(t, 0.06) - lean * 0.5, rz=head_turn))
    p.update()
    for side, (fx, fy) in zip("lr", feet):
        base = b.foot[side]
        tgt = Vector((fx, base.y + fy, base.z))
        p.two_bone(f"thigh_{side}", f"calf_{side}", tgt, Vector((0.1 if side == "l" else -0.1, -1, 0)))
        p.foot_flat(side, yaw_deg=(10 if side == "l" else -10))


def sit(p: Poser, b: Body, t, seat_z, kick=0.0, hat=0.0, nod=8.0, lean=8.0, twist=0.0):
    """Seated on a drum throne at seat height, feet on the pedals."""
    p.reset()
    seat = Vector((0.0, 0.06, seat_z + 0.1))  # pelvis bone sits about 10 cm above the seat top
    pel = p.rest_head("pelvis")
    p.set_pelvis(seat - pel + Vector((0, 0, -0.01 * bob(t))), euler_world(rx=lean * 0.4, rz=twist * 0.3))
    p.set_world_rot("spine_01", euler_world(rx=lean * 0.3, rz=twist * 0.3))
    p.set_world_rot("spine_02", euler_world(rx=lean * 0.3 + 2 * bob(t), rz=twist * 0.3))
    p.set_world_rot("spine_03", euler_world(rx=lean * 0.1 + 1.5 * bob(t)))
    p.set_world_rot("neck_01", euler_world(rx=nod * 0.4 * bob(t, 0.05)))
    p.set_world_rot("head", euler_world(rx=nod * 0.6 * bob(t, 0.05) - lean * 0.6, rz=-twist * 0.5))
    p.update()
    ankle_h = b.foot["l"].z  # ankle above the floor at rest
    # right foot on the kick pedal (heel up, toe presses), left on the hi-hat pedal
    for side, (fx, fy, press) in (("r", (-0.0, -0.36, kick)), ("l", (0.34, -0.36, hat))):
        tgt = Vector((fx, fy + 0.02, ankle_h + 0.04 + 0.04 * (1 - press)))
        p.two_bone(f"thigh_{side}", f"calf_{side}", tgt, Vector((0.25 if side == "l" else -0.25, -1, 0.6)))
        p.foot_flat(side, yaw_deg=(12 if side == "l" else -8), pitch_deg=8 + 12 * (1 - press))


# ---------------------------------------------------------------- held instruments
def guitar_soup(C, u, v, bass=False):
    """Electric guitar (or bass) in world rest coords: body centre C, u along the neck to the headstock, v out of the
    top. Returns the soup and the frame."""
    u = np.asarray(u, float) / np.linalg.norm(u)
    v = np.asarray(v, float)
    v = v - u * np.dot(v, u)
    v /= np.linalg.norm(v)
    w = np.cross(u, v)
    R = np.stack([u, w, v], 1)  # local x = neck, y = across, z = out of the top
    C = np.asarray(C, float)
    s = Soup()
    body = "BassBody" if bass else "GuitarBody"
    th = 0.045
    # body: lower bout, waist, upper bout as elliptic slabs
    for off, rx, ry in ((-0.12, 0.17, 0.19), (0.0, 0.13, 0.15), (0.09, 0.12, 0.155)):
        if bass:
            off, rx, ry = off * 1.1, rx * 1.08, ry * 1.08
        s.cyl(C + R @ [off, 0, -th / 2], 0, th, body, R=R, rx=rx, ry=ry, seg=28)
    # horns
    s.cyl(C + R @ [0.15, 0.09, -th / 2], 0, th, body, R=R, rx=0.08, ry=0.045, seg=16)
    s.cyl(C + R @ [0.12, -0.08, -th / 2], 0, th, body, R=R, rx=0.06, ry=0.04, seg=16)
    # pickguard, pickups, bridge, knobs
    s.cyl(C + R @ [-0.04, -0.05, th / 2], 0, 0.003, "Pickguard", R=R, rx=0.1, ry=0.08, seg=24)
    for k in ((0.06,), (-0.03,)) if bass else ((0.07,), (0.01,), (-0.05,)):
        s.box(C + R @ [k[0], 0, th / 2 + 0.006], (0.025, 0.075, 0.008), "Chrome", R=R)
    s.box(C + R @ [-0.12, 0, th / 2 + 0.006], (0.03, 0.08, 0.01), "Chrome", R=R)
    for j in range(3):
        s.cyl(C + R @ [-0.15 + 0.04 * j, -0.11, th / 2], 0.012, 0.014, "Chrome", axis=R[:, 2], seg=10)
    # neck and headstock
    n0, n1 = 0.13, (0.98 if bass else 0.74)
    s.box(C + R @ [(n0 + n1) / 2, 0, th / 2 + 0.01], (n1 - n0, 0.048 if bass else 0.045, 0.022), "GuitarNeck", R=R)
    s.box(C + R @ [(n0 + n1) / 2, 0, th / 2 + 0.023], (n1 - n0, 0.046 if bass else 0.042, 0.004), "Fretboard", R=R)
    s.box(C + R @ [n1 + 0.09, 0.01, th / 2 + 0.008], (0.18, 0.08, 0.016), body, R=R)
    # strings
    n_str = 4 if bass else 6
    for i in range(n_str):
        y = (i - (n_str - 1) / 2) * (0.011 if bass else 0.008)
        s.tube(C + R @ [-0.12, y, th / 2 + 0.014], C + R @ [n1, y, th / 2 + 0.028], 0.0009, "Chrome", seg=4)
    return s, R


def strap_soup(p: Poser, C, R):
    """A strap from the neck heel over the left shoulder, across the back, to the tail of the body."""
    sh = p.rest_head("clavicle_l") * 0.35 + p.rest_head("upperarm_l") * 0.65
    back = p.rest_head("spine_02")
    heel = np.asarray(C) + R @ [0.14, 0.0, -0.01]
    tail = np.asarray(C) + R @ [-0.2, 0.0, -0.01]
    top = np.array([sh.x, sh.y, sh.z + 0.06])
    pts = [heel, np.array([sh.x + 0.02, sh.y - 0.11, sh.z - 0.04]), top, np.array([sh.x - 0.03, sh.y + 0.13, sh.z - 0.05]),
           np.array([back.x - 0.08, back.y + 0.15, back.z - 0.05]), np.array([-0.18, back.y + 0.08, back.z - 0.2]),
           np.array([tail[0] - 0.02, tail[1] + 0.06, tail[2]]), tail]
    s = Soup()
    s.path(pts, 0.012, "Strap")
    return s


def stick_soup(p: Poser, side, length=0.41):
    """A drumstick gripped in the fist, along the line from the palm toward the thumb-forward side."""
    hand = p.world_matrix(f"hand_{side}")
    # the grip point and stick direction are taken from the current (gripping) pose; returned in world coords
    g = p.head(f"hand_{side}") * 0.25 + p.head(f"middle_01_{side}") * 0.75
    palm = (hand.to_3x3().normalized() @ p.palm[side]).normalized()
    thumb = (p.head(f"thumb_02_{side}") - p.head(f"pinky_01_{side}")).normalized()
    d = (thumb - palm * thumb.dot(palm)).normalized()
    g = g + palm * 0.025
    a, b_ = g - d * (length * 0.2), g + d * (length * 0.8)
    s = Soup()
    s.tube(tuple(a), tuple(b_), 0.007, "Stick", seg=8)
    s.sphere(tuple(b_), 0.008, "Stick", seg=8)
    return s, b_


def head_fit(p: Poser):
    """(half width at the ears, top of the skull, ear height) of this person's head at rest, read off the mesh
    (p.mesh_points, world metres, set by build_band). Without a mesh: an average head."""
    hd = p.rest_head("head")
    pts = getattr(p, "mesh_points", None)
    if pts is None or not len(pts):
        return 0.085, hd.z + 0.2, hd.z + 0.07
    d = pts - np.array(hd[:])
    near = d[(np.abs(d[:, 0]) < 0.16) & (np.abs(d[:, 1]) < 0.16) & (d[:, 2] > -0.05) & (d[:, 2] < 0.32)]
    if len(near) < 50:
        return 0.085, hd.z + 0.2, hd.z + 0.07
    top = float(np.percentile(near[:, 2], 99.5))
    # the ears: a band 3 to 10 cm above the head joint, around the middle of the skull front to back
    ear_z = 0.065
    band = near[(np.abs(near[:, 2] - ear_z) < 0.035) & (np.abs(near[:, 1] - np.median(near[:, 1])) < 0.05)]
    half = float(np.percentile(np.abs(band[:, 0]), 97)) if len(band) > 20 else 0.085
    return min(max(half, 0.065), 0.11), hd.z + top, hd.z + ear_z


def headphones_soup(p: Poser):
    """DJ headphones worn on the head: band over the top, padded cups sitting on the ears. Fitted to the head mesh:
    Rob's render of 2026-12-09 showed the cups floating a few cm off a head narrower than the old fixed guess."""
    hd = p.rest_head("head")
    half, top, ez = head_fit(p)
    s = Soup()
    r = half + 0.008                                   # the band rides just off the hair at the sides
    rise = max(top + 0.012 - ez, 0.08)
    arc = [Vector((hd.x + r * math.cos(a), hd.y + 0.005, ez + rise * math.sin(a))) for a in np.linspace(0, math.pi, 11)]
    s.path([tuple(q) for q in arc], 0.009, "Headphones")
    for k in (1, -1):
        pad = Vector((hd.x + (half - 0.003) * k, hd.y + 0.005, ez))       # cushion pressed onto the ear
        s.cyl(tuple(pad), 0.038, 0.014, "Headphones", axis=(k, 0, 0), seg=18)
        s.cyl(tuple(pad + Vector((0.017 * k, 0, 0))), 0.042, 0.022, "Headphones", axis=(k, 0, 0), seg=18)
    return s


# ---------------------------------------------------------------- roles
class Role:
    held = ()  # (soup builder name, bone)

    def __init__(self, p: Poser, b: Body, pts=None):
        self.p, self.b, self.pts = p, b, pts or {}

    def frame(self, t, mode="play"):
        raise NotImplementedError


class Guitar(Role):
    bass = False
    nut = None  # body centre to the nut along the neck (m); a Hyper3D instrument sets its own

    def setup(self):
        b = self.b
        self.C = Vector((-0.03, b.chest.y - 0.17, b.H + (0.0 if self.bass else 0.05)))
        u = Vector((math.cos(math.radians(24)), -0.18, math.sin(math.radians(24))))
        self.soup, self.R = guitar_soup(self.C, u, (0, -1, 0.15), bass=self.bass)
        if self.nut is None:
            self.nut = 0.98 if self.bass else 0.74
        self.u, self.w, self.v = (Vector(self.R[:, i]) for i in range(3))
        self.strap = strap_soup(self.p, self.C, self.R)

    def held_parts(self):
        return [(self.soup, "spine_02"), (self.strap, "spine_03")]

    def frame(self, t, mode="play"):
        p, b = self.p, self.b
        play = mode == "play"
        stand(p, b, t, down=0.025 if play else 0.005, nod=7 if play else 1.5, sway=1.0 if play else 0.3,
              lean=3, feet=((0.19, 0.02), (-0.17, -0.12)))
        G = p.skin("spine_02")
        C, u, v, w = self.C, self.u, self.v, self.w
        # fretting hand: moves between two positions each bar, small finger work
        bar = int(t // 4) % 2
        fret = self.nut * (0.635 if bar == 0 else 0.757)
        fret += 0.01 * math.sin(math.pi * t) if play else 0
        neck_pt = C + u * fret + v * 0.035
        wrist = neck_pt - w * 0.07 - v * 0.05 - u * 0.05
        p.two_bone("upperarm_l", "lowerarm_l", G @ wrist, Vector((0.6, 0.6, -1.0)))
        p.orient("hand_l", G.to_3x3() @ (w * 0.9 + v * 0.5 - u * 0.15), G.to_3x3() @ (-v * 0.6 + w * -0.2 + u * 0.1), "l")
        p.curl("l", [55, 60, 65, 70], thumb_deg=15)
        # picking hand: guitar strums 8ths (down on the beat), bass plucks alternating fingers
        if self.bass:
            ph = (t * 2) % 1.0
            dz = 0.012 * math.cos(2 * math.pi * ph) if play else 0
            wrist = C + u * 0.06 + v * 0.09 + w * 0.09 + w * dz
            fingers = -w * 0.7 + v * -0.3 + u * 0.2
            curl = [25 + 25 * (ph < 0.5), 25 + 25 * (ph >= 0.5), 45, 50]
        else:
            dz = 0.05 * math.cos(2 * math.pi * t) if play else 0.0
            wrist = C + u * -0.01 + v * 0.07 + w * 0.12 + w * dz
            fingers = -w * 0.8 + v * -0.35
            curl = [70, 75, 80, 85]
        p.two_bone("upperarm_r", "lowerarm_r", G @ wrist, Vector((-1.0, 0.5, -0.3)))
        p.orient("hand_r", G.to_3x3() @ fingers, G.to_3x3() @ (-v * 0.8 - u * 0.4), "r")
        p.curl("r", curl, thumb_deg=30)


class Bass(Guitar):
    bass = True


class Keys(Role):
    def setup(self):
        self.y0 = self.pts["tier0"]
        self.y1 = self.pts["tier1"]

    def held_parts(self):
        return []

    def frame(self, t, mode="play"):
        p, b = self.p, self.b
        play = mode == "play"
        stand(p, b, t, down=0.02 if play else 0.004, nod=6 if play else 1.5, sway=0.7, lean=10,
              feet=((0.16, -0.02), (-0.16, 0.0)))
        k0 = Vector(self.y0)
        bar = int(t // 4) % 2
        # left hand: chord shape, re-voiced every two beats; right hand: melody across the keys, a lift between
        lx = 0.17 + 0.05 * (int(t // 2) % 2)
        rx = -0.14 - 0.12 * smooth(0, 4, t % 4) if play else -0.16
        upper = play and bar == 1 and (t % 4) >= 2  # right hand reaches to the synth on the 2nd half of bar 2
        hit_l = pulse(t) if play else 0
        hit_r = pulse(t * 2, 0.2) if play else 0
        for side, x, hit in (("l", lx, hit_l), ("r", rx, hit_r)):
            tgt = Vector(self.y1) if (side == "r" and upper) else k0
            key = Vector((x if not (side == "r" and upper) else -0.12, tgt.y - 0.01, tgt.z))
            wrist = key + Vector((0.0, 0.09, 0.04 + 0.025 * (1 - hit)))
            p.two_bone(f"upperarm_{side}", f"lowerarm_{side}", wrist,
                       Vector((1.0 if side == "l" else -1.0, 0.8, -0.3)))
            p.orient(f"hand_{side}", Vector((0.0, -1.0, -0.35)), Vector((0, -0.1, -1)), side)
            p.curl(side, 35 + 10 * hit, thumb_deg=10, spread=6)


class Drums(Role):
    seat_z = 0.55

    def setup(self):
        pass

    def held_parts(self):
        return []  # sticks are made after the grip pose is known (build_band.py)

    PATTERN = {  # beat -> (right hand target, left hand target) per 8 beats; fill on beat 8
        0: ("crash", "snare"), 1: ("hihat", "snare"), 2: ("hihat", "hihat_l"), 3: ("hihat", "snare"),
        4: ("ride", "hihat_l"), 5: ("ride", "snare"), 6: ("tom", "tom"), 7: ("floortom", "snare")}

    def frame(self, t, mode="play"):
        p, b = self.p, self.b
        play = mode == "play"
        beat = int(math.floor(t)) % 8
        kick = max(pulse(t), pulse(t - 2.5)) if play else 0  # kick on 1, 3 and the and of 2
        hat = 0.3 if play else 0.0
        sit(p, b, t, self.seat_z, kick=kick, hat=hat, nod=10 if play else 2, lean=10, twist=-6 if beat in (4, 5) else 4)
        pts = {k: Vector(v) for k, v in self.pts.items()}
        rh, lh = self.PATTERN[beat] if play else ("hihat", "snare")
        if not play:
            rh, lh = "rest_r", "rest_l"
        for side, name, sub in (("r", rh, 2), ("l", lh, 1)):
            # stroke: 8ths on the right, quarters on the left; the stick head lifts between hits
            ph = (t * sub) % 1.0
            lift = (1 - pulse(ph if ph < 0.5 else ph - 1, 0.16)) if play else 0.3
            if name == "rest_r":
                strike = pts["floortom"] + Vector((0.05, 0.12, 0.08))
            elif name == "rest_l":
                strike = pts["snare"] + Vector((0.0, 0.1, 0.08))
            elif name == "hihat_l":
                strike = pts["snare"] + Vector((0.02, 0.0, 0.0))
            else:
                strike = pts[name]
            # the wrist sits about 30 cm back from the stick tip, toward the body and up; lifting raises the tip
            back = Vector((-0.06 if side == "r" else 0.06, 0.29, 0.05))
            wrist = strike + back + Vector((0, 0.03, 0.12 * lift))
            p.two_bone(f"upperarm_{side}", f"lowerarm_{side}", wrist,
                       Vector((1.0 if side == "l" else -1.0, 0.6, -0.7)))
            tip = strike - wrist
            fingers = Vector((-1.0 if side == "l" else 1.0, 0.0, -0.2))
            p.orient(f"hand_{side}", fingers, Vector((0, 0.2, -1.0)) if True else tip, side)
            p.curl(side, 80, thumb_deg=35)


class DJ(Role):
    def setup(self):
        pass

    def held_parts(self):
        return [(headphones_soup(self.p), "head")]

    MODES = ("Play", "Idle", "Hype")

    def hype(self, t):
        """Crowd work for the big sections: bar 1 claps overhead on every beat; bar 2 beats 1-2 the right arm points
        out and sweeps across the crowd (left hand riding the deck), beats 3-4 both fists pump up on the beat."""
        p, b = self.p, self.b
        stand(p, b, t, down=0.08, nod=10, sway=0.3, lean=2, feet=((0.22, 0.0), (-0.22, 0.0)), knee=0.03,
              head_turn=0 if t < 4 else 12 * math.sin(math.pi * (t - 4) / 2))
        sh = {s_: p.head(f"upperarm_{s_}") for s_ in "lr"}
        out = {s_: (1.0 if sh[s_].x > (sh["l"].x + sh["r"].x) / 2 else -1.0) for s_ in "lr"}  # away from the body centre
        mid = (sh["l"] + sh["r"]) / 2
        if t < 4:  # overhead claps: hands meet on the beat, open between
            gap = 0.03 + 0.22 * (1 - pulse(t, 0.22))
            for s_ in "lr":
                wrist = Vector((mid.x + out[s_] * gap, mid.y - 0.24, mid.z + 0.64))
                p.two_bone(f"upperarm_{s_}", f"lowerarm_{s_}", wrist, Vector((out[s_], 0.3, -0.3)))
                p.orient(f"hand_{s_}", Vector((0, -0.2, 1)), Vector((-out[s_], 0, 0)), s_)
                p.curl(s_, 8, thumb_deg=5)
            return
        pts = {k: Vector(v) for k, v in self.pts.items()}
        if t < 6:  # the point: right arm out over the crowd, sweeping across
            a = math.radians(-35 + 70 * smooth(4.0, 6.0, t))
            d = Vector((out["r"] * 0.35 + math.sin(a), -math.cos(a) - 0.3, 0.45)).normalized()
            p.two_bone("upperarm_r", "lowerarm_r", sh["r"] + d * (b.arm_len["r"] * 0.95), Vector((0, 0, -1)))
            p.orient("hand_r", d, Vector((0, 0, -1)), "r")
            p.curl("r", [10, 80, 85, 85], thumb_deg=40)
            wrist = pts["deck_l"] + Vector((0.02 * math.sin(math.pi * t), 0.1, 0.05 + 0.015 * pulse(t)))
            p.two_bone("upperarm_l", "lowerarm_l", wrist, Vector((1.0, 0.5, -0.6)))
            p.orient("hand_l", Vector((0.1, -1, -0.5)), Vector((0, 0, -1)), "l")
            p.curl("l", 25, thumb_deg=10, spread=5)
            return
        up = bob(t)  # fists punch up on the beat
        for s_ in "lr":
            wrist = sh[s_] + Vector((out[s_] * 0.12, -0.18, 0.3 + 0.28 * up))
            p.two_bone(f"upperarm_{s_}", f"lowerarm_{s_}", wrist, Vector((out[s_], 0.2, -0.5)))
            p.orient(f"hand_{s_}", Vector((0, -0.3, 1)), Vector((0, -1, 0)), s_)
            p.curl(s_, 85, thumb_deg=40)

    def frame(self, t, mode="play"):
        if mode == "hype":
            return self.hype(t)
        p, b = self.p, self.b
        play = mode == "play"
        bar = int(t // 4) % 2
        stand(p, b, t, down=0.04 if play else 0.006, nod=14 if play else 2, sway=0.6, lean=12,
              feet=((0.2, 0.0), (-0.2, 0.0)), head_turn=6 * math.sin(math.pi * t / 4))
        pts = {k: Vector(v) for k, v in self.pts.items()}
        # left hand: on the left deck, a cue nudge every beat; in bar 2 it goes up to the headphone cup
        cue = bar == 1 and play
        if cue:
            hd = p.head("head")
            ear = Vector((hd.x + 0.12, hd.y + 0.02, hd.z + 0.05))
            k = smooth(4.0, 4.6, t) * (1 - smooth(7.2, 7.9, t))
            deck = pts["deck_l"] + Vector((0, 0.1, 0.05))
            wrist = deck.lerp(ear + Vector((0.05, 0.03, -0.1)), k)
        else:
            k = 0
            wrist = pts["deck_l"] + Vector((0.02 * math.sin(math.pi * t), 0.1, 0.05 + 0.015 * pulse(t)))
        p.two_bone("upperarm_l", "lowerarm_l", wrist, Vector((1.0, 0.5, -0.6)))
        if k > 0.5:
            p.orient("hand_l", Vector((0, 0.2, 1)), Vector((-1, 0, 0)), "l")
            p.curl("l", 30, thumb_deg=10)
        else:
            p.orient("hand_l", Vector((0.1, -1, -0.5)), Vector((0, 0, -1)), "l")
            p.curl("l", 25, thumb_deg=10, spread=5)
        # right hand: on the mixer, riding a fader/knob; on beats 3-4 of bar 2 a fist pump to the crowd
        pump = play and bar == 1 and t % 4 >= 2.0
        if pump:
            sh = p.head("upperarm_r")
            up = 0.5 + 0.5 * math.cos(2 * math.pi * t)  # up on each beat
            wrist = sh + Vector((-0.12, -0.25, 0.25 + 0.25 * up))
            p.two_bone("upperarm_r", "lowerarm_r", wrist, Vector((-1, 0.2, -0.5)))
            p.orient("hand_r", Vector((0, -0.3, 1)), Vector((0, -1, 0)), "r")
            p.curl("r", 85, thumb_deg=40)
        else:
            wrist = pts["mixer"] + Vector((-0.03 + 0.04 * math.sin(math.pi * t / 2), 0.11, 0.05))
            p.two_bone("upperarm_r", "lowerarm_r", wrist, Vector((-1.0, 0.5, -0.6)))
            p.orient("hand_r", Vector((0.1, -1, -0.6)), Vector((0, 0, -1)), "r")
            p.curl("r", 40, thumb_deg=20)


ROLES = {"Guitar": Guitar, "Lead": Guitar, "Bass": Bass, "Keys": Keys, "Drums": Drums, "DJ": DJ}
