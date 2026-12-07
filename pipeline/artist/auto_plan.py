"""First-draft choreo plan for a song nobody has choreographed yet (schema choreo-plan.v1), from its analysis.

An artist uploads a song; this gives them a show for it straight away, built like a touring choreographer would:
- Sections on 8-bar phrases (4 bars at the edges), labelled from loudness: the loudest third of phrases are hooks
  (chorus), the phrase before a hook is a prechorus, quiet first/last phrases are intro/outro, a quiet phrase after
  the first hook is a breakdown, the rest are verses.
- She holds a pose for the intro, grooves the verses, builds the prechorus, hits the hook with her signature
  routine (or the best big move), and freezes for the outro. On the second hook she walks downstage to the edge.
- Dancers come in on the first prechorus and change formation every section; unison on hooks.
make_routines.py then fills in the phrase-by-phrase moves. Edit the plan by hand afterwards if you want (or with
the tour-choreographer skill); re-running this overwrites it.

    python pipeline/artist/auto_plan.py --beats song.beats.json --song "Title" --artist "Name" --audio file.wav \
        --out plan.json [--kit stadium_horizon] [--job opener] [--signature] [--dancers 6]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

FORMATIONS = ["line", "v", "stagger", "diamond", "split_wings", "flank"]


def phrases(downbeats, dur_ms):
    """Bar starts -> phrase boundaries (ms): 8 bars, with a short first/last phrase where the bars run out."""
    bars = list(downbeats)
    if not bars or bars[0] > 200:
        bars = [0] + bars
    edges = [0]
    i = 1 if bars[0] == 0 else 0
    first = 4 if len(bars) > 24 else 2
    k = first
    while k < len(bars):
        edges.append(bars[k])
        k += 8
    if dur_ms - edges[-1] < 4 * (bars[1] - bars[0] if len(bars) > 1 else 2000) and len(edges) > 2:
        edges.pop()  # a short tail joins the last phrase
    edges.append(dur_ms)
    return edges


def label(energies):
    n = len(energies)
    e = np.array(energies)
    hook = e >= np.quantile(e, 0.67)
    out = ["verse"] * n
    for i in range(n):
        if hook[i]:
            out[i] = "chorus"
    if n > 2 and e[0] < np.median(e):
        out[0] = "intro"
    if n > 3 and e[-1] < np.median(e):
        out[-1] = "outro"
    first_hook = next((i for i in range(n) if out[i] == "chorus"), n)
    for i in range(1, n):
        if out[i] == "chorus" and out[i - 1] == "verse":
            out[i - 1] = "prechorus"
        if i > first_hook and out[i] == "verse" and e[i] < np.quantile(e, 0.25):
            out[i] = "breakdown"
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--beats", required=True, type=Path)
    ap.add_argument("--song", required=True)
    ap.add_argument("--artist", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--kit", default="stadium_horizon")
    ap.add_argument("--job", default="other")
    ap.add_argument("--signature", action="store_true", help="the artist has a signature routine for the hooks")
    ap.add_argument("--dancers", type=int, default=6, help="dancers on the song (0: the artist alone)")
    ap.add_argument("--lasers", choices=("auto", "show", "off"), default="auto",
                    help="show: a full laser show (lasers on every hook and drop, a fan through the haze on the build "
                         "and the bridge); off: no lasers at all; auto: the lighting desk's default")
    ap.add_argument("--credits", nargs="*", default=[])
    a = ap.parse_args()
    b = json.loads(a.beats.read_text())
    hop = b["energy"]["hopMs"]
    env = np.array(b["energy"]["values"], dtype=float)
    dur = int(hop * len(env))
    edges = phrases(b["downbeats"], dur)
    bar_ms = 240000.0 / b["bpm"]
    energies = [float(env[int(s / hop):max(int(s / hop) + 1, int(e / hop))].mean()) for s, e in zip(edges, edges[1:])]
    lo, hi = min(energies), max(energies)
    norm = [round(0.1 + 0.9 * (x - lo) / (hi - lo + 1e-9), 2) for x in energies]
    labels = label(energies)
    hooks = 0
    sections = []
    dancers_in = False
    for i, (s, e) in enumerate(zip(edges, edges[1:])):
        lab, en = labels[i], norm[i]
        bars = max(1, round((e - s) / bar_ms))
        perf = {"at": "center", "facing": "audience"}
        if lab == "intro":
            perf["moves"] = ["pose"]
            perf["notes"] = "Still silhouette while the track builds."
        elif lab == "outro":
            perf["moves"] = ["pose"]
            perf["notes"] = "Freeze on the last hit."
        elif lab == "chorus":
            hooks += 1
            perf["moves"] = ["signature"] if a.signature else ["HipHopFull" if en >= 0.8 else "PopRoutine"]
            if hooks == 2:  # second hook: take the downstage edge, closer to the crowd
                perf = {"travel": {"from": "center", "to": "downstage", "style": "strut", "startMs": int(s),
                                   "endMs": int(s + 2 * bar_ms)}, "facing": "audience", "moves": perf["moves"],
                        "notes": "Struts to the downstage edge on the hook."}
            elif hooks > 2:
                perf["at"] = "downstage"
        elif lab == "prechorus":
            perf["moves"] = ["BodyWave"]
        elif lab == "breakdown":
            perf["moves"] = ["point", "hair"]
        else:
            perf["moves"] = ["HipHopGroove" if en >= 0.5 else "PopGroove"]
        if hooks >= 2 and "travel" not in perf and lab not in ("intro",):
            perf["at"] = "downstage"
        sec = {"label": lab, "startMs": int(s), "endMs": int(e), "bars": bars, "energy": en, "performer": perf}
        if a.lasers == "show":
            if lab in ("chorus", "drop", "dance_break") or en >= 0.8:
                sec["cues"] = ["lasers full"]
            elif lab in ("prechorus", "bridge", "breakdown"):
                sec["cues"] = ["laser fan through the haze"]
        elif a.lasers == "off":
            sec["cues"] = ["no lasers"]
        if a.dancers > 0 and (lab in ("prechorus", "chorus") or dancers_in and lab not in ("outro", "breakdown")):
            dancers_in = True
            sec["dancers"] = {"count": a.dancers, "formation": FORMATIONS[i % len(FORMATIONS)], "at": "center",
                              "moves": perf["moves"] if lab == "chorus" else ["HipHopBounce"]}
        sections.append(sec)
    plan = {"schemaVersion": 1, "song": a.song, "artist": a.artist, "audio": a.audio, "stageKit": a.kit,
            "bpm": b["bpm"], "showJob": a.job,
            "summary": "First-draft plan from the song's analysis (pipeline/artist/auto_plan.py): pose intro, grooves "
                       "on verses, hooks on the signature routine, downstage from the second hook, dancers from the "
                       "first prechorus. Edit freely.",
            "credits": a.credits, "clips": {}, "sections": sections}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(plan, indent=2) + "\n")
    print(f"{a.song}: " + " ".join(f"{s['label']}({s['bars']})" for s in sections))


if __name__ == "__main__":
    main()
