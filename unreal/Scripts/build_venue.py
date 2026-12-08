"""The whole venue in one go (UE 5.3): every build step for a stadium, in the right order, in one Unreal session.

Each step is one of the build scripts next to this file, run exactly as it runs on its own; this only saves starting
Unreal once per step and keeps the order in one place. A step that fails stops the run, and the report at the end
lists what ran and every warning, so nothing has to be read out of a long log.

    UnrealEditor-Cmd <project> -run=pythonscript -script="<repo>/unreal/Scripts/build_venue.py
        --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
    add  --steps suites,circulation,walkable   to run only some steps (always in the order below)
         --from circulation                    to start at a step and run the rest
         --start backstage                     to begin Play in the artist's dressing room (default: on the floor)

Steps:
  suites       suite levels and the bowl cut for them                    build_suites.py
  obsidian     the naming sponsor's showrooms and stadium branding       build_obsidian.py
  merch        concourse stores                                          build_merch.py
  concourse    stands, bars, murals, lights, fans                        build_concourse.py
  circulation  stair towers, elevators, tunnels, signs, backstage        build_circulation.py
  production   the show on the floor: front of house, barricade, chairs,  build_production.py
               the steel, PA and deck dressing, the plaza outside (gates,   --steps floor,steel,exterior,crowd,led
               vendors, tour trucks), the crowd, the screens
               (not in the default run: ask for it, then walkable and look after it;
               --production floor,steel,exterior,led picks its parts, e.g. to leave the crowd for a run of its own)
  walkable     solid floors and seats, aisle stairs, the player          make_walkable.py
  led          the bowl's ribbon boards, sky board and stage screens      build_production.py --steps led
  look         surface detail on every finish, lens, a quality read-out  build_look.py
"""
import argparse
import os
import runpy
import shlex
import sys
import time

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
# (step, script, extra arguments); the player start ends up where the last step that sets one puts it
STEPS = [("suites", "build_suites.py", []),
         ("obsidian", "build_obsidian.py", []),
         ("merch", "build_merch.py", ["--start", "keep"]),
         ("concourse", "build_concourse.py", []),
         ("circulation", "build_circulation.py", []),
         ("production", "build_production.py", ["--kit", "{kit}", "--steps", "{production}"]),
         ("walkable", "make_walkable.py", ["--kit", "{kit}", "--start", "{start}"]),
         ("led", "build_production.py", ["--kit", "{kit}", "--steps", "led"]),
         ("look", "build_look.py", [])]
DEFAULT = ("suites", "obsidian", "concourse", "circulation", "walkable", "look")


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True)
    ap.add_argument("--kit", default=os.path.join(HERE, "..", "..", "content", "stages", "stadium", "stadium_horizon.json"),
                    help="the stage kit make_walkable.py needs (default: the stadium's Horizon stage)")
    ap.add_argument("--steps", default=",".join(DEFAULT), help="which steps: " + ", ".join(s[0] for s in STEPS))
    ap.add_argument("--from", dest="start", default="", help="start at this step and run every later one")
    ap.add_argument("--start", dest="play_start", choices=("floor", "backstage"), default="floor",
                    help="where Play begins: on the floor, or in the artist's dressing room backstage")
    ap.add_argument("--production", default="floor,steel,exterior,crowd,led",
                    help="which parts of the show the production step builds (build_production.py --steps)")
    ap.add_argument("--keep-startup-map", action="store_true",
                    help="leave the map the editor opens on as it is (default: the editor opens on this level)")
    return ap.parse_args(argv)


