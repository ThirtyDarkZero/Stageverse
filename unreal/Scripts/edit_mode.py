"""Light mode for working in the editor on a slow machine, and the switch back to full quality.

    light   the editor draws at half resolution with the expensive effects off (soft shadows, haze, reflections,
            contact shading, blur), and the small lights and the crowd far from the camera are not drawn
    full    everything as built: use it for the show, and ALWAYS for a video render

The switch is a block of settings in the project's Config/DefaultEngine.ini that Unreal reads when it starts, so
close the editor first. Nothing in the level is hidden or deleted, and "full" removes the block again.

Two ways to run it:
  1. Plain Python, instant (no Unreal needed):
         python3 unreal/Scripts/edit_mode.py --mode light      (or full, or status)
         add --project "<folder with the .uproject>" if it is not ~/Documents/Unreal Projects/MyProject2
  2. Inside Unreal (Editor CLOSED), once after the venue is built or rebuilt:
         UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/edit_mode.py
             --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout --mode light"
     This also gives the venue's small lights and the crowd a draw distance (1.5 km: far beyond anything in the
     stadium, so full quality does not change), which is what lets light mode drop the far ones.

A video render reads the same settings: render_video.sh runs this with --mode full before it renders and puts
light mode back afterwards.
"""
import argparse
import os
import re
import shlex
import sys

try:
    import unreal
except ImportError:          # plain Python: only the settings switch
    unreal = None

SECTION = "SystemSettings"
BEGIN = "; >>> StageVerse light mode (unreal/Scripts/edit_mode.py --mode full removes this block)"
END = "; <<< StageVerse light mode"
# what light mode sets. Full mode removes exactly these lines, whether or not the marker comments survived.
LIGHT = [
    # the editor's picture: half resolution, scaled up (0 = a fixed percentage, not "fit the display")
    ("r.Editor.Viewport.ScreenPercentageMode.RealTime", "0"),
    ("r.Editor.Viewport.ScreenPercentage", "50"),
    ("r.AntiAliasingMethod", "2"),
    # shadows: one small, short-range set
    ("r.ShadowQuality", "1"),
    ("r.Shadow.MaxResolution", "512"),
    ("r.Shadow.CSM.MaxCascades", "1"),
    ("r.Shadow.DistanceScale", "0.4"),
    ("r.Shadow.RadiusThreshold", "0.06"),
    ("r.DistanceFieldShadowing", "0"),
    ("r.DistanceFieldAO", "0"),
    # effects off: haze volume, reflections, contact shading, blur, lens extras
    ("r.VolumetricFog", "0"),
    ("r.SSR.Quality", "0"),
    ("r.AmbientOcclusionLevels", "0"),
    ("r.MotionBlurQuality", "0"),
    ("r.DepthOfFieldQuality", "0"),
    ("r.LensFlareQuality", "0"),
    ("r.SceneColorFringeQuality", "0"),
    ("r.BloomQuality", "2"),
    ("r.RefractionQuality", "0"),
    ("r.SSS.Quality", "0"),
    ("r.TranslucencyVolumeBlur", "0"),
    ("r.TranslucencyLightingVolumeDim", "24"),
    ("r.MaxAnisotropy", "2"),
    # far things: lights and crowds that have a draw distance (1.5 km) are dropped beyond 60 m and 120 m
    ("r.LightMaxDrawDistanceScale", "0.04"),
    ("r.ViewDistanceScale", "0.08"),
    # the packaged app reads this block too: on an older Mac GPU (a 2013 Mac Pro's FirePro D500) the full look never
    # finishes a frame. Plain lighting and screen-space reflections instead of Lumen, ordinary shadow maps instead of
    # virtual ones, and the game drawn at half resolution.
    ("r.DynamicGlobalIlluminationMethod", "0"),
    ("r.ReflectionMethod", "2"),
    ("r.Shadow.Virtual.Enable", "0"),
    ("r.ScreenPercentage", "50"),
]
DRAW_CM = 150000.0           # the draw distance given to small lights and crowds: far beyond the stadium, so it
                             # changes nothing in full mode even with the editor's view distance set to low
LIGHT_FOLDER = "Venue/"      # lights the venue build scripts place (suites, concourse, stairs, stores, showrooms)
CROWD_LABELS = ("Prod_Crowd",)
CROWD_FOLDERS = ("Venue/Concourse/People",)


def say(m):
    if unreal:
        unreal.log(f"[StageVerse] edit mode: {m}")
    else:
        print(f"[StageVerse] edit mode: {m}")


def warn(m):
    if unreal:
        unreal.log_warning(f"[StageVerse] edit mode: {m}")
    else:
        print(f"[StageVerse] edit mode: WARNING {m}")


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("light", "full", "status"), default="status")
    ap.add_argument("--project", default="", help="the folder that holds the .uproject (plain Python only)")
    ap.add_argument("--level", default="", help="inside Unreal: the level whose lights and crowds get a draw distance")
    return ap.parse_args(argv)


# ---------------- the settings block ----------------
def ini_path(project):
    if unreal:
        cfg = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_config_dir())
        return os.path.join(cfg, "DefaultEngine.ini")
    project = os.path.expanduser(project or "~/Documents/Unreal Projects/MyProject2")
    if project.endswith(".uproject"):
        project = os.path.dirname(project)
    if not os.path.isdir(project) or not any(f.endswith(".uproject") for f in os.listdir(project)):
        raise SystemExit(f"no .uproject in {project}: pass --project \"<folder with the .uproject>\"")
    return os.path.join(project, "Config", "DefaultEngine.ini")


