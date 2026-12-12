"""The whole night as one Unreal show: every act and every DJ changeover on one clock (UE 5.3).

    UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_concert.py
        --concert <repo>/content/show/obsidian_live.setlist.json --level /Game/Venues/Stadium_Main/Stadium_Main"

The concert set list (content/show/obsidian_live.setlist.json) lists every song of the night in order. An act's songs
carry "act" (the performer actor's label, e.g. ArizonaRae); the DJ's songs carry "changeover". Its "acts" block gives
each act's clips, dancers, LED reels and pyro.

One build_show.py pass per act (--act) into one sequence, /Game/Shows/Concerts/LS_<Name>:
  - each artist walks on from her dressing room in the outro of the DJ song before her set, lands her mark on its last
    downbeat, and walks back after her last song (in the next changeover's first bars); she is hidden otherwise;
  - each act's dancers are their own actors (SV_Dancer_<Act>_NN);
  - the last pass keys what runs all night: the band and DJ (the band stands down while the DJ plays a changeover),
    the pyro, the lighting script, every act's LED reels, and the IMAG camera following whoever is on.
One audio track carries every song, so a render of the sequence is the whole show with no dead air.

Before the first run, place both performer actors (place_performer.py, once per artist): build_show needs an actor
labelled with each act's name. Other build_show options pass through (e.g. --no-realism).
"""
import argparse
import json
import os
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
os.environ["SV_BUILD_SHOW_IMPORT"] = "1"
import build_show  # noqa: E402


def rp(p):
    return p if os.path.isabs(p) else os.path.join(REPO, p)


def main():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--concert", default="content/show/obsidian_live.setlist.json")
    ap.add_argument("--level", required=True)
    ap.add_argument("--kit", default="content/stages/stadium/stadium_horizon.json")
    ap.add_argument("--walk-on", default="content/venues/stadium_main/circulation.json")
    ap.add_argument("--band", default="unreal/SourceArt/Band")
    a, rest = ap.parse_known_args(argv)
    concert = rp(a.concert)
    sl = json.load(open(concert))
    order = []
    for s in sl["songs"]:
        if s.get("act") and s["act"] not in order:
            order.append(s["act"])
    reels = [rp(x["ledReels"]) for x in sl["acts"].values() if x.get("ledReels") and os.path.isfile(rp(x["ledReels"]))]
    sfx = next((rp(x["sfx"]) for x in sl["acts"].values() if x.get("sfx")), None)
    build_show.CONCERT["imag"] = []
    for i, act in enumerate(order):
        x = sl["acts"][act]
        last = i == len(order) - 1
        args = ["--setlist", concert, "--kit", rp(a.kit), "--level", a.level, "--name", act, "--act", act,
                "--anims", rp(x["anims"]), "--walk-on", rp(a.walk_on)]
        if x.get("dancerDir"):
            args += ["--dancer-dir", rp(x["dancerDir"])]
        elif x.get("dancerAnims"):
            args += ["--dancer-anims", rp(x["dancerAnims"])]
        if i:
            args.append("--append")
        if last:
            args += ["--band", rp(a.band)] if os.path.isdir(rp(a.band)) else []
            args += ["--led-reels", ",".join(reels)] if reels else []
            args += ["--sfx", sfx] if sfx else []
        else:
            args.append("--no-extras")
        build_show.log(f"concert: pass {i + 1} of {len(order)}, {x.get('artist', act)}")
        sys.argv = [build_show.__file__] + args + rest
        build_show.main()
    build_show.log(f"concert built: {sl['name']}, acts {', '.join(order)}. Press Play to watch the whole night.")


if __name__ == "__main__":
    main()
