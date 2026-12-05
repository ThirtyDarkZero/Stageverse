"""Put Rob's Mixamo moves on Arizona Rae's rig (and her dancers, who share it), and write the move library.

Each move: glb_anim_to_fbx.py (Mixamo FBX -> joint landmarks, horizontal travel removed and recorded) ->
retarget_meshy.py (onto SK_ArizonaRae) -> unreal/SourceArt/Characters/ArizonaRae/Anims/A_ArizonaRae_<Name>.fbx,
plus clips.json (length, speed) and content/choreo/moves.json, the library the tour-choreographer skill picks from
(style, energy, travel, length, which crowd/section moments it suits).

The Mixamo files themselves stay out of the repo (licence: no redistributing the raw files); point --src at them.
    python pipeline/motion/mixamo_moves.py --src <folder of Mixamo FBX> [--only "Hip Hop Dancing 2"] [--preview DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ANIMS = REPO / "unreal/SourceArt/Characters/ArizonaRae/Anims"
RIG = REPO / "unreal/SourceArt/Characters/ArizonaRae/SK_ArizonaRae.fbx"
HERE = Path(__file__).resolve().parent

# file stem -> (clip name, kind, style, energy 1-5, tags). Crowd-only moves (cheers, claps, sitting) go to the crowd
# bake instead; fighting moves and one famous dance (a recognisable routine) are left out on purpose.
MOVES = {
    "Hip Hop Dancing 1": ("HipHopBounce", "dance", "hip hop", 2, ["groove", "verse", "pocket"]),
    "Hip Hop Dancing 2": ("HipHopFull", "dance", "hip hop", 5, ["chorus", "drop", "big"]),
    "Hip Hop Dancing 3": ("HipHopHit", "dance", "hip hop", 3, ["hit", "accent"]),
    "Hip Hop Dancing 4": ("HipHopTravel", "dance", "hip hop", 4, ["chorus", "travel"]),
    "Hip Hop Dancing 5": ("HipHopFootwork", "dance", "hip hop", 4, ["dance_break", "footwork"]),
    "Hip Hop Dancing 6": ("HipHopGroove", "dance", "hip hop", 3, ["verse", "groove"]),
    "Hip Hop Dancing 7": ("HipHopStep", "dance", "hip hop", 3, ["prechorus", "step"]),
    "Hip Hop Dancing 8": ("HipHopCombo", "dance", "hip hop", 5, ["dance_break", "big"]),
    "Hip Hop Dancing 9": ("HipHopArms", "dance", "hip hop", 3, ["verse", "arms"]),
    "Hip Hop Dancing 10": ("HipHopChorus", "dance", "hip hop", 4, ["chorus"]),
    "Arms Hip Hop Dance": ("ArmsWave", "dance", "hip hop", 3, ["bridge", "arms"]),
    "Booty Hip Hop Dance": ("BootyBounce", "dance", "hip hop", 4, ["chorus", "hips"]),
    "Slide Hip Hop Dance": ("SlideStep", "dance", "hip hop", 4, ["dance_break", "travel"]),
    "Step Hip Hop Dance": ("StepTouch", "dance", "hip hop", 3, ["verse", "step"]),
    "Wave Hip Hop Dance": ("BodyWave", "dance", "hip hop", 3, ["prechorus", "body_roll"]),
    "Dancing": ("PopGroove", "dance", "pop", 3, ["verse", "travel"]),
    "Dancing 2": ("PopTravel", "dance", "pop", 4, ["chorus", "travel"]),
    "Dancing 3": ("PopArms", "dance", "pop", 3, ["verse", "arms"]),
    "Dancing 4": ("PopRoutine", "dance", "pop", 4, ["chorus", "routine"]),
    "Dancing Maraschino Step": ("MaraschinoStep", "dance", "pop", 3, ["verse", "step"]),
    "Dancing Twerk": ("Twerk", "dance", "hip hop", 4, ["dance_break", "hips"]),
    "Shuffling": ("Shuffle", "dance", "edm", 4, ["drop", "footwork"]),
    "Jazz Dancing": ("JazzKick", "dance", "jazz", 3, ["bridge", "kicks"]),
    "Jazz Dancing 2": ("JazzTravel", "dance", "jazz", 3, ["travel"]),
    "Jazz Dancing 3": ("JazzTurn", "dance", "jazz", 4, ["turn", "travel"]),
    "Jazz Dancing 4": ("JazzAccent", "dance", "jazz", 3, ["accent"]),
    "Bellydancing": ("HipCircles", "dance", "belly", 2, ["intro", "hips", "slow"]),
    "Salsa Dancing": ("Salsa", "dance", "latin", 4, ["dance_break", "latin"]),
    "Salsa Dancing 2": ("SalsaB", "dance", "latin", 4, ["dance_break", "latin"]),
    "Samba Dancing": ("Samba", "dance", "latin", 5, ["drop", "latin"]),
    "Samba Dancing 2": ("SambaB", "dance", "latin", 5, ["drop", "latin"]),
    "Samba Dancing 3": ("SambaC", "dance", "latin", 5, ["drop", "latin"]),
    "Samba Dancing 4": ("SambaD", "dance", "latin", 4, ["latin"]),
    "Samba Dancing 5": ("SambaE", "dance", "latin", 5, ["latin"]),
    "Northern Soul Dance": ("SoulDance", "dance", "soul", 4, ["dance_break", "travel"]),
    "Northern Soul Floor Combo": ("SoulFloorCombo", "dance", "soul", 5, ["dance_break", "floor"]),
    "Northern Soul Floor Spin": ("SoulFloorSpin", "dance", "soul", 5, ["dance_break", "floor", "spin"]),
    "Northern Soul Spin Combo": ("SoulSpinCombo", "dance", "soul", 4, ["spin"]),
    "Northern Soul Spin": ("SoulSpin", "dance", "soul", 4, ["spin", "hit"]),
    "Happy": ("HappyBounce", "dance", "hype", 3, ["outro", "crowd_hype"]),
    "Excited": ("ExcitedHype", "dance", "hype", 4, ["crowd_hype"]),
    "Joyful Jump": ("JoyJump", "dance", "hype", 5, ["drop", "jump", "crowd_hype"]),
    "Fist Pump": ("FistPump", "dance", "hype", 4, ["crowd_hype", "hit"]),
    "Female Dance Pose": ("PoseA", "pose", "pose", 1, ["pose", "intro", "ending"]),
    "Female Dance Pose 2": ("PoseB", "pose", "pose", 1, ["pose", "intro", "ending"]),
    "Female Dance Pose 3": ("PoseC", "pose", "pose", 1, ["pose", "intro", "ending"]),
    "Female Dance Pose 4": ("PoseD", "pose", "pose", 1, ["pose", "intro", "ending"]),
    "Female Walk": ("FemaleWalk", "walk", "walk", 1, ["walk"]),
    "Female Start Walking": ("WalkStart", "walk_start", "walk", 1, ["walk"]),
    "Female Stop Walking": ("WalkStop", "walk_stop", "walk", 1, ["walk"]),
    "Arizona Rae Walk": ("RaeWalk", "walk", "walk", 1, ["walk", "strut"]),
    "Arizona Rae Walk 2": ("RaeWalkLong", "walk", "walk", 1, ["walk"]),
    "Walking Turn 180": ("WalkTurn180", "turn", "walk", 1, ["turn"]),
    "Backward Walking Turn": ("BackTurn", "turn", "walk", 1, ["turn"]),
    "Walk In Circle": ("WalkCircle", "walk", "walk", 1, ["walk"]),
    "idle": ("IdleBreathe", "idle", "idle", 1, ["idle"]),
    "left turn 90": ("TurnLeft90", "turn", "walk", 1, ["turn"]),
    "right turn 90": ("TurnRight90", "turn", "walk", 1, ["turn"]),
}


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if l.startswith(("CLIP", "  ", "ANIM", "PREVIEWS", "Traceback", "  File", "Error", "SystemExit")))
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, type=Path)
    ap.add_argument("--work", type=Path, default=Path("/tmp/mixamo_work"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--preview", type=Path, help="folder for 12-frame previews of each move")
    ap.add_argument("--py", default=sys.executable, help="Python with bpy")
    a = ap.parse_args()
    files = {p.stem: p for p in a.src.rglob("*.fbx")}
    a.work.mkdir(parents=True, exist_ok=True)
    lib_path = REPO / "content/choreo/moves.json"
    lib = json.loads(lib_path.read_text()) if lib_path.exists() else {"moves": {}}
    side = ANIMS / "clips.json"
    for stem, (name, kind, style, energy, tags) in MOVES.items():
        if a.only and stem not in a.only:
            continue
        src = files.get(stem)
        if not src:
            print(f"skip {stem}: not in {a.src}")
            continue
        clip = f"A_ArizonaRae_{name}"
        poses = a.work / f"{clip}.json"
        short = kind == "pose"
        cmd = [a.py, "-I", str(HERE / "glb_anim_to_fbx.py"), "--glb", str(src), "--fbx", str(a.work / f"{clip}.fbx"),
               "--poses", str(poses), "--sidecar", str(side), "--kind", kind if kind in ("walk", "turn", "idle") else "dance"]
        if kind in ("walk", "dance", "idle"):
            cmd.append("--in-place")
        print(run(cmd))
        cmd = [a.py, "-I", str(HERE / "retarget_meshy.py"), "--rig", str(RIG), "--poses", str(poses),
               "--out", str(ANIMS / f"{clip}.fbx"), "--name", name, "--loop-frames", "0" if short or kind in ("turn", "walk_start", "walk_stop") else "12"]
        if a.preview:
            a.preview.mkdir(parents=True, exist_ok=True)
            cmd += ["--preview", str(a.preview / f"{name}.png")]
        print(run(cmd))
        c = json.loads(side.read_text()).get(clip, {})
        lib["moves"][name] = {"clip": clip, "kind": kind, "style": style, "energy": energy, "tags": tags,
                              "seconds": c.get("seconds"), "travel_mps": c.get("speed_mps", 0.0), "source": f"Mixamo: {stem}"}
    lib_path.parent.mkdir(parents=True, exist_ok=True)
    lib["about"] = ("Arizona Rae's move library (her rig; the dancers share it). Plans name a move in a section's clips map; "
                    "energy 1-5; tags say which sections and moments it suits. Built by pipeline/motion/mixamo_moves.py.")
    lib_path.write_text(json.dumps(lib, indent=1, sort_keys=True) + "\n")
    print(f"{len(lib['moves'])} moves in {lib_path}")


if __name__ == "__main__":
    main()
