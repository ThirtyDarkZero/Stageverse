"""Stair towers, tunnels and their doors in Stadium_Main (UE 5.3): the ways between the levels.

Built by pipeline/circulation/build_circulation_assets.py (which also lists every opening it needs in
content/venues/stadium_main/circulation.json). This places them in the level:

  - SM_Circ_Towers: six stair towers behind the suites (200 concourse, suite levels 4 and 5, main concourse, 300
    level), two of them carrying on down to tunnels that come out at the back of the lower bowl; solid, with the
    suites' finishes;
  - the venue parts a door or well goes through (concourse glass wall, bowl frame) and the interior glass that hung
    through the suites: a cut copy takes each one's place, wearing its materials; the original is hidden and left in
    the level, so --restore puts everything back. (The bowl itself is re-cut by build_suites.py.)
  - a lamp at every landing, passage and along the tunnels; a sign over each door on the main concourse.

Run after build_suites.py and build_concourse.py, and before make_walkable.py (which makes it all solid, and builds
the aisle stairs around the new doors):
  UnrealEditor-Cmd <project> -run=pythonscript -script="<repo>/unreal/Scripts/build_circulation.py --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
Safe to re-run. --no-lights skips the lamps, --restore takes it all out.
"""
import argparse
import json
import os
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/Circulation")
DATA = os.path.join(REPO, "content/venues/stadium_main/circulation.json")
DEST = "/Game/Venues/Stadium_Main/Circulation"
SUITE_MAT = "/Game/Venues/Stadium_Main/Suites/Materials"      # the finishes build_suites.py makes
FOLDER = "Venue/Circulation"
EAL = unreal.EditorAssetLibrary


def log(m):
    unreal.log(f"[StageVerse] {m}")


def warn(m):
    unreal.log_warning(f"[StageVerse] {m}")


def setp(o, k, v):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        warn(f"could not set {k} on {o.get_name() if hasattr(o, 'get_name') else o}: {exc}")
        return False


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True)
    ap.add_argument("--no-lights", action="store_true", help="skip the lamps (if the Mac struggles)")
    ap.add_argument("--restore", action="store_true", help="take the towers out and give the original parts back")
    return ap.parse_args(argv)


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def actors():
    return sub().get_all_level_actors()


def mesh_actor(exact):
    for a in actors():
        if isinstance(a, unreal.StaticMeshActor):
            m = a.static_mesh_component.get_editor_property("static_mesh")
            if m and m.get_name() == exact:
                return a
    return None


def clear_folder():
    for a in list(actors()):
        f = str(a.get_folder_path())
        if f == FOLDER or f.startswith(FOLDER + "/"):
            sub().destroy_actor(a)


def import_mesh(fbx, name):
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", DEST), ("destination_name", name), ("replace_existing", True),
                 ("automated", True), ("save", True)):
        setp(task, k, v)
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", False), ("import_materials", False),
                 ("import_textures", False), ("import_animations", False),
                 ("automated_import_should_detect_type", False)):
        setp(ui, k, v)
    setp(ui, "mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    sm = ui.get_editor_property("static_mesh_import_data")
    for k, v in (("combine_meshes", True), ("generate_lightmap_u_vs", False), ("auto_generate_collision", False),
                 ("remove_degenerates", False), ("build_nanite", False)):
        setp(sm, k, v)
    setp(task, "options", ui)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    mesh = EAL.load_asset(f"{DEST}/{name}")
    if not mesh:
        raise RuntimeError(f"import failed: {fbx}")
    return mesh


def solid_mesh(mesh):
    """The mesh's own triangles are its collision: exact for steps, door openings and wells."""
    try:
        bs = mesh.get_editor_property("body_setup")
        bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        mesh.set_editor_property("body_setup", bs)
    except Exception as exc:
        warn(f"{mesh.get_name()}: complex collision not set ({exc})")
    EAL.save_loaded_asset(mesh)


def solid(comp, on=True):
    try:
        if on:
            comp.set_collision_profile_name("BlockAll")
            comp.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
        else:
            comp.set_collision_profile_name("NoCollision")
    except Exception as exc:
        warn(f"{comp.get_name()}: collision ({exc})")


def spawn_mesh_actor(mesh, label, xf):
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, xf.translation, xf.rotation.rotator())
    a.set_actor_scale3d(xf.scale3d)
    a.set_actor_label(label)
    a.set_folder_path(FOLDER)
    c = a.static_mesh_component
    c.set_static_mesh(mesh)
    setp(c, "mobility", unreal.ComponentMobility.STATIC)
    return a


