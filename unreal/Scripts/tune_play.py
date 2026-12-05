"""Playability pass (UE 5.3): the camera, the mouse and enough house light to see the whole building.

Run headless with the Unreal Editor CLOSED, any time after make_walkable.py:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/tune_play.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

  - Camera (BP_SV_Fan): high over the right shoulder so you see the stadium around you, eased like a person turning
    their head; it pulls in at walls instead of passing through them.
  - Mouse: look speed at a human pace (--look-speed, 1 = the template's speed).
  - House fill: a second, dimmer set of floods on the house-light positions that the show never touches, so the bowl
    stays readable during the show (a "house half" look) while the show still takes its own house lights out and
    the beams, LEDs and lasers stay the brightest things in the building (--house-fill, share of the house lights).
  - Sky light lifted (--sky) so the corners, concourses and roof read.
Every number is a knob; run it again with other values to tune by eye. Safe to re-run.
"""
import argparse
import os
import shlex
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sv_player  # noqa: E402

FILL = "SV_HouseFill_"
FOLDER = "Show/Look/HouseFill"


def log(m):
    unreal.log(f"[StageVerse] {m}")


def warn(m):
    unreal.log_warning(f"[StageVerse] {m}")


class H:
    log = staticmethod(lambda m: log(m))
    warn = staticmethod(lambda m: warn(m))


def setp(o, k, v):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        warn(f"could not set {k}: {exc}")
        return False


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True)
    ap.add_argument("--look-speed", type=float, default=sv_player.CAMERA["look_speed"])
    ap.add_argument("--arm", type=float, default=sv_player.CAMERA["arm_cm"], help="camera distance behind you, cm")
    ap.add_argument("--height", type=float, default=sv_player.CAMERA["height_cm"], help="camera height over the shoulder, cm")
    ap.add_argument("--controls", choices=("follow", "classic"), default=sv_player.CONTROLS["scheme"],
                    help="follow: the camera stays behind the fan and A/D turn; classic: keys run in any direction")
    ap.add_argument("--turn", type=float, default=sv_player.CONTROLS["turn_deg_s"], help="A/D turning, degrees a second")
    ap.add_argument("--run", type=float, default=sv_player.CONTROLS["run_cm_s"], help="running speed, cm a second")
    ap.add_argument("--house-fill", type=float, default=0.3, help="share of the house lights left on during the show")
    ap.add_argument("--sky", type=float, default=0.6, help="sky light intensity (the night look had 0.2)")
    return ap.parse_args(argv)


def house_fill(share):
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    acts = sub.get_all_level_actors()
    for a in list(acts):
        if a.get_actor_label().startswith(FILL):
            sub.destroy_actor(a)
    if share <= 0:
        log("house fill: off")
        return
    n, total = 0, 0.0
    for a in sub.get_all_level_actors():
        lab = a.get_actor_label()
        if not (lab.startswith("Prod_HouseLight_") and isinstance(a, unreal.SpotLight)):
            continue
        src = a.get_editor_property("spot_light_component")
        f = sub.spawn_actor_from_class(unreal.SpotLight, a.get_actor_location(), a.get_actor_rotation())
        f.set_actor_label(FILL + lab[len("Prod_HouseLight_"):])
        f.set_folder_path(FOLDER)
        c = f.get_editor_property("spot_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        cd = float(src.get_editor_property("intensity")) * share
        cone = min(80.0, float(src.get_editor_property("outer_cone_angle")) * 1.2)
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", cd),
                     ("light_color", src.get_editor_property("light_color")),
                     ("outer_cone_angle", cone), ("inner_cone_angle", cone * 0.3),
                     ("attenuation_radius", float(src.get_editor_property("attenuation_radius"))),
                     ("volumetric_scattering_intensity", 0.0), ("cast_shadows", False)):
            setp(c, k, v)
        n += 1
        total += cd
    if n:
        log(f"house fill: {n} floods at {share:.0%} of the house lights, on through the show (the show's own house "
            f"lights still go out and come back)")
    else:
        warn("house fill: no Prod_HouseLight_ floods in the level (run build_production.py --steps lights first)")


def sky(intensity):
    n = 0
    for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
        if isinstance(a, unreal.SkyLight):
            c = a.get_editor_property("light_component")
            setp(c, "intensity", intensity)
            try:
                c.recapture_sky()
            except Exception:
                pass
            n += 1
    log(f"sky light: {intensity:g}" if n else "sky light: none in the level")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    bp_path = f"{sv_player.DEST}/BP_SV_Fan"
    bp = unreal.EditorAssetLibrary.load_asset(bp_path) if unreal.EditorAssetLibrary.does_asset_exist(bp_path) else None
    if bp:
        sv_player.camera(bp, H, {"arm_cm": a.arm, "height_cm": a.height})
        sv_player.steering(bp, H, {"scheme": a.controls, "turn_deg_s": a.turn, "run_cm_s": a.run})
    else:
        warn(f"{bp_path} not found: run make_walkable.py first (camera not changed)")
    sv_player.look_speed(H, a.look_speed)
    house_fill(a.house_fill)
    sky(a.sky)
    les.save_current_level()
    log("playability tuned: press Play")


main()