def key_of(line):
    m = re.match(r"\s*([A-Za-z0-9_.]+)\s*=\s*(.*?)\s*$", line)
    return (m.group(1), m.group(2)) if m else (None, None)


def strip_block(lines):
    """The file's lines without light mode. Between the marker comments everything goes. If the editor rewrote the
    file and dropped the comments, every line of [SystemSettings] that is one of LIGHT's settings with LIGHT's value."""
    mine = dict(LIGHT)
    marked = any(ln.strip() == BEGIN for ln in lines) and any(ln.strip() == END for ln in lines)
    out, section, inside = [], None, False
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1]
        if s == BEGIN:
            inside = True
            continue
        if s == END:
            inside = False
            continue
        k, v = key_of(ln)
        if marked and inside and k is not None:
            continue
        if not marked and section == SECTION and k in mine and v == mine[k]:
            continue
        out.append(ln)
    # a [SystemSettings] that light mode added at the end of the file and that is empty again
    while out and not out[-1].strip():
        out.pop()
    if out and out[-1].strip() == f"[{SECTION}]":
        out.pop()
        while out and not out[-1].strip():
            out.pop()
    return out


def add_block(lines):
    block = [BEGIN] + [f"{k}={v}" for k, v in LIGHT] + [END]
    for i, ln in enumerate(lines):
        if ln.strip() == f"[{SECTION}]":
            # after the section's own lines, before the next section
            j = i + 1
            while j < len(lines) and not lines[j].strip().startswith("["):
                j += 1
            while j > i + 1 and not lines[j - 1].strip():
                j -= 1
            return lines[:j] + block + lines[j:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines + ([""] if lines else []) + [f"[{SECTION}]"] + block


def state(lines):
    mine = dict(LIGHT)
    section, n = None, 0
    for ln in lines:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1]
        k, v = key_of(ln)
        if section == SECTION and k in mine and v == mine[k]:
            n += 1
    return "full" if n == 0 else "light" if n == len(LIGHT) else f"partly light ({n} of {len(LIGHT)} settings)"


def switch(mode, project):
    ini = ini_path(project)
    text = open(ini, encoding="utf-8", errors="surrogateescape", newline="").read() if os.path.exists(ini) else ""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    before = state(lines)
    if mode == "status":
        # render_video.sh looks for the text "edit mode: light " in this line: keep the wording
        say(f"{before}  ({ini})")
        return before
    new = strip_block(lines)
    if mode == "light":
        new = add_block(new)
    after = state(new)
    if new != lines:
        os.makedirs(os.path.dirname(ini), exist_ok=True)
        if os.path.exists(ini) and not os.path.exists(ini + ".before_light_mode"):
            open(ini + ".before_light_mode", "w", encoding="utf-8", errors="surrogateescape", newline="").write(text)
        open(ini, "w", encoding="utf-8", errors="surrogateescape", newline="").write(nl.join(new) + nl if new else "")
    if after == "light":
        say(f"LIGHT (was {before}). The editor now runs at half resolution with shadows, haze, reflections and far "
            f"lights and crowd cut back. Switch to full before a show or a video render.")
    else:
        say(f"FULL (was {before}). Everything is drawn as built.")
    say(f"settings file: {ini}. Takes effect the next time the editor starts.")
    return after


# ---------------- draw distances (inside Unreal) ----------------
def setp(o, k, v):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        warn(f"could not set {k} on {o.get_name()}: {exc}")
        return False


def draw_distances(level):
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(level):
        raise RuntimeError(f"could not load {level}")
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    n_l = n_c = 0
    for a in sub.get_all_level_actors():
        folder, label = str(a.get_folder_path()), a.get_actor_label()
        if isinstance(a, (unreal.PointLight, unreal.SpotLight, unreal.RectLight)) and folder.startswith(LIGHT_FOLDER):
            for c in a.get_components_by_class(unreal.LightComponent):
                try:
                    have = float(c.get_editor_property("max_draw_distance"))
                except Exception:
                    have = -1.0
                if have == 0.0 and setp(c, "max_draw_distance", DRAW_CM):
                    setp(c, "max_distance_fade_range", 1500.0)
                    n_l += 1
        if label.startswith(CROWD_LABELS) or folder.startswith(CROWD_FOLDERS):
            for c in a.get_components_by_class(unreal.InstancedStaticMeshComponent):
                try:
                    have = float(c.get_editor_property("instance_end_cull_distance"))
                except Exception:
                    have = -1.0
                if have == 0.0:
                    try:
                        c.set_cull_distances(0, int(DRAW_CM))
                        n_c += 1
                    except Exception as exc:
                        warn(f"{label}: draw distance not set ({exc})")
    if n_l or n_c:
        les.save_current_level()
    say(f"draw distance of {DRAW_CM / 100:.0f} m given to {n_l} venue lights and {n_c} crowd groups "
        f"(already set ones left alone). Full mode draws all of them; light mode drops the far ones.")


def main():
    a = args()
    if unreal and a.level and a.mode != "status":
        try:
            switch(a.mode, a.project)
        finally:
            draw_distances(a.level)
    else:
        switch(a.mode, a.project)


main()