def venue_xf(venue_loc):
    return unreal.Transform(unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z), unreal.Rotator(0, 0, 0), unreal.Vector(1, 1, 1))


def bounds_gap(a, b):
    oa, ea = a.get_actor_bounds(False)
    ob, eb = b.get_actor_bounds(False)
    return max(abs(oa.x - ob.x), abs(oa.y - ob.y), abs(oa.z - ob.z), abs(ea.x - eb.x), abs(ea.y - eb.y), abs(ea.z - eb.z))


def slot_names(mesh):
    return [str(s.get_editor_property("material_slot_name")) for s in mesh.get_editor_property("static_materials")]


# ---------------- the towers and tunnels ----------------
def towers(venue_loc, part):
    name = os.path.splitext(part["file"])[0]
    mesh = import_mesh(os.path.join(SRC, part["file"]), name)
    solid_mesh(mesh)
    a = spawn_mesh_actor(mesh, "Circ_Towers", venue_xf(venue_loc))
    comp = a.static_mesh_component
    missing = []
    for i, nm in enumerate(slot_names(mesh)):
        path = f"{SUITE_MAT}/MI_Suite_{nm}"
        if not EAL.does_asset_exist(path):
            hits = [s for s in part["slots"] if nm.startswith(s)]
            path = f"{SUITE_MAT}/MI_Suite_{max(hits, key=len)}" if hits else path
        if EAL.does_asset_exist(path):
            comp.set_material(i, EAL.load_asset(path))
        else:
            missing.append(nm)
    if missing:
        warn(f"towers: no finish for {', '.join(missing)}: run build_suites.py first, then this again")
    solid(comp)
    _, e = a.get_actor_bounds(False)
    log(f"{name}: {part['tris']:,} triangles, {2 * e.x / 100:.0f} x {2 * e.y / 100:.0f} m, solid")
    return a


# ---------------- the venue parts a door goes through ----------------
def swap(venue_loc, sw):
    """The cut copy in the original's place, wearing its materials; the original hidden, not deleted."""
    old = mesh_actor(sw["replaces"])
    if not old:
        warn(f"no actor shows {sw['replaces']}: its doors stay closed")
        return False
    name = os.path.splitext(sw["file"])[0]
    mesh = import_mesh(os.path.join(SRC, sw["file"]), name)
    solid_mesh(mesh)
    best, best_gap = None, None
    for xf in (old.get_actor_transform(), venue_xf(venue_loc)):
        a = spawn_mesh_actor(mesh, name.replace("SM_Stadium_Main_", "Venue_"), xf)
        gap = bounds_gap(a, old)
        if best is None or gap < best_gap:
            if best:
                sub().destroy_actor(best)
            best, best_gap = a, gap
        else:
            sub().destroy_actor(a)
    if best_gap > 150.0:      # the interior glass copy has lost its suite panes: its box is smaller, not moved
        log(f"{name}: its outline differs from the original's by {best_gap / 100:.1f} m (panes removed)")
    old_comp, new_comp = old.static_mesh_component, best.static_mesh_component
    old_names = slot_names(old_comp.get_editor_property("static_mesh"))
    for i, nm in enumerate(slot_names(mesh)):
        j = old_names.index(nm) if nm in old_names else (i if i < len(old_names) else None)
        if j is not None:
            new_comp.set_material(i, old_comp.get_material(j))
    solid(new_comp)
    setp(old_comp, "visible", False)
    old.set_actor_hidden_in_game(True)
    solid(old_comp, False)
    log(f"{sw['replaces']}: cut copy in place ({sw['faces_cut']} faces opened), original hidden")
    return True


