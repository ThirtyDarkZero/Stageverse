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
  - Real concrete in the bowl (sv_walk.py): a tread under every seat, aisle stairs between the sections, and stair
    flights from the front rows down to the floor and from the top rows back to the concourse behind each tier.
  - No way to fall out of the building: an invisible, solid part (Walk/SM_Walk_Guards.fbx, written offline by
    pipeline/venues/walk_check.py --guards) stands along every edge a player could walk off into a place with no
    way back, and lies under the floor finishes that had nothing solid beneath them.
  - The player is one of the fans (sv_player.py): a scanned person from the crowd, third-person camera, walk/run/jump,
    when the Third Person template content is in the project (else the First Person template's walker).
Engine assets (/Engine/...) are never edited; an earlier version set complex collision on the engine's Cube and
Cylinder, and this puts them back.
Note: the editor viewport camera always flies through walls; press Play to walk.
Safe to re-run.
"""
import argparse
import json
import os
import shlex
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sv_player  # noqa: E402
import sv_walk  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
EAL = unreal.EditorAssetLibrary
# label prefixes and mesh-name words that must never be solid
SOFT_LABELS = ("Circ_Signs", "Prod_Crowd", "Prod_Lights_", "Prod_AisleLights", "Prod_HouseLight", "Light_", "Prod_IMAG_Camera",
               "Prod_LowFog", "Prod_Haze")
SOFT_MESH_WORDS = ("Beam", "Cone", "LowFog", "Fog", "Haze", "Laser", "Glow", "Crowd", "Fx_", "Aisle")
# venue parts out of reach (the roof, the centre-hung board) or flat decals: no collision, nothing to cook
OUT_OF_REACH = ("SM_Stadium_Main_Canopy", "SM_Stadium_Main_CenterBoard", "SM_Stadium_Main_FieldMarkings",
                "SM_Stadium_Main_Seats")
GAME_MODES = ("BP_FirstPersonGameMode", "BP_ThirdPersonGameMode")
GUARD_LABEL = "Walk_Guards"
GUARD_FBX = os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/Walk/SM_Walk_Guards.fbx")
GUARD_DEST = "/Game/Venues/Stadium_Main/Walk"
VENUE_PARTS = ("SM_Stadium_Main_Seats", "SM_Stadium_Main_Bowl", "SM_Stadium_Main_BowlFrame")
ENGINE_SHAPES = ("/Engine/BasicShapes/Cube", "/Engine/BasicShapes/Cylinder")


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
    ap.add_argument("--fan", default=sv_player.FANS[0], help="which scanned fan the player wears: " + ", ".join(sv_player.FANS))
    ap.add_argument("--start", choices=("floor", "backstage"), default="floor",
                    help="where Play begins: on the floor behind the last row, or in the artist's dressing room")
    return ap.parse_args(argv)


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def smt():
    # In the UE 5.3 commandlet get_editor_subsystem(StaticMeshEditorSubsystem) returns None instead of raising,
    # so fall back to the older EditorStaticMeshLibrary (same functions) on None too.
    try:
        s = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    except Exception:
        s = None
    return s or unreal.EditorStaticMeshLibrary


class Helpers:
    log = staticmethod(lambda m: log(m))
    warn = staticmethod(lambda m: warn(m))


def add_instanced_component(actor, name):
    """A Hierarchical Instanced Static Mesh component added to a placed actor (like +Add in the Details panel)."""
    try:
        sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        root = sds.k2_gather_subobject_data_for_instance(actor)[0]
        params = unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.HierarchicalInstancedStaticMeshComponent,
                                              blueprint_context=None)
        handle, fail = sds.add_new_subobject(params)
        try:
            sds.rename_subobject(handle, unreal.Text(name))
        except Exception:
            pass
        comp = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(handle))
        if comp:
            return comp
        warn(f"add component: {fail}")
    except Exception as exc:
        warn(f"subobject subsystem: {exc}")
    return actor.add_component_by_class(unreal.HierarchicalInstancedStaticMeshComponent, False, unreal.Transform(), False)


def restore_engine_shapes():
    """Put the engine's Cube and Cylinder back to their default collision (an earlier version of this script set
    complex-as-simple on them, which reaches every project on this Unreal install)."""
    for p in ENGINE_SHAPES:
        m = EAL.load_asset(p)
        bs = m.get_editor_property("body_setup") if m else None
        if bs and bs.get_editor_property("collision_trace_flag") != unreal.CollisionTraceFlag.CTF_USE_DEFAULT:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_DEFAULT)
            EAL.save_loaded_asset(m)
            log(f"engine {p.rsplit('/', 1)[-1]}: collision back to the engine default")


def complex_as_simple(mesh, done):
    """The mesh's own triangles are its collision (exact for stairs, treads, rails, glass)."""
    key = mesh.get_path_name()
    if key in done:
        return done[key]
    if key.startswith("/Engine/"):  # never edit engine assets: their simple collision is used as it is
        done[key] = True
        return True
    ok = False
    try:
        bs = mesh.get_editor_property("body_setup")
        if bs:
            bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
            try:  # a thin slab or a wall seen from behind stops the player too
                bs.set_editor_property("double_sided_geometry", True)
            except Exception:
                pass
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


