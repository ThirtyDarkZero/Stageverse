"""List every character (SkeletalMeshActor) on or near the stage decks, with its label, mesh and position, so a figure
standing in the wrong place in a render can be named. Also lists the B-stage lift actor and any material on an LED
surface that is not one of the production LED materials.

    UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/tools/list_stage_actors.py --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
"""
import argparse
import shlex
import sys

import unreal


def log(m):
    unreal.log(f"[StageVerse] {m}")


argv = sys.argv[1:]
if len(argv) == 1 and " " in argv[0]:
    argv = shlex.split(argv[0])
ap = argparse.ArgumentParser()
ap.add_argument("--level", required=True)
a = ap.parse_args(argv)
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(a.level)
acts = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
n = 0
for x in acts:
    loc = x.get_actor_location()
    kx, ky, kz = loc.x / 100.0, -loc.y / 100.0, loc.z / 100.0
    if isinstance(x, unreal.SkeletalMeshActor) and -75 < kx < 20 and abs(ky) < 35 and kz > -5:
        c = x.get_editor_property("skeletal_mesh_component")
        try:
            mesh = c.get_skeletal_mesh_asset()
        except Exception:
            mesh = c.get_editor_property("skeletal_mesh")
        log(f"character on stage: {x.get_actor_label()} folder={x.get_folder_path()} mesh={mesh.get_name() if mesh else None} "
            f"at kit ({kx:.1f}, {ky:.1f}, {kz:.1f})")
        n += 1
    if "lift" in x.get_actor_label().lower():
        log(f"lift actor: {x.get_actor_label()} at kit ({kx:.1f}, {ky:.1f}, {kz:.1f})")
    if isinstance(x, unreal.StaticMeshActor) and "led" in x.get_actor_label().lower():
        c = x.static_mesh_component
        for i in range(c.get_num_materials()):
            m = c.get_material(i)
            nm = m.get_path_name() if m else "None"
            if "Prod_LED" not in nm:
                log(f"LED surface {x.get_actor_label()} slot {i}: {nm}")
log(f"{n} characters on or near the stage")
