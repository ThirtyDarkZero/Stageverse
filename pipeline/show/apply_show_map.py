"""Write an artist's show map (content/choreo/<slug>/show_map.json: each song's job, summary, photo moment and, per
section, the stage area, dancers' formation, a note, the camera and cues) into the choreo plans, the way Arizona
Rae's set was planned by hand.

    python pipeline/show/apply_show_map.py --artist content/artists/rob_hayes/artist.json
    python pipeline/show/stage_path.py plans --artist ... --walk RobWalk --run RobRun   # his path round each area
    python pipeline/tools/make_routines.py --artist ... --plans content/choreo/<slug>  # dancers' routines
    python pipeline/show/check_show_map.py --artist ...                                 # stage manager's check

Per section it sets performer.notes, camera, the map's cues (added to the plan's own laser cues), and the dancers
(count from the artist's set, the map's formation, a note). Where the map has no dancers the block is removed.
Dancers stand round "center" (build_show.py moves them with him: their "at" becomes his point on the main deck
once stage_path has run, see --follow).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
JOBS = {"opener": "opener", "closer": "closer", "runway_song": "runway", "bstage_intimate": "bstage",
        "dance_song": "dance_break", "dancer_intro": "dance_break"}
AREA_WORDS = {"C": "centre", "D": "downstage centre", "L": "stage left", "R": "stage right",
              "DL": "downstage left", "DR": "downstage right", "WL": "far stage left", "WR": "far stage right",
              "RW": "mid-runway", "B": "B stage", "BL": "on the B-stage lift"}
FORMATION_NOTES = {"v": "V behind him, mirroring his moves.", "stagger": "Two staggered rows, their own grooves.",
                   "flank": "Close in either side of him.", "split_wings": "Out to the wings.",
                   "diamond": "Diamond behind him.", "line": "Upstage line.", "none": "Freeze where they are.",
                   "circle": "Circle.", "canon": "Ripple, one after another."}


def apply(a):
    art = json.loads(a.artist.read_text())
    plan_dir = REPO / "content/choreo" / art["slug"]
    smap = json.loads((plan_dir / "show_map.json").read_text())["songs"]
    n_dancers = (art.get("set") or {}).get("dancers", 4)
    for sg in art["songs"]:
        stem = Path(sg["plan"]).stem
        mp = smap.get(stem)
        pp = plan_dir / sg["plan"]
        plan = json.loads(pp.read_text())
        if not mp:
            print(f"{stem}: not in the show map")
            continue
        secs = plan["sections"]
        if len(mp["sections"]) != len(secs):
            raise SystemExit(f"{stem}: show map has {len(mp['sections'])} sections, the plan {len(secs)}")
        plan["showJob"] = JOBS.get(mp["job"], "other")
        plan["summary"] = mp["summary"]
        plan["photoMoment"] = mp["photoMoment"]
        # the dancers' own moves on this song (from a section that has them) for sections the map adds them to
        base_moves = next((s["dancers"].get("moves") for s in secs if (s.get("dancers") or {}).get("moves")),
                          ["HipHopGroove"])
        own = {"no lasers", "lasers full", "laser fan through the haze"}
        for s, m in zip(secs, mp["sections"]):
            perf = s["performer"]
            perf["notes"] = f"{AREA_WORDS.get(m['area'], m['area'])}: {m['note']}"
            s["camera"] = m["camera"]
            cues = [c for c in s.get("cues", []) if c in own or c.startswith("lasers") or "laser" in c]
            s["cues"] = cues + [c for c in m.get("cues") or [] if c not in cues]
            if m.get("dancers") and art_dancers(sg):
                d = s.get("dancers") or {"count": n_dancers, "moves": list(base_moves)}
                d["count"] = d.get("count") or n_dancers
                d["formation"] = m["dancers"]
                d["at"] = "center"
                d["notes"] = FORMATION_NOTES.get(m["dancers"], "")
                d.setdefault("moves", list(base_moves))
                s["dancers"] = d
            else:
                s.pop("dancers", None)
        plan.setdefault("credits", [])
        pp.write_text(json.dumps(plan, indent=2) + "\n")
        print(f"{stem}: {mp['job']}, {len(secs)} sections, "
              f"dancers in {sum(1 for s in secs if s.get('dancers'))}")


def art_dancers(sg):
    return bool(sg.get("dancers"))


def follow(a):
    """After stage_path: the dancers stand round his own point on the main deck (or centre when he is out on the
    runway or the B stage), so a V on a stage-left hook is behind him on stage left."""
    art = json.loads(a.artist.read_text())
    plan_dir = REPO / "content/choreo" / art["slug"]
    for sg in art["songs"]:
        pp = plan_dir / sg["plan"]
        plan = json.loads(pp.read_text())
        for s in plan["sections"]:
            d = s.get("dancers")
            if not d:
                continue
            perf = s["performer"]
            end = (perf.get("path") or [{}])[0].get("to") or perf.get("at")
            # where he settles for the section: the end of its first walk (the move into the area), else where he
            # starts; on the main deck only (x < the runway's top)
            if isinstance(end, list) and end[0] < -54.5:
                d["at"] = [round(end[0], 2), round(max(-22.0, min(22.0, end[1])), 2)]
            else:
                d["at"] = "center"
        pp.write_text(json.dumps(plan, indent=2) + "\n")
    print("dancers follow his area on the main deck")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artist", required=True, type=Path)
    ap.add_argument("--follow", action="store_true", help="after stage_path: dancers round his area")
    a = ap.parse_args()
    (follow if a.follow else apply)(a)


if __name__ == "__main__":
    main()
