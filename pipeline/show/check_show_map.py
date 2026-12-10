"""Stage manager's check of an artist's set against its show map: every step on a deck, a human pace, arrivals in
each section's planned area, no overlapping travel, and on the lift before it moves.

    python pipeline/show/check_show_map.py --artist content/artists/rob_hayes/artist.json

Exits 1 when anything fails, so a build can stop on it. Warnings (late arrivals that still land inside the section)
are printed but do not fail.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WALK_MAX, RUN_MAX = 1.9, 4.0


def on_deck(kit, p, margin=0.3):
    x, y = p
    for e in kit["elements"]:
        if e["kind"] != "deck":
            continue
        if e.get("shape") == "disc":
            if math.hypot(x - e["x"], y - e["y"]) <= e["r"] - margin:
                return e["id"]
        elif abs(x - e["x"]) <= e["w"] / 2 - margin + 1e-6 and abs(y - e["y"]) <= e["d"] / 2 - margin + 1e-6:
            return e["id"]
    # the joins: the runway meets the main deck's front edge and the B stage's rim
    return None


def region_of(kit, p):
    d = on_deck(kit, p, margin=0.0)
    return {"deck_main": "main", "runway": "rw", "bstage": "b"}.get(d)


def check(a):
    art = json.loads(a.artist.read_text())
    kp = REPO / str(art.get("stageKit", ""))
    kit = json.loads((kp if kp.is_file() else REPO / "content/stages/stadium/stadium_horizon.json").read_text())
    lift = next((e for e in kit["elements"] if e["kind"] == "lift"), None)
    plan_dir = REPO / "content/choreo" / art["slug"]
    smap = json.loads((plan_dir / "show_map.json").read_text())["songs"]
    fails, warns = [], []
    for sg in art["songs"]:
        stem = Path(sg["plan"]).stem
        plan = json.loads((plan_dir / sg["plan"]).read_text())
        mp = smap.get(stem)
        secs = plan["sections"]
        if not mp or len(mp["sections"]) != len(secs):
            fails.append(f"{stem}: no show map for every section")
            continue
        last_end, last_pos = 0.0, None
        lift_up = []  # (from ms, to ms) while the lift is off the floor
        up_at = None
        for i, s in enumerate(secs):
            for c in s.get("cues", []):
                m = re.match(r"lift (\S+) (up|down)", c)
                if m and m.group(2) == "up":
                    up_at = s["startMs"]
                elif m and up_at is not None:
                    lift_up.append((up_at, s["startMs"] + 4000))
                    up_at = None
        if up_at is not None:
            lift_up.append((up_at, secs[-1]["endMs"]))
        for i, (s, m) in enumerate(zip(secs, mp["sections"])):
            perf = s["performer"]
            tag = f"{stem} #{i} {s['label']} {m['area']}"
            at = perf.get("at")
            if last_pos is not None and at and math.dist(at, last_pos) > 0.05:
                fails.append(f"{tag}: starts at {at}, but the last section left him at {last_pos} (a jump)")
            if at and not on_deck(kit, at):
                fails.append(f"{tag}: starts off the stage at {at}")
            pos = at
            for leg in perf.get("path", []):
                if leg["startMs"] < last_end - 1:
                    fails.append(f"{tag}: a walk starts at {leg['startMs'] / 1000:.1f} s before the last one ends "
                                 f"({last_end / 1000:.1f} s)")
                dur = (leg["endMs"] - leg["startMs"]) / 1000
                dist = math.dist(leg["from"], leg["to"])
                v = dist / max(dur, 1e-3)
                if v > RUN_MAX or (leg["style"] == "walk" and v > WALK_MAX):
                    fails.append(f"{tag}: {leg['style']} at {v:.1f} m/s")
                for k in range(11):  # the straight line between the ends stays on the decks
                    q = [leg["from"][j] + (leg["to"][j] - leg["from"][j]) * k / 10 for j in (0, 1)]
                    if not on_deck(kit, q, margin=0.2):
                        fails.append(f"{tag}: walks off the stage near {[round(c, 1) for c in q]}")
                        break
                if pos and math.dist(pos, leg["from"]) > 0.05:
                    fails.append(f"{tag}: a walk starts from {leg['from']}, he is at {pos}")
                pos, last_end = leg["to"], leg["endMs"]
                if lift:
                    for u0, u1 in lift_up:  # nobody walks on or off the lift while it is up
                        if leg["endMs"] > u0 and leg["startMs"] < u1:
                            on0 = math.dist(leg["from"], (lift["x"], lift["y"])) <= lift["r"]
                            on1 = math.dist(leg["to"], (lift["x"], lift["y"])) <= lift["r"]
                            if on0 != on1:
                                fails.append(f"{tag}: steps {'off' if on0 else 'onto'} the lift while it is up")
            last_pos = pos
        # where he is through each section (every half second), against its planned area: he must be there for a
        # good part of it (he may arrive during it, or set off for the next deck before it ends)
        legs = sorted((l for s in secs for l in s["performer"].get("path", [])), key=lambda l: l["startMs"])
        start = secs[0]["performer"].get("at")
        def where(t):
            p = start
            for l in legs:
                if t < l["startMs"]:
                    break
                if t < l["endMs"]:
                    k = (t - l["startMs"]) / max(l["endMs"] - l["startMs"], 1)
                    return [l["from"][j] + (l["to"][j] - l["from"][j]) * k for j in (0, 1)]
                p = l["to"]
            return p
        for i, (s, m) in enumerate(zip(secs, mp["sections"])):
            tag = f"{stem} #{i} {s['label']} {m['area']}"
            want = {"RW": "rw", "B": "b", "BL": "b"}.get(m["area"], "main")
            ts = list(range(s["startMs"], s["endMs"], 500))
            there = [t for t in ts if region_of(kit, where(t)) == want]
            share = len(there) / max(len(ts), 1)
            travel = bool(re.search(r"\b(walks?|runs?)\b", m.get("note", "").lower()))
            if share < 0.35 and travel and region_of(kit, where(s["endMs"] - 1)) == want:
                warns.append(f"{tag}: a travel section: on the way for most of it, arrives "
                             f"{(there[0] - s['startMs']) / 1000:.0f} s into {(s['endMs'] - s['startMs']) / 1000:.0f} s")
            elif share < 0.35:
                fails.append(f"{tag}: on the planned deck for only {share:.0%} of the section")
            elif there and there[0] - s["startMs"] > 0.6 * (s["endMs"] - s["startMs"]):
                warns.append(f"{tag}: arrives {(there[0] - s['startMs']) / 1000:.0f} s into a "
                             f"{(s['endMs'] - s['startMs']) / 1000:.0f} s section")
            if lift:
                for u0, u1 in lift_up:  # on the middle of the lift the whole time it is up
                    for t in range(max(u0, s["startMs"]), min(u1, s["endMs"]), 250):
                        q = where(t)
                        if m["area"] == "BL" and math.dist(q, (lift["x"], lift["y"])) > lift["r"] * 0.7:
                            fails.append(f"{tag}: off the middle of the lift at {t / 1000:.1f} s while it is up")
                            break
        print(f"{stem}: {len(secs)} sections, areas {' '.join(x['area'] for x in mp['sections'])}")
    for w in warns:
        print("  warn:", w)
    for f in fails:
        print("  FAIL:", f)
    print(f"{len(fails)} failures, {len(warns)} warnings")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artist", required=True, type=Path)
    sys.exit(check(ap.parse_args()))


if __name__ == "__main__":
    main()