SEAT_SHELL_CM = 46.0


def slim_seat(mesh, bs):
    """The box around a seat takes in its armrest and floor standard, which stick out 12 cm to one side and leave the
    stepped aisles between sections too tight to walk. Make the box as wide as the seat's shell, centred on it."""
    try:
        geom = bs.get_editor_property("agg_geom")
        boxes = list(geom.get_editor_property("box_elems"))
        n = 0
        for bx in boxes:
            c = bx.get_editor_property("center")
            for ax, other in (("x", "y"), ("y", "x")):
                w = bx.get_editor_property(ax)
                if 56.0 < w < 72.0 and bx.get_editor_property(other) < 56.0:
                    bx.set_editor_property(ax, SEAT_SHELL_CM)
                    setattr(c, ax, 0.0)
                    bx.set_editor_property("center", c)
                    n += 1
                    break
        if n:
            geom.set_editor_property("box_elems", boxes)
            bs.set_editor_property("agg_geom", geom)
            log(f"seat {mesh.get_name()}: solid over its shell only ({SEAT_SHELL_CM:.0f} cm), so the aisles stay open")
        else:
            log(f"seat {mesh.get_name()}: box left as it is (not the shape of our seat)")
    except Exception as exc:
        warn(f"seat {mesh.get_name()}: box not slimmed ({exc})")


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
            slim_seat(mesh, bs)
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


def guards():
    """Place the invisible guard walls and floor fills (walk_check.py --guards wrote them): solid, never drawn."""
    for a in list(sub().get_all_level_actors()):
        if a.get_actor_label() == GUARD_LABEL:
            sub().destroy_actor(a)
    if not os.path.exists(GUARD_FBX):
        warn("no Walk/SM_Walk_Guards.fbx in the repo: open edges are not guarded")
        return
    anchor = None
    for want in VENUE_PARTS:
        for a in sub().get_all_level_actors():
            c = a.get_component_by_class(unreal.StaticMeshComponent)
            m = c.get_editor_property("static_mesh") if c else None
            if m and m.get_name() == want:
                anchor = a
                break
        if anchor:
            break
    if not anchor:
        warn("no stadium part found to line the guards up with: open edges are not guarded")
        return
    task = unreal.AssetImportTask()
    for k, v in (("filename", GUARD_FBX), ("destination_path", GUARD_DEST), ("destination_name", "SM_Walk_Guards"),
                 ("replace_existing", True), ("automated", True), ("save", True)):
        setp(task, k, v)
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", False), ("import_materials", False),
                 ("import_textures", False), ("import_animations", False), ("automated_import_should_detect_type", False)):
        setp(ui, k, v)
    setp(ui, "mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    sm = ui.get_editor_property("static_mesh_import_data")
    for k, v in (("combine_meshes", True), ("generate_lightmap_u_vs", False), ("auto_generate_collision", False),
                 ("remove_degenerates", False), ("build_nanite", False)):
        setp(sm, k, v)
    setp(task, "options", ui)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    mesh = EAL.load_asset(f"{GUARD_DEST}/SM_Walk_Guards")
    if not mesh:
        warn(f"import failed: {GUARD_FBX}: open edges are not guarded")
        return
    if not complex_as_simple(mesh, {}):
        return
    loc = anchor.get_actor_location()
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, loc, unreal.Rotator(0, 0, 0))
    a.set_actor_label(GUARD_LABEL)
    a.set_folder_path("Venue/Walk")
    c = a.static_mesh_component
    c.set_static_mesh(mesh)
    setp(c, "mobility", unreal.ComponentMobility.STATIC)
    for k, v in (("visible", False), ("cast_shadow", False), ("affect_distance_field_lighting", False),
                 ("visible_in_ray_tracing", False), ("affect_dynamic_indirect_lighting", False)):
        setp(c, k, v)
    solid(c)
    info = {}
    try:
        info = json.load(open(os.path.join(REPO, "content/venues/stadium_main/walk_guards.json")))
    except Exception:
        pass
    log(f"guards: {info.get('wall_m', 0):,.0f} m of invisible wall along open edges and {info.get('fill_m2', 0):,.0f} m2 "
        f"of solid floor under finishes that had none")


