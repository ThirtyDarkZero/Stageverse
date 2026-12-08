"""The StageVerse VIP riser: hospitality behind front of house, at real size.

Front of house hides the stage from the floor behind it, so those places are not sold. They become the VIP riser:
three stepped decks facing an LED screen that stands between the riser and the back of front of house and carries
the show's live camera cut (the screen's lit face is its own LED mesh, SM_Prod_VIPScreenLED, from
build_bowl_assets.py; this kit builds what holds it up).

  the screen     two truss towers on ballasted bases with a header truss, the cabinet back, a StageVerse VIP fascia
                 under the picture, a speaker on a stand at each side
  the riser      decks at 0.9, 1.5 and 2.1 m in black skirts, carpeted; a drink rail along the front of every deck
                 with a warm light line under it; StageVerse VIP printed across the front and the back, the mark
                 on the stepped sides; steps between the decks at both ends
  top deck       a bar on one side of the way in (lit back bar, bottles, fridges, stools), a lounge on the other
                 (sofas, low tables)
  the way in     stairs up the middle of the back under a truss arch with the VIP header, a carpet runner between
                 rope posts, bike-rack barricade in StageVerse jackets down both sides to front of house
Slots: the production's own (DeckBlack, Skirt, Steel, SteelBlack, Aluminium, Console, PABox, PAGrille, Ballast,
EdgeLight, Glass, BrandScrim) plus VipCarpet, VipGold, VipLeather and the print BrandVIP (4:1).
Used by build_floor_assets.py (SM_Prod_VIP).
"""
from __future__ import annotations

import math

import numpy as np

import foh_kit

RAIL_H = 1.08      # drink rail height above its deck
STAIR_W = 2.4      # the way in
RISE, GOING = 0.175, 0.28


