"""Floor plan for an end-stage stadium show: pits, floor chairs, front of house, barricades, risers, ADA, plus the
bowl's sold/side-view/killed seats, drawn as a production plan.

Reads the stage kit (content/stages/stadium/<kit>.json) and the venue seat map (seats.json from stadium_seatmap.py).
Writes content/stages/stadium/<kit>.floor.json (Unreal can spawn from it) and a plan PNG.

Kit metres: field centre at the origin, +x toward the audience (the stage is at -X), Z up.

    python3 pipeline/venues/stadium_floor.py --kit content/stages/stadium/stadium_horizon.json --png plan.png
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
SEATS = REPO / "unreal/SourceArt/Venues/Stadium_Main/seats.json"
# the VIP riser behind front of house (kit metres)
VIP_X0, VIP_TIER, VIP_TIERS, VIP_D = 48.0, 3.3, (0.9, 1.5, 2.1), 18.0   # front edge, tier depth, deck heights, width
VIP_SCREEN_X, VIP_SCREEN, VIP_SCREEN_Z = 43.3, (8.0, 4.5), 1.4          # screen face x, (width, height), bottom edge
VIP_BACK = 19.0    # the VIP area ends this far behind the riser's front edge (vip_kit.py: stairs, runner, arch)
EYE = 1.15         # a standing fan's eyes above a bowl seat's centre (the seat centre is 0.45 m above the tread)
FLOOR_EYE = 1.6    # a standing fan's eyes above the floor
PIT = 1.8          # security pit between the stage lip and the barricade (m)
CHAIR_W, ROW = 0.52, 0.92  # ganged folding chairs: width, row pitch (m)
BLOCK_SEATS = 14   # seats between vertical aisles
AISLE = 1.5        # vertical aisle (m)
CROSS = 3.0        # cross aisle (m)
GA_PER_M2 = 2.5    # standing pit density
WALL_GAP = 4.0     # perimeter aisle in front of the bowl wall (m)


def bowl_edge(seats):
    """Front-row radius of the lower bowl by angle (1-degree bins) -> function(x, y) -> True if on the floor."""
    lower = np.array([s for sec in seats["sections"] if sec["tier"] == "lower" for s in sec["seats"]])
    x, y = lower[:, 0] / 100.0, -lower[:, 1] / 100.0
    th = (np.degrees(np.arctan2(y, x)).astype(int) + 360) % 360
    r = np.hypot(x, y)
    edge = np.full(360, np.inf)
    np.minimum.at(edge, th, r)
    for k in range(360):  # fill gaps (vomitories) from the neighbours
        if not np.isfinite(edge[k]):
            nb = [edge[(k + d) % 360] for d in range(-5, 6) if np.isfinite(edge[(k + d) % 360])]
            edge[k] = min(nb) if nb else 60.0

    def on_floor(px, py, gap=WALL_GAP):
        t = int(math.degrees(math.atan2(py, px))) % 360
        return math.hypot(px, py) < edge[t] - gap
    return on_floor, edge


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", default=str(REPO / "content/stages/stadium/stadium_horizon.json"))
    ap.add_argument("--png", help="write the plan drawing here")
    a = ap.parse_args()
    kit = json.load(open(a.kit))
    seats = json.load(open(SEATS))
    on_floor, edge = bowl_edge(seats)
    el = {e["id"]: e for e in kit["elements"]}
    deck, run, bst = el["deck_main"], el["runway"], el["bstage"]
    stage_front = deck["x"] + deck["w"] / 2                 # -54
    bar_x = stage_front + PIT                                # front barricade line
    run_y = run["d"] / 2 + PIT                               # runway barricade, each side
    run_end = run["x"] + run["w"] / 2
    ring_r = bst["r"] + PIT                                  # B-stage barricade ring
    bx, by = bst["x"], bst["y"]
    deck_half = deck["d"] / 2
    towers = [e for e in kit["elements"] if e["kind"] == "truss"]

    # ---- front of house and risers (behind the B-stage on the centre line, ~2/3 down the floor) ----
    foh = {"id": "foh", "kind": "foh_riser", "x": 35.0, "y": 0.0, "w": 10.0, "d": 14.0, "h": 0.6,
           "note": "Sound, lighting, video world under a tent; 0.6 m riser. Behind the B-stage so it never blocks it."}
    cam = {"id": "cam_foh", "kind": "camera_riser", "x": 28.5, "y": 0.0, "w": 3.0, "d": 5.0, "h": 1.8,
           "note": "Long-lens IMAG cameras, straight down the runway."}
    ada = [{"id": f"ada_{s}", "kind": "ada_platform", "x": 60.0, "y": s * 22.0, "w": 3.0, "d": 10.0, "h": 0.6,
            "note": "Wheelchair platform with companion seats."} for s in (1, -1)]
    # the VIP riser: behind front of house, where the mix position hides the stage. Three stepped decks facing a
    # screen that stands between the riser and the back of front of house and carries the show's camera cut.
    vip = {"id": "vip", "kind": "vip_riser", "x": VIP_X0 + VIP_TIER * len(VIP_TIERS) / 2, "y": 0.0,
           "w": VIP_TIER * len(VIP_TIERS), "d": VIP_D, "h": VIP_TIERS[-1], "x0": VIP_X0, "tier_m": VIP_TIER,
           "tiers": list(VIP_TIERS),
           "note": "StageVerse VIP riser: three stepped decks with drink rails, a bar and lounge on the top deck."}
    vscreen = {"id": "vip_screen", "kind": "vip_screen", "x": VIP_SCREEN_X, "y": 0.0, "w": VIP_SCREEN[0], "h": VIP_SCREEN[1],
               "z": VIP_SCREEN_Z, "note": "LED screen facing the VIP riser: the show's live camera cut, full frame."}
    keep_out = [(foh["x"], foh["y"], foh["w"] / 2 + 1.5, foh["d"] / 2 + 1.5), (cam["x"], cam["y"], 2.5, 3.5)]
    vip_back = VIP_X0 + VIP_BACK                     # behind the way in: stairs, the carpet runner, the entrance arch
    keep_out.append(((VIP_SCREEN_X - 1.0 + vip_back) / 2, 0.0, (vip_back - (VIP_SCREEN_X - 1.0)) / 2, VIP_D / 2 + 2.6))
    keep_out += [(p["x"], p["y"], p["w"] / 2 + 1.0, p["d"] / 2 + 1.0) for p in ada]
    keep_out += [(t["x"], t["y"], t["w"] / 2 + 2.0, t["d"] / 2 + 2.0) for t in towers]

    def clear(px, py):
        if not on_floor(px, py):
            return False
        if abs(py) < run_y + 0.6 and px < run_end + 1:
            return False
        if math.hypot(px - bx, py - by) < ring_r + 1.5:
            return False
        return all(not (abs(px - kx) < hw and abs(py - ky) < hd) for kx, ky, hw, hd in keep_out)

    # ---- GA pits along the runway ----
    pits, ga_total = [], 0
    bands = [("A1", "A2", bar_x, -34.0), ("A3", "A4", -32.0, -14.0)]
    for top, bot, x0, x1 in bands:
        for name, s in ((top, 1), (bot, -1)):
            y0, y1 = run_y, deck_half - 2.0
            # standing area actually on the floor
            area = sum(1 for gx in np.arange(x0, x1, 0.5) for gy in np.arange(y0, y1, 0.5) if on_floor(gx, s * gy)) * 0.25
            cap = int(area * GA_PER_M2)
            ga_total += cap
            pits.append({"id": name, "kind": "ga_pit", "x0": x0, "x1": x1, "y0": s * y0, "y1": s * y1,
                         "area_m2": round(area), "capacity": cap})

    # ---- reserved floor chairs: blocks of BLOCK_SEATS with aisles, all facing the main stage ----
    zones = [("B1", 1, -11.0, 26.0), ("B2", -1, -11.0, 26.0), ("C1", 1, 29.0 + 3.0, 50.0), ("C2", -1, 29.0 + 3.0, 50.0),
             ("C3", 1, 53.0, 75.0), ("C4", -1, 53.0, 75.0)]
    chairs, blocks, owner = [], [], []
    for name, s, x0, x1 in zones:
        n0 = len(chairs)
        rows = int((x1 - x0) / ROW)
        for r_ in range(rows):
            cx = x0 + r_ * ROW
            gy, k = 0.6, 0  # start just off the centre line
            while gy < 60:
                if k and k % BLOCK_SEATS == 0:
                    gy += AISLE
                py = s * gy
                if clear(cx, py):
                    chairs.append((round(cx, 2), round(py, 2), r_ + 1))
                    owner.append(name)
                gy += CHAIR_W
                k += 1
        blocks.append({"id": name, "kind": "chairs", "count": len(chairs) - n0})
    # C5: behind front of house, centre
    n0 = len(chairs)
    for r_ in range(int((75 - 42.0) / ROW)):
        cx = 42.0 + r_ * ROW
        for k in range(-16, 16):
            py = (k + 0.5) * CHAIR_W + (AISLE if k >= 0 else -AISLE) * 0
            if abs(py) < 7.5 and clear(cx, py):
                chairs.append((round(cx, 2), round(py, 2), r_ + 1))
                owner.append("C5")
    blocks.append({"id": "C5", "kind": "chairs", "count": len(chairs) - n0})

    # ---- sightlines: what stands between a place and the stage (boxes x0, x1, y0, y1, top; all from the floor) ----
    sight_blockers = np.array([
        (foh["x"] - foh["w"] / 2 - 0.2, foh["x"] + foh["w"] / 2 + 0.3, -foh["d"] / 2 - 0.3, foh["d"] / 2 + 0.3, 5.1),   # FOH roof
        (cam["x"] - 1.5, cam["x"] + 1.5, -2.5, 2.5, cam["h"] + 1.9),                                               # camera riser
        (VIP_SCREEN_X - 0.6, VIP_SCREEN_X + 0.1, -VIP_SCREEN[0] / 2 - 0.5, VIP_SCREEN[0] / 2 + 0.5,
         VIP_SCREEN_Z + VIP_SCREEN[1] + 0.5),                                                                      # VIP screen
        (VIP_X0, VIP_X0 + VIP_TIER * len(VIP_TIERS), -VIP_D / 2, VIP_D / 2, VIP_TIERS[-1] + 1.8),                  # VIP guests
    ])
    perf_z = deck["z"] + 1.3                                      # a performer's chest on the main deck
    targets = np.array([(deck["x"] + 3.0, yy, perf_z) for yy in (0.0, -9.0, 9.0)])

    def hidden(P):
        """P: (n, 3) eye points -> bool (n,): at least two of the three stage points are behind a blocker."""
        n_hidden = np.zeros(len(P), int)
        for tgt in targets:
            d = tgt - P                                                        # the sight line
            hit = np.zeros(len(P), bool)
            for x0, x1, y0, y1, top in sight_blockers:
                t0, t1 = np.zeros(len(P)), np.ones(len(P))
                for ax, lo, hi in ((0, x0, x1), (1, y0, y1), (2, -1.0, top)):
                    with np.errstate(divide="ignore", invalid="ignore"):
                        a = (lo - P[:, ax]) / d[:, ax]
                        b = (hi - P[:, ax]) / d[:, ax]
                    para = np.abs(d[:, ax]) < 1e-9
                    inside = (P[:, ax] >= lo) & (P[:, ax] <= hi)
                    a = np.where(para, np.where(inside, -np.inf, np.inf), a)
                    b = np.where(para, np.where(inside, np.inf, -np.inf), b)
                    t0 = np.maximum(t0, np.minimum(a, b))
                    t1 = np.minimum(t1, np.maximum(a, b))
                hit |= t0 < t1
            n_hidden += hit
        return n_hidden >= 2

    # floor chairs with no view of the stage (the strip behind front of house and the VIP riser) are not set out
    ch = np.array([(c[0], c[1], FLOOR_EYE) for c in chairs])
    gone = hidden(ch)
    floor_killed = int(gone.sum())
    chairs = [c for c, g in zip(chairs, gone) if not g]
    owner = [o for o, g in zip(owner, gone) if not g]
    for b in blocks:                              # block counts after the chairs with no view came out
        b["count"] = owner.count(b["id"])
    # the VIP riser's guests: standing along each deck's drink rail and across it, facing the screen
    vip_spots = []
    rng = np.random.default_rng(85)
    for ti, hgt in enumerate(VIP_TIERS):
        tx0 = VIP_X0 + ti * VIP_TIER
        last = ti == len(VIP_TIERS) - 1
        for row, off in enumerate((0.55, 1.5)):                    # high tables (and the bar, the lounge) fill the rest
            if last and row == 1:
                continue
            for yy in np.arange(-VIP_D / 2 + 1.9, VIP_D / 2 - 1.9 + 1e-6, 0.78):
                if last and abs(yy) < 1.1:
                    continue                                       # the way in stays clear
                if rng.random() < (0.9 if row == 0 else 0.6):
                    vip_spots.append((round(float(tx0 + off + rng.uniform(-0.12, 0.12)), 2),
                                      round(float(yy + rng.uniform(-0.15, 0.15)), 2), hgt))

    barricade = [
        {"id": "bar_front", "pts": [[bar_x, -deck_half], [bar_x, -run_y]], "note": "front of stage, stage right"},
        {"id": "bar_front_l", "pts": [[bar_x, run_y], [bar_x, deck_half]]},
        {"id": "bar_runway_r", "pts": [[bar_x, -run_y], [bx - math.sqrt(ring_r ** 2 - run_y ** 2), -run_y]]},
        {"id": "bar_runway_l", "pts": [[bar_x, run_y], [bx - math.sqrt(ring_r ** 2 - run_y ** 2), run_y]]},
        {"id": "bar_bstage", "circle": [bx, by, ring_r], "note": "ring round the B-stage, open where the runway meets it"},
    ]
    # production kills: low seats beside the stage whose view of it is blocked by an IMAG screen or PA hang
    stage_c = (deck["x"], 0.0)
    blockers = [(e["x"], e["y"], e["w"] / 2 + 1.0, e["d"] / 2 + 1.0) for e in kit["elements"]
                if e["kind"] == "led_surface" and e["id"].startswith("imag")]
    blockers += [(deck["x"] + deck["w"] / 2 - 2.0, s_ * (deck_half + 3.0), 1.5, 2.0) for s_ in (1, -1)]  # PA hangs

    def blocked(px, py):
        for kx, ky, hw, hd in blockers:
            for t in np.linspace(0.05, 0.95, 40):
                qx, qy = px + (stage_c[0] - px) * t, py + (stage_c[1] - py) * t
                if abs(qx - kx) < hw and abs(qy - ky) < hd:
                    return True
        return False
    prod_kills, kill_idx = 0, {}
    why = {"imag_pa": 0, "behind_stage": 0, "behind_foh": 0}
    for sec in seats["sections"]:
        A = np.array(sec["seats"], float)
        eyes = np.c_[A[:, 0] / 100, -A[:, 1] / 100, A[:, 2] / 100 + EYE]
        no_view = hidden(eyes)
        for k, st in enumerate(sec["seats"]):
            if st[5] == 2:
                continue
            x_m = st[0] / 100
            if x_m < stage_front:                 # a 180-degree sell: nothing upstage of the stage's front edge
                reason = "behind_stage"
            elif st[2] < 2400 and x_m < -20 and blocked(x_m, -st[1] / 100):
                reason = "imag_pa"
            elif no_view[k]:                      # behind front of house, the VIP screen or the VIP riser
                reason = "behind_foh"
            else:
                continue
            st[5] = 2
            why[reason] += 1
            prod_kills += 1
            kill_idx.setdefault(sec["id"], []).append(k)
    bowl = {k: 0 for k in ("clear", "side", "killed")}
    for sec in seats["sections"]:
        for st in sec["seats"]:
            bowl[("clear", "side", "killed")[st[5]]] += 1
    floor_total = ga_total + len(chairs) + 2 * 8 + len(vip_spots)
    doc = {
        "schemaVersion": 1, "stageKit": kit["stageKit"], "venue": "Stadium_Main",
        "units": "kit metres, field centre at the origin, +x toward the audience; chairs: [x, y, row], all face -X",
        "standards": {"security_pit_m": PIT, "chair_width_m": CHAIR_W, "row_pitch_m": ROW, "seats_between_aisles": BLOCK_SEATS,
                      "aisle_m": AISLE, "cross_aisle_m": CROSS, "perimeter_aisle_m": WALL_GAP, "ga_per_m2": GA_PER_M2},
        "capacity": {"floor_ga": ga_total, "floor_chairs": len(chairs), "ada": 16, "vip": len(vip_spots),
                     "floor_total": floor_total, "bowl_sold": bowl["clear"] + bowl["side"],
                     "bowl_side_view": bowl["side"], "bowl_killed": bowl["killed"], "production_kills": prod_kills,
                     "kills_behind_stage": why["behind_stage"], "kills_imag_pa": why["imag_pa"],
                     "kills_behind_foh": why["behind_foh"], "floor_chairs_no_view": floor_killed,
                     "show_total": floor_total + bowl["clear"] + bowl["side"]},
        "gaPits": pits, "chairBlocks": blocks, "chairs": chairs,
        "items": [foh, cam, vip, vscreen] + ada, "barricade": barricade,
        "vipSpots": vip_spots,
        "productionKills": {"note": "seat indexes per section (seats.json) killed for this kit: upstage of the stage's "
                                    "front edge (a 180-degree sell), view blocked by IMAG / PA, or view blocked by "
                                    "front of house and the VIP riser",
                            "seats": kill_idx},
    }
    out = Path(a.kit).with_suffix(".floor.json")
    out.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(json.dumps(doc["capacity"], indent=1))
    print(f"-> {out}")
    if a.png:
        draw(a.png, kit, seats, doc, edge)


def draw(path, kit, seats, doc, edge):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Circle, Rectangle, Polygon

    fig, ax = plt.subplots(figsize=(20, 15), dpi=110)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("white")
    cols = {0: "#6f97c2", 1: "#f0a830", 2: "#e4e4e4"}
    for sec in seats["sections"]:
        s = np.array(sec["seats"])
        for v in (0, 1, 2):
            m = s[:, 5] == v
            if m.any():
                ax.scatter(s[m, 0] / 100, -s[m, 1] / 100, s=0.6, color=cols[v], linewidths=0, rasterized=True)
        cx, cy = sec["centre_m"][:2]
        ax.text(cx, cy, sec["id"], fontsize=4.5, ha="center", va="center", color="#333" if sec["sold"] else "#aaa")
    th = np.radians(np.arange(361))
    r = np.r_[edge, edge[0]]
    ax.plot(r * np.cos(th), r * np.sin(th), color="#666", lw=0.8)
    # floor surface
    ax.fill((r - WALL_GAP) * np.cos(th), (r - WALL_GAP) * np.sin(th), color="#eceae4", zorder=0)
    for e in kit["elements"]:
        if e["kind"] == "deck":
            if e["shape"] == "rect":
                ax.add_patch(Rectangle((e["x"] - e["w"] / 2, e["y"] - e["d"] / 2), e["w"], e["d"], fc="#222", ec="k", zorder=3))
            else:
                ax.add_patch(Circle((e["x"], e["y"]), e["r"], fc="#222", ec="k", zorder=3))
        elif e["kind"] == "lift":
            ax.add_patch(Circle((e["x"], e["y"]), e["r"], fc="none", ec="#ff3b6b", ls="--", zorder=4))
        elif e["kind"] == "led_surface":
            ax.add_patch(Rectangle((e["x"] - e["w"] / 2, e["y"] - e["d"] / 2), e["w"], e["d"], fc="#1f6fd1", ec="#0b3d80", zorder=4))
        elif e["kind"] == "truss":
            ax.add_patch(Rectangle((e["x"] - e["w"] / 2, e["y"] - e["d"] / 2), e["w"], e["d"], fc="#777", ec="k", zorder=4))
            ax.text(e["x"] + 4, e["y"] + (3 if e["y"] > 0 else -3), "delay tower", fontsize=7, ha="center")
    for p in doc["gaPits"]:
        ax.add_patch(Rectangle((p["x0"], min(p["y0"], p["y1"])), p["x1"] - p["x0"], abs(p["y1"] - p["y0"]),
                               fc="#ffd9e2", ec="#d63b63", lw=1.2, zorder=2))
        ax.text((p["x0"] + p["x1"]) / 2, (p["y0"] + p["y1"]) / 2, f"{p['id']}\nGA pit\n{p['capacity']:,}", ha="center",
                va="center", fontsize=9, color="#9c1e43", zorder=5)
    ch = np.array(doc["chairs"])
    ax.scatter(ch[:, 0], ch[:, 1], s=0.6, color="#444", marker="s", linewidths=0, zorder=2, rasterized=True)
    labels = {"B1": (6, 22), "B2": (6, -22), "C1": (42, 22), "C2": (42, -22), "C3": (66, 22), "C4": (66, -22), "C5": (66, 0)}
    for b in doc["chairBlocks"]:
        if not b["count"]:
            continue
        x, y = labels[b["id"]]
        ax.text(x, y, f"{b['id']}\n{b['count']:,} chairs", ha="center", va="center", fontsize=9, color="#0b3d80",
                bbox=dict(fc="white", ec="none", alpha=0.75), zorder=6)
    for it in doc["items"]:
        fc = {"foh_riser": "#3a3a3a", "camera_riser": "#7a5c1f", "ada_platform": "#2c7a4b", "vip_riser": "#b3122a",
              "vip_screen": "#1f6fd1"}[it["kind"]]
        if it["kind"] == "vip_screen":
            ax.add_patch(Rectangle((it["x"] - 0.4, it["y"] - it["w"] / 2), 0.8, it["w"], fc=fc, ec="#0b3d80", zorder=5))
            continue
        ax.add_patch(Rectangle((it["x"] - it["w"] / 2, it["y"] - it["d"] / 2), it["w"], it["d"], fc=fc, ec="k", zorder=5))
        lab = {"foh_riser": "FOH\nmix", "camera_riser": "cam", "ada_platform": "ADA", "vip_riser": "VIP"}[it["kind"]]
        ax.text(it["x"], it["y"], lab, color="white", ha="center", va="center", fontsize=8, zorder=6)
    for b in doc["barricade"]:
        if "circle" in b:
            cx, cy, rr = b["circle"]
            ax.add_patch(Circle((cx, cy), rr, fc="none", ec="#d63b63", lw=2, zorder=4))
        else:
            (x0, y0), (x1, y1) = b["pts"]
            ax.plot([x0, x1], [y0, y1], color="#d63b63", lw=2, zorder=4)
    ax.text(-63, 0, "MAIN STAGE\n(Horizon)", color="white", ha="center", va="center", fontsize=10, rotation=90, zorder=6)
    ax.text(8, 0, "B", color="white", ha="center", va="center", fontsize=12, zorder=6)
    ax.text(-27, 0, "runway", color="white", ha="center", va="center", fontsize=7, zorder=6)
    c = doc["capacity"]
    title = (f"Arizona Rae Live  |  Stadium Horizon, end stage  |  floor and seating plan v1\n"
             f"Show capacity {c['show_total']:,}  =  floor {c['floor_total']:,} (GA pits {c['floor_ga']:,}, chairs "
             f"{c['floor_chairs']:,}, ADA {c['ada']})  +  bowl sold {c['bowl_sold']:,} (incl. {c['bowl_side_view']:,} side view)."
             f"  Killed: {c['bowl_killed']:,} (nothing sold upstage of the stage front; {c['kills_imag_pa']:,} blocked by "
             f"IMAG/PA, {c['kills_behind_foh']:,} behind FOH and the VIP riser)")
    ax.set_title(title, fontsize=12, loc="left")
    from matplotlib.lines import Line2D
    leg = [Line2D([], [], marker="o", ls="", color=cols[0], label="bowl: sold"), Line2D([], [], marker="o", ls="", color=cols[1], label="bowl: side view (sold)"),
           Line2D([], [], marker="o", ls="", color=cols[2], label="bowl: killed (tarped)"), Line2D([], [], color="#d63b63", lw=2, label="barricade (1.8 m security pit)"),
           Line2D([], [], marker="s", ls="", color="#1f6fd1", label="LED (skyline columns, IMAG)"), Line2D([], [], marker="s", ls="", color="#444", label="floor chairs")]
    ax.legend(handles=leg, loc="lower left", fontsize=9, framealpha=0.9)
    ax.set_aspect("equal")
    ax.set_xlim(-175, 175)
    ax.set_ylim(-160, 160)
    ax.axis("off")
    ax.text(170, -158, "audience to the right of the stage  |  1 grid = field metres  |  section numbers approximate",
            ha="right", fontsize=8, color="#666")
    plt.savefig(path, bbox_inches="tight")
    print(f"plan -> {path}")


if __name__ == "__main__":
    main()
