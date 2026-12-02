"""Make the stadium solid and walkable: you move through it like a fan in the real building, not a ghost (UE 5.3).

Run headless with the Unreal Editor CLOSED, after the production steps:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/make_walkable.py
      --kit <repo>/content/stages/stadium/stadium_horizon.json --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

What it does:
  - Collision on everything you could bump into: the bowl, its structure and glass, the ground and landscape, the
    stage, steel, PA, floor hardware (barricade, FOH, risers, chairs) use their own shape as collision; every bowl
    seat gets a seat-sized box. Light beams, fog, the crowd, the roof and things out of reach stay non-solid.
  - A walking player: the level plays with the First Person template's game mode (gravity, WASD + mouse, jump,
    climbs stairs and the bowl's treads). If the template is not in the project it falls back to Unreal's
    built-in flying pawn, which is still solid.
  - A player start on the floor, in the perimeter aisle behind the last row of floor chairs, facing the stage.
Note: the editor viewport camera always flies through walls; press Play to walk.
Safe to re-run.
"""
import argparse
import json
import os
import shlex
import sys

import unreal

EAL = unreal.EditorAssetLibrary
# label prefixes and mesh-name words that must never be solid
SOFT_LABELS = ("Prod_Crowd", "Prod_Lights_", "Prod_AisleLights", "Prod_HouseLight", "Light_", "Prod_IMAG_Camera",
               "Prod_LowFog", "Prod_Haze")
SOFT_MESH_WORDS = ("Beam", "Cone", "LowFog", "Fog", "Haze", "Laser", "Glow", "Crowd", "Fx_", "Aisle")
# venue parts out of reach (the roof, the centre-hung board) or flat decals: no collision, nothing to cook
OUT_OF_REACH = ("SM_Stadium_Main_Canopy", "SM_Stadium_Main_CenterBoard", "SM_Stadium_Main_FieldMarkings",
                "SM_Stadium_Main_Seats")
GAME_MODES = ("BP_FirstPersonGameMode", "BP_ThirdPersonGameMode")


def log(m):
    unreal.log(f"[StageVerse] {m}")


def warn(m):
    unreal.log_warning(f"[StageVerse] {m}")


def setp(o, k, v):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        warn(f"could not set {k} on {o.get_name()}: {exc}")
        return False


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", required=True)
    ap.add_argument("--level", required=True)
    return ap.parse_args(argv)


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def smt():
    return unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)


def complex_as_simple(mesh, done):
    """The mesh's own triangles are its collision (exact for stairs, treads, rails, glass)."""
    key = mesh.get_path_name()
    if key in done:
        return done[key]
    ok = False
    try:
        bs = mesh.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            mesh.set_editor_property("body_setup", bs)
            EAL.save_loaded_asset(mesh)
            ok = True
    except Exception as exc:
        warn(f"{mesh.get_name()}: complex collision not set ({exc}); adding a box instead")
    if not ok:
        try:
            smt().add_simple_collisions(mesh, unreal.ScriptCollisionShapeType.BOX)
            EAL.save_loaded_asset(mesh)
            ok = True
        except Exception as exc:
            warn(f"{mesh.get_name()}: no collision ({exc})")
    done[key] = ok
    return ok


def seat_box(mesh, done):
    """Seats: one box each (128k of them: exact triangles would be far too heavy for physics)."""
    key = mesh.get_path_name()
    if key in done:
        return done[key]
    try:
        smt().remove_collisions(mesh)
    except Exception:
        pass
    try:
        smt().add_simple_collisions(mesh, unreal.ScriptCollisionShapeType.BOX)
        bs = mesh.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AS_COMPLEX)
        EAL.save_loaded_asset(mesh)
        done[key] = True
    except Exception as exc:
        warn(f"seat {mesh.get_name()}: no box ({exc})")
        done[key] = False
    return done[key]


def solid(comp):
    try:
        comp.set_collision_profile_name("BlockAll")
        comp.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
        return True
    except Exception as exc:
        warn(f"{comp.get_name()}: {exc}")
        return False


def soft(comp):
    try:
        comp.set_collision_profile_name("NoCollision")
    except Exception:
        pass


def collision():
    done, n_solid, n_soft, seats = {}, 0, 0, 0
    for a in sub().get_all_level_actors():
        lab = a.get_actor_label()
        comps = a.get_components_by_class(unreal.StaticMeshComponent)
        if not comps:
            continue
        if lab.startswith(SOFT_LABELS):
            for c in comps:
                soft(c)
            n_soft += len(comps)
            continue
        hidden = a.is_hidden_ed() if hasattr(a, "is_hidden_ed") else False
        for c in comps:
            mesh = c.get_editor_property("static_mesh")
            if not mesh:
                continue
            if hidden or not c.get_editor_property("visible"):  # e.g. the original bowl build_suites.py replaced
                soft(c)
                n_soft += 1
                continue
            name = mesh.get_name()
            if any(w in name for w in SOFT_MESH_WORDS) or name.startswith(OUT_OF_REACH):
                soft(c)
                n_soft += 1
                continue
            if lab == "Prod_BowlSeats":
                if seat_box(mesh, done) and solid(c):
                    seats += c.get_instance_count() if hasattr(c, "get_instance_count") else 1
                continue
            if complex_as_simple(mesh, done) and solid(c):
                n_solid += 1
    log(f"collision: {n_solid} solid parts ({sum(1 for v in done.values() if v)} meshes), {seats:,} seats with a "
        f"box each, {n_soft} non-solid (beams, fog, crowd, roof)")


def game_mode():
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    found = {}
    for ad in reg.get_assets_by_path("/Game", recursive=True):
        n = str(ad.asset_name)
        if n in GAME_MODES:
            found[n] = str(ad.package_name)
    cls, how = None, None
    for n in GAME_MODES:
        if n in found:
            cls = EAL.load_blueprint_class(found[n])
            if cls:
                how = f"{n} ({found[n]}): walk with WASD and the mouse, jump with Space"
                break
    if not cls:
        cls = unreal.GameModeBase.static_class()
        how = ("Unreal's built-in pawn (flies, but solid). Add the First Person template content to walk with "
               "gravity, then run this again")
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    ws = world.get_world_settings()
    setp(ws, "default_game_mode", cls)
    log(f"player: {how}")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    collision()
    game_mode()
    place_start(a.kit)
    les.save_current_level()
    log("walkable: press Play to walk the building (the editor camera itself always flies through walls)")


def place_start(kit_path):
    """On the floor, in the perimeter aisle behind the last row of floor chairs, facing the stage (-X)."""
    plan = json.load(open(os.path.splitext(kit_path)[0] + ".floor.json"))
    x_m = max(c[0] for c in plan["chairs"]) + plan["standards"]["perimeter_aisle_m"] * 0.6
    floor = next((x for x in sub().get_all_level_actors() if x.get_actor_label() == "Floor_ConcreteSubfloor"), None)
    z = 0.0
    if floor:
        o, e = floor.get_actor_bounds(False)
        z = o.z + e.z
    for x in sub().get_all_level_actors():
        if isinstance(x, unreal.PlayerStart):
            sub().destroy_actor(x)
    ps = sub().spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(x_m * 100.0, 0.0, z + 110.0),
                                      unreal.Rotator(0.0, 0.0, 180.0))
    ps.set_actor_label("SV_PlayerStart_Floor")
    log(f"player start: floor, {x_m:.0f} m from the field centre, behind the last floor row, facing the stage")


main()