def restore(data):
    clear_folder()
    for sw in data.get("swaps", []):
        old = mesh_actor(sw["replaces"])
        if old:
            setp(old.static_mesh_component, "visible", True)
            old.set_actor_hidden_in_game(False)
            solid(old.static_mesh_component)
    log("restored: towers and tunnels removed, original parts back (run build_suites.py and make_walkable.py again)")


# ---------------- light and signs ----------------
def lamps(venue_loc, points):
    n = 0
    for x, y, z in points:
        loc = unreal.Vector(venue_loc.x + x * 100.0, venue_loc.y - y * 100.0, venue_loc.z + z * 100.0)
        a = sub().spawn_actor_from_class(unreal.PointLight, loc)
        a.set_actor_label(f"Circ_Light_{n:03d}")
        a.set_folder_path(f"{FOLDER}/Lights")
        c = a.get_editor_property("point_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", 90.0),
                     ("light_color", unreal.Color(255, 236, 210, 255)), ("attenuation_radius", 700.0),
                     ("source_radius", 30.0), ("cast_shadows", False), ("volumetric_scattering_intensity", 0.0)):
            setp(c, k, v)
        n += 1
    log(f"lights: {n} lamps on the landings, in the passages and along the tunnels")


def signs(venue_loc, items):
    n = 0
    for s in items:
        try:
            x, y, z = s["at_m"]
            fx, fy = s["facing"][0], -s["facing"][1]                       # the venue's y is flipped in Unreal
            yaw = unreal.MathLibrary.deg_atan2(fy, fx)
            loc = unreal.Vector(venue_loc.x + x * 100.0, venue_loc.y - y * 100.0, venue_loc.z + z * 100.0)
            a = sub().spawn_actor_from_class(unreal.TextRenderActor, loc, unreal.Rotator(0.0, 0.0, yaw))
            a.set_actor_label(f"Circ_Sign_{n:02d}")
            a.set_folder_path(f"{FOLDER}/Signs")
            c = a.get_editor_property("text_render")
            c.set_text(unreal.Text(s["text"]) if hasattr(unreal, "Text") else s["text"])
            for k, v in (("world_size", s["letter_m"] * 100.0), ("text_render_color", unreal.Color(18, 18, 20, 255)),
                         ("horizontal_alignment", unreal.HorizTextAligment.EHTA_CENTER),
                         ("vertical_alignment", unreal.VerticalTextAligment.EVRTA_TEXT_CENTER)):
                setp(c, k, v)
            n += 1
        except Exception as exc:
            warn(f"sign '{s.get('text')}': {exc}")
    log(f"signs: {n} over the stair doors on the main concourse")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    data = json.load(open(DATA))
    if a.restore:
        restore(data)
        les.save_current_level()
        return
    seats = mesh_actor("SM_Stadium_Main_Seats")
    anchor = seats or mesh_actor("SM_Stadium_Main_Bowl") or mesh_actor("SM_Stadium_Main_BowlFrame")
    if not anchor:
        raise RuntimeError("no stadium in this level: is this the Stadium_Main level?")
    venue_loc = anchor.get_actor_location()
    clear_folder()
    for part in data["parts"]:
        towers(venue_loc, part)
    done = sum(1 for sw in data.get("swaps", []) if swap(venue_loc, sw))
    if not a.no_lights:
        lamps(venue_loc, data.get("lights_m", []))
    signs(venue_loc, data.get("signs", []))
    les.save_current_level()
    low = [t["id"] for t in data["towers"] if t.get("lower_door_m")]
    log(f"circulation built: {len(data['towers'])} stair towers (200 concourse, suite levels 4 and 5, main concourse, "
        f"300 level), {len(low)} of them down to the lower bowl by tunnel; {done} venue parts opened for their doors. "
        f"Now run make_walkable.py.")


main()