def build(Mesh, vip, screen):
    """vip, screen: the floor plan's items (stadium_floor.py). -> Mesh in kit metres, on the floor (z 0)."""
    from build_steel_assets import T20, base, pleated, truss    # late: that module builds on this one's Mesh
    m = Mesh()
    x0, T, tiers, D = vip["x0"], vip["tier_m"], vip["tiers"], vip["d"]
    k = foh_kit.Kit(m, (x0, vip["y"]))      # u: metres behind the riser's front edge; v: across; z: above the floor
    y = vip["y"]
    hd = D / 2
    n = len(tiers)
    depth = T * n
    top = tiers[-1]

    # ---- the decks: carpet over staging decks, black skirts, a light line under every nosing ----
    for i, hgt in enumerate(tiers):
        u0, u1 = i * T, (i + 1) * T
        uc = (u0 + u1) / 2
        k.box(uc, 0, hgt - 0.03, (T, D, 0.06), "DeckBlack")
        k.box(uc + 0.02, 0, hgt + 0.006, (T - 0.34, D - 0.36, 0.012), "VipCarpet")
        k.box(u0 + 0.05, 0, hgt + 0.004, (0.06, D, 0.008), "VipGold")              # brass nosing
        k.box(u0 - 0.012, 0, hgt - 0.085, (0.012, D - 0.1, 0.022), "EdgeLight")    # the light line under it
        below = tiers[i - 1] if i else 0.0
        k.box(uc, 0, (hgt - 0.06) / 2, (T - 0.06, D - 0.06, hgt - 0.06), "Skirt")
        if i:                                                                       # the riser face between decks
            k.box(u0 - 0.004, 0, (below + hgt - 0.06) / 2, (0.008, D, hgt - 0.06 - below), "Skirt")
    # the front: StageVerse VIP across it; the back: the same above a pleated skirt; the stepped sides: the mark
    fh = tiers[0] - 0.08
    reps = max(1, int(round(D / (fh * 4))))
    k.panel((-0.012, 0, fh / 2 + 0.01), (-1, 0, 0), D, fh, "BrandVIP", ((0, 0), (reps, 0), (reps, 1), (0, 1)))
    bh = 0.9
    for (v0, v1) in ((-hd, -STAIR_W / 2 - 0.3), (STAIR_W / 2 + 0.3, hd)):
        L = v1 - v0
        r = max(1, int(round(L / (bh * 4))))
        k.panel((depth + 0.012, (v0 + v1) / 2, top - 0.06 - bh / 2), (1, 0, 0), L, bh, "BrandVIP", ((0, 0), (r, 0), (r, 1), (0, 1)))
        pleated(m, [(x0 + depth + 0.02, y + v1), (x0 + depth + 0.02, y + v0)], 0.0, top - 0.06 - bh, pleat=0.2)
    for sgn in (-1, 1):
        for i, hgt in enumerate(tiers):
            uc = (i + 0.5) * T
            ph = min(hgt - 0.1, 1.5)
            k.panel((uc, sgn * (hd + 0.012), hgt - 0.05 - ph / 2), (0, sgn, 0), min(T - 0.3, ph * 2), ph, "BrandScrim")
            if hgt - 0.05 - ph > 0.05:
                a, b = (x0 + i * T, y + sgn * (hd + 0.02)), (x0 + (i + 1) * T, y + sgn * (hd + 0.02))
                pleated(m, [a, b] if sgn > 0 else [b, a], 0.0, hgt - 0.05 - ph, pleat=0.2)

    # ---- rails: a drink rail along the front of every deck, guard rails down the sides and across the back ----
    def drink_rail(u, v0, v1, z0):
        k.rail([(u, v0), (u, v1)], z0, h=RAIL_H)
        k.box(u + 0.10, (v0 + v1) / 2, z0 + RAIL_H + 0.03, (0.30, v1 - v0, 0.035), "Console")     # the shelf
        k.box(u + 0.255, (v0 + v1) / 2, z0 + RAIL_H + 0.03, (0.012, v1 - v0, 0.04), "VipGold")
        k.box(u + 0.10, (v0 + v1) / 2, z0 + RAIL_H + 0.006, (0.18, v1 - v0 - 0.1, 0.008), "EdgeLight")

    step_w = 1.2                                    # steps between the decks at both ends
    for i, hgt in enumerate(tiers):
        u = i * T + 0.06
        if i == 0:
            drink_rail(u, -hd + 0.05, hd - 0.05, hgt)
        else:
            drink_rail(u, -hd + step_w + 0.15, hd - step_w - 0.15, hgt)
            below = tiers[i - 1]
            rises = int(round((hgt - below) / 0.2))
            for sgn in (-1, 1):
                for s_ in range(rises - 1):          # steps cut into the deck below, up to this one
                    zt = below + (hgt - below) * (s_ + 1) / rises
                    uu = u - 0.06 - 0.28 * (rises - 1 - s_) + 0.14
                    k.box(uu, sgn * (hd - step_w / 2 - 0.06), (below + zt) / 2, (0.28, step_w, zt - below), "DeckBlack")
                    k.box(uu - 0.141, sgn * (hd - step_w / 2 - 0.06), zt - 0.03, (0.006, step_w - 0.06, 0.02), "EdgeLight")
        for sgn in (-1, 1):
            k.rail([(i * T + 0.05, sgn * (hd - 0.05)), ((i + 1) * T - (0.0 if i == n - 1 else 0.02), sgn * (hd - 0.05))], hgt, h=1.1)
    for (v0, v1) in ((-hd + 0.05, -STAIR_W / 2 - 0.05), (STAIR_W / 2 + 0.05, hd - 0.05)):
        k.rail([(depth - 0.05, v0), (depth - 0.05, v1)], top, h=1.1)

    # ---- the way in: stairs up the middle of the back, a truss arch with the header, a runner between rope posts ----
    rises = int(round(top / RISE))
    for s_ in range(rises - 1):
        zt = top * (s_ + 1) / rises
        uu = depth + GOING * (rises - 1 - s_) - GOING / 2
        k.box(uu, 0, zt - 0.02, (GOING, STAIR_W, 0.04), "DeckBlack")
        k.box(uu, 0, zt + 0.004, (GOING - 0.06, STAIR_W - 0.5, 0.008), "VipCarpet")
        k.box(uu + GOING / 2 + 0.004, 0, zt - 0.06, (0.006, STAIR_W - 0.1, 0.02), "EdgeLight")
        for sgn in (-1, 1):
            k.box(uu, sgn * (STAIR_W / 2 - 0.02), zt / 2, (GOING, 0.04, zt), "Skirt")
    run = GOING * (rises - 1)
    for sgn in (-1, 1):                               # stair rails, down the pitch
        v = sgn * (STAIR_W / 2)
        for z_off in (1.0, 0.5):
            k.beam((depth, v, top + z_off), (depth + run, v, top / rises + z_off), 0.04, "Steel")
        for j in range(5):
            f = j / 4
            k.beam((depth + run * f, v, top - (top - top / rises) * f), (depth + run * f, v, top - (top - top / rises) * f + 1.0), 0.04, "Steel")
    foot = depth + run + 0.2
    k.box(foot + 2.3, 0, 0.006, (4.6, STAIR_W - 0.5, 0.012), "VipCarpet")           # the runner
    for sgn in (-1, 1):
        for j in range(4):                            # rope posts in brass, the rope hanging between them
            uu = foot + 0.4 + 1.3 * j
            vv = sgn * (STAIR_W / 2 + 0.05)
            k.m.cyl(k.P(uu, vv, 0.0), 0.16, 0.02, "VipGold", 12)
            k.m.cyl(k.P(uu, vv, 0.02), 0.025, 0.93, "VipGold", 8)
            k.m.cyl(k.P(uu, vv, 0.95), 0.045, 0.04, "VipGold", 8)
            if j < 3:
                for q in range(6):
                    f0, f1 = q / 6, (q + 1) / 6
                    sag = lambda f: 0.90 - 0.22 * math.sin(math.pi * f)
                    k.beam((uu + 1.3 * f0, vv, sag(f0)), (uu + 1.3 * f1, vv, sag(f1)), 0.03, "VipCarpet")
    arch_u, arch_h, arch_w = foot + 5.0, 3.5, STAIR_W + 1.3
    for sgn in (-1, 1):
        truss(m, (x0 + arch_u, y + sgn * arch_w / 2, 0.03), (x0 + arch_u, y + sgn * arch_w / 2, arch_h), T20, "SteelBlack")
        k.box(arch_u, sgn * arch_w / 2, 0.015, (0.8, 0.8, 0.03), "SteelBlack")
    truss(m, (x0 + arch_u, y - arch_w / 2 - 0.26, arch_h + 0.26), (x0 + arch_u, y + arch_w / 2 + 0.26, arch_h + 0.26), T20, "SteelBlack")
    hw_, hh_ = arch_w - 0.56, (arch_w - 0.56) / 4
    for nrm in (1, -1):                               # the header, read from both ways
        k.panel((arch_u + nrm * 0.30, 0, arch_h - 0.05 - hh_ / 2), (nrm, 0, 0), hw_, hh_, "BrandVIP")
    k.box(arch_u, 0, arch_h - 0.05 - hh_ / 2, (0.56, hw_, hh_), "Console")
    k.box(arch_u, 0, arch_h - 0.08 - hh_, (0.5, hw_ - 0.1, 0.02), "EdgeLight")

    # ---- high tables on the lower two decks, with stools ----
    def high_table(u, v, z0):
        k.m.cyl(k.P(u, v, z0), 0.24, 0.02, "SteelBlack", 12)
        k.m.cyl(k.P(u, v, z0 + 0.02), 0.035, 1.02, "Steel", 8)
        k.m.cyl(k.P(u, v, z0 + 1.04), 0.36, 0.035, "Console", 16)
        k.m.cyl(k.P(u, v, z0 + 1.030), 0.365, 0.012, "VipGold", 16)
        k.m.cyl(k.P(u, v, z0 + 1.075), 0.05, 0.10, "EdgeLight", 8)                   # a table lamp
        for g in range(3):                                                           # glasses
            a = 2.1 * g + 0.4
            k.m.cyl(k.P(u + 0.2 * math.cos(a), v + 0.2 * math.sin(a), z0 + 1.075), 0.03, 0.11, "Glass", 8)

    for i in (0, 1):
        for j, v in enumerate(np.arange(-hd + 2.6, hd - 2.5, 3.1)):
            u = i * T + 2.55
            high_table(u, float(v) + (0.8 if i else 0.0), tiers[i])
            for a in (0.9, 2.4):
                k.stool(u + 0.62 * math.cos(a), float(v) + (0.8 if i else 0.0) + 0.62 * math.sin(a), tiers[i])

    # ---- the top deck: the bar on stage left of the way in, the lounge on stage right ----
    zt = top
    bu = depth - 1.25                                 # the bar counter's centre line; the bartender stands behind it
    v0, v1 = STAIR_W / 2 + 0.7, hd - 0.9
    vc, bl = (v0 + v1) / 2, v1 - v0
    k.box(bu, vc, zt + 0.52, (0.6, bl, 1.04), "Console")                             # the counter's body
    k.box(bu - 0.02, vc, zt + 1.07, (0.74, bl + 0.1, 0.05), "VipGold")               # its top, in brass
    k.box(bu - 0.305, vc, zt + 0.06, (0.012, bl - 0.1, 0.03), "EdgeLight")           # light at the foot and under the top
    k.box(bu - 0.33, vc, zt + 1.03, (0.012, bl - 0.1, 0.02), "EdgeLight")
    ph = 0.7
    r = max(1, int(round(bl / (ph * 4))))
    k.panel((bu - 0.306, vc, zt + 0.55), (-1, 0, 0), bl - 0.2, ph, "BrandVIP", ((0, 0), (r, 0), (r, 1), (0, 1)))
    for j, v in enumerate(np.arange(v0 + 0.6, v1 - 0.3, 0.95)):
        k.stool(bu - 0.72, float(v), zt)
    back = depth - 0.36                                # the back bar against the back rail: lit shelves of bottles
    k.box(back, vc, zt + 0.45, (0.42, bl, 0.9), "Console")
    k.box(back, vc, zt + 0.915, (0.46, bl, 0.03), "VipGold")
    for sh in range(3):
        zs = zt + 1.02 + 0.34 * sh
        k.box(back + 0.08, vc, zs, (0.26, bl - 0.2, 0.025), "Console")
        k.box(back + 0.205, vc, zs + 0.035, (0.012, bl - 0.2, 0.045), "EdgeLight")   # a light line behind the bottles
        for j, v in enumerate(np.arange(v0 + 0.25, v1 - 0.2, 0.16)):
            hb = 0.24 + 0.05 * ((j * 5 + sh * 3) % 4)
            k.m.cyl(k.P(back + 0.06, float(v), zs + 0.012), 0.036, hb, "Glass", 6)
    for sgn in (-1, 1):
        k.beam((back + 0.19, vc + sgn * (bl / 2 - 0.1), zt + 0.9), (back + 0.19, vc + sgn * (bl / 2 - 0.1), zt + 2.1), 0.05, "SteelBlack")
    for j in range(2):                                 # bottle fridges under the back bar, glass doors lit
        vf = v0 + 1.2 + j * 2.6
        k.box(back - 0.215, vf, zt + 0.44, (0.012, 0.9, 0.78), "Glass")
        k.box(back - 0.205, vf, zt + 0.44, (0.008, 0.84, 0.72), "EdgeLight")
    # the lounge
    lv0, lv1 = -hd + 0.9, -STAIR_W / 2 - 0.7

    def sofa(u, v, w, facing=-1):
        k.box(u, v, zt + 0.21, (0.85, w, 0.42), "VipLeather")
        k.box(u - facing * 0.34, v, zt + 0.58, (0.20, w, 0.50), "VipLeather")
        for sgn in (-1, 1):
            k.box(u, v + sgn * (w / 2 - 0.09), zt + 0.48, (0.85, 0.18, 0.22), "VipLeather")
        k.box(u, v, zt + 0.03, (0.80, w - 0.1, 0.05), "VipGold")

    su = depth - 0.95
    for j, vcn in enumerate(np.linspace(lv0 + 1.15, lv1 - 1.15, 3)):
        sofa(su, float(vcn), 2.0)
        k.box(su - 1.05, float(vcn), zt + 0.36, (0.5, 1.1, 0.04), "Console")          # a low table in front
        k.box(su - 1.05, float(vcn), zt + 0.335, (0.52, 1.12, 0.012), "VipGold")
        for sgn in (-1, 1):
            k.beam((su - 1.05, float(vcn) + sgn * 0.45, zt), (su - 1.05, float(vcn) + sgn * 0.45, zt + 0.34), 0.03, "SteelBlack")
        k.m.cyl(k.P(su - 1.05, float(vcn), zt + 0.38), 0.05, 0.10, "EdgeLight", 8)

    # ---- the screen's support, in front of the riser ----
    su_ = screen["x"] - x0                              # the screen face, u (negative: toward front of house)
    sw, sh_, sz = screen["w"], screen["h"], screen["z"]
    topz = sz + sh_
    for sgn in (-1, 1):
        ty = y + sgn * (sw / 2 + 0.36)
        truss(m, (screen["x"] - 0.30, ty, 0.05), (screen["x"] - 0.30, ty, topz + 0.5), T20, "SteelBlack")
        base(m, (screen["x"] - 0.30, ty), 0.0, size=1.3)
        k.beam((su_ - 0.30, sgn * (sw / 2 + 0.36), topz * 0.6), (su_ - 2.2, sgn * (sw / 2 + 0.36), 0.05), 0.06, "SteelBlack")   # a raker back
    truss(m, (screen["x"] - 0.30, y - sw / 2 - 0.62, topz + 0.26), (screen["x"] - 0.30, y + sw / 2 + 0.62, topz + 0.26), T20, "SteelBlack")
    k.box(su_ - 0.09, 0, sz + sh_ / 2, (0.14, sw + 0.06, sh_ + 0.06), "Console")     # the cabinets behind the face
    for j in range(int(sw / 0.5) + 1):                                              # cabinet backs: a rib per column
        k.box(su_ - 0.17, -sw / 2 + 0.5 * j, sz + sh_ / 2, (0.03, 0.04, sh_), "SteelBlack")
    fz = sz - 0.12
    k.panel((su_ - 0.01, 0, fz / 2 + 0.04), (1, 0, 0), sw, fz - 0.08, "BrandVIP",
            ((0, 0), (max(1, int(round(sw / ((fz - 0.08) * 4)))), 0), (max(1, int(round(sw / ((fz - 0.08) * 4)))), 1), (0, 1)))
    k.box(su_ - 0.06, 0, fz / 2 + 0.04, (0.08, sw, fz - 0.08), "Skirt")
    for sgn in (-1, 1):                                 # a speaker on a stand each side, aimed at the riser
        vv = sgn * (sw / 2 + 1.5)
        k.beam((su_ + 0.2, vv, 0.0), (su_ + 0.2, vv, 2.0), 0.05, "SteelBlack")
        for a in range(3):
            ang = 2.094 * a
            k.beam((su_ + 0.2, vv, 0.45), (su_ + 0.2 + 0.55 * math.cos(ang), vv + 0.55 * math.sin(ang), 0.02), 0.03, "SteelBlack")
        k.box(su_ + 0.2, vv, 2.35, (0.42, 0.44, 0.72), "PABox")
        k.box(su_ + 0.412, vv, 2.35, (0.008, 0.40, 0.68), "PAGrille")

    # ---- barricade down both sides, from front of house to behind the riser, in StageVerse jackets ----
    r_v = hd + 1.6
    a_u, b_u = su_ - 0.9, foot + 5.0
    nseg = int(round((b_u - a_u) / 2.2))
    for sgn in (-1, 1):
        for i in range(nseg):
            p = (a_u + (b_u - a_u) * i / nseg, sgn * r_v)
            q = (a_u + (b_u - a_u) * (i + 1) / nseg, sgn * r_v)
            k.bike_rack(p, q, "BrandScrim" if i % 2 == 0 else "Skirt") if sgn > 0 else \
                k.bike_rack(q, p, "BrandScrim" if i % 2 == 0 else "Skirt")
    for sgn in (-1, 1):                                 # and across the back, either side of the arch
        v_a, v_b = sgn * r_v, sgn * (arch_w / 2 + 0.3)
        ns = max(1, int(round(abs(v_a - v_b) / 2.2)))
        for i in range(ns):
            p = (b_u, v_a + (v_b - v_a) * i / ns)
            q = (b_u, v_a + (v_b - v_a) * (i + 1) / ns)
            k.bike_rack(p, q, "BrandScrim" if i % 2 else "Skirt") if sgn > 0 else k.bike_rack(q, p, "BrandScrim" if i % 2 else "Skirt")
    return m