def open_on(level):
    """The editor opens on this level from now on. Rob's project opened on a template map (EditorStartupMap), so a
    fresh build looked like nothing had changed until the stadium level was opened by hand."""
    import re
    try:
        ini = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_config_dir()), "DefaultEngine.ini")
        text = open(ini).read() if os.path.exists(ini) else ""
        m = re.search(r"^EditorStartupMap\s*=\s*(\S*)\s*$", text, re.M)
        want = f"{level}.{level.rsplit('/', 1)[-1]}"
        if m and m.group(1) in (level, want):
            return
        if m:
            text = text[:m.start()] + f"EditorStartupMap={want}" + text[m.end():]
        elif re.search(r"^\[/Script/EngineSettings\.GameMapsSettings\]\s*$", text, re.M):
            text = re.sub(r"^\[/Script/EngineSettings\.GameMapsSettings\]\s*$",
                          f"[/Script/EngineSettings.GameMapsSettings]\nEditorStartupMap={want}", text, 1, re.M)
        else:
            text = text.rstrip() + f"\n\n[/Script/EngineSettings.GameMapsSettings]\nEditorStartupMap={want}\n"
        open(ini, "w").write(text)
        unreal.log(f"[StageVerse] the editor now opens on {level}" + (f" (it opened on {m.group(1)})" if m else ""))
    except Exception as exc:
        unreal.log_warning(f"[StageVerse] could not set the map the editor opens on ({exc}): open {level} from the "
                           "Content Browser")


def main():
    a = args()
    names = [s[0] for s in STEPS]
    want = [s.strip() for s in a.steps.split(",") if s.strip()]
    if a.start:
        if a.start not in names:
            raise RuntimeError(f"no step called {a.start}: {', '.join(names)}")
        want = [n for n in names[names.index(a.start):] if n in DEFAULT or n == a.start]
    unknown = [w for w in want if w not in names]
    if unknown:
        raise RuntimeError(f"no step called {', '.join(unknown)}: {', '.join(names)}")
    a.kit = os.path.abspath(a.kit)
    if {"walkable", "led", "production"} & set(want) and not os.path.exists(a.kit):
        raise RuntimeError(f"the production, walkable and led steps need --kit: {a.kit} not found")

    warnings = []
    real_log, real_warn, real_err = unreal.log, unreal.log_warning, unreal.log_error

    def keep(kind, fn):
        def f(m):
            warnings.append((step_now[0], kind, str(m)))
            fn(m)
        return f

    step_now = [""]
    unreal.log, unreal.log_warning, unreal.log_error = keep("note", real_log), keep("warning", real_warn), keep("error", real_err)
    ran, failed = [], None
    argv0 = list(sys.argv)
    try:
        for name, script, extra in STEPS:
            if name not in want:
                continue
            step_now[0] = name
            line = ["--level", a.level] + [x.format(kit=a.kit, start=a.play_start, production=a.production) for x in extra]
            sys.argv = [script, " ".join(shlex.quote(x) for x in line)]
            t0 = time.time()
            unreal.log(f"[StageVerse] ===== {name}: {script} =====")
            try:
                runpy.run_path(os.path.join(HERE, script), run_name="__main__")
            except SystemExit as exc:
                if exc.code not in (None, 0):
                    failed = (name, f"stopped with {exc.code}")
            except Exception as exc:
                failed = (name, f"{type(exc).__name__}: {exc}")
            if failed:
                break
            ran.append((name, time.time() - t0))
        if not failed and not a.keep_startup_map:
            step_now[0] = ran[-1][0] if ran else ""
            open_on(a.level)
    finally:
        sys.argv = argv0
        unreal.log, unreal.log_warning, unreal.log_error = real_log, real_warn, real_err

    # the report says what each step did (its own lines), not only that it ran: a step can finish without a warning
    # and still have found nothing to work on
    unreal.log("[StageVerse] ===== venue build report =====")
    for name, dt in ran:
        unreal.log(f"[StageVerse] done    {name} ({dt:.0f} s)")
        for step, k, m in warnings:
            if k == "note" and step == name and "[StageVerse]" in m and "=====" not in m:
                unreal.log(f"[StageVerse]   {name}: {m.replace('[StageVerse] ', '')}")
    for kind in ("warning", "error"):
        for step, k, m in warnings:
            if k == kind:
                unreal.log(f"[StageVerse] {kind} in {step}: {m.replace('[StageVerse] ', '')}")
    if failed:
        left = [n for n in names if n in want and n not in [r[0] for r in ran] and n != failed[0]]
        unreal.log_error(f"[StageVerse] FAILED  {failed[0]}: {failed[1]}" + (f" (not run: {', '.join(left)})" if left else ""))
        raise RuntimeError(f"venue build stopped at {failed[0]}: {failed[1]}")
    unreal.log(f"[StageVerse] venue built: {len(ran)} step(s), {sum(1 for w in warnings if w[1] == 'warning')} warning(s). Press Play.")


main()