def collision():
    done, n_solid, n_soft, seats = {}, 0, 0, 0
    for a in sub().get_all_level_actors():
        lab = a.get_actor_label()
        if lab.startswith(sv_walk.LABEL):  # the bowl treads and stairs set their own collision
            continue
        if lab == GUARD_LABEL:             # not drawn, but solid: placed by guards()
            continue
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


def game_mode(cls=None):
    if cls:
        world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        setp(world.get_world_settings(), "default_game_mode", cls)
        log("player: BP_SV_FanGameMode: walk with WASD and the mouse, jump with Space, as one of the fans")
        return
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
    restore_engine_shapes()
    collision()
    guards()
    bowl_stairs(a.kit)
    game_mode(sv_player.build(Helpers, a.fan))
    place_start(a.kit, a.start)
    les.save_current_level()
    log("walkable: press Play to walk the building (the editor camera itself always flies through walls)")


def bowl_stairs(kit_path):
    kit = json.load(open(kit_path))
    venue = next((x for x in sub().get_all_level_actors() if x.get_actor_label() == "Prod_BowlSeats"), None)
    if not venue:
        warn("no Prod_BowlSeats in this level (run build_production.py --steps bowl): no treads or aisle stairs")
        return
    bm = json.load(open(os.path.join(REPO, "unreal/SourceArt/Production", kit["stageKit"], "bowl_manifest.json")))
    st = sv_walk.build(Helpers, kit, venue.get_actor_location(),
                       os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/seats.json"),
                       bm["seat"]["tread_below_seat_m"] * 100.0, f"Show/{kit['stageKit']}", add_instanced_component)
    log(f"bowl: {st['treads']:,} seat treads, {st['aisle rows']:,} aisle rows with {st['aisle steps']:,} extra steps "
        f"({st['aisle blocks']:,} solid blocks), {st['flight blocks']:,} flight blocks")
    log("bowl exits: " + ", ".join(f"{k} {v}" for k, v in sorted(st.items()) if k.startswith(("top", "front", "aisle breaks"))))


def backstage_start():
    """The artist's dressing room, facing the door and the way to the stage (None when backstage is not built)."""
    path = os.path.join(REPO, "content/venues/stadium_main/circulation.json")
    part = next((x for x in sub().get_all_level_actors() if x.get_actor_label() == "Circ_Backstage"), None)
    bs = json.load(open(path)).get("backstage") if os.path.exists(path) else None
    if not (part and bs):
        warn("backstage is not in this level (run build_circulation.py): starting on the floor instead")
        return None
    o = part.get_actor_location()
    x, y, z = bs["artist_start"]["at_m"]
    return unreal.Vector(o.x + x * 100.0, o.y - y * 100.0, o.z + z * 100.0 + 110.0), -float(bs["artist_start"]["yaw_deg"])


def place_start(kit_path, where="floor"):
    """On the floor, in the perimeter aisle behind the last row of floor chairs, facing the stage (-X); or backstage."""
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
    back = backstage_start() if where == "backstage" else None
    if back:
        ps = sub().spawn_actor_from_class(unreal.PlayerStart, back[0], unreal.Rotator(0.0, 0.0, back[1]))
        ps.set_actor_label("SV_PlayerStart_Backstage")
        log("player start: backstage, in the artist's dressing room, facing the door; the gold line on the floor leads to the stage")
        return
    ps = sub().spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(x_m * 100.0, 0.0, z + 110.0),
                                      unreal.Rotator(0.0, 0.0, 180.0))
    ps.set_actor_label("SV_PlayerStart_Floor")
    log(f"player start: floor, {x_m:.0f} m from the field centre, behind the last floor row, facing the stage")

main()
