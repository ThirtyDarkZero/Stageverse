"""Stair towers, elevators, tunnels, their doors and signs in Stadium_Main (UE 5.3): the ways between the levels.

Built by pipeline/circulation/build_circulation_assets.py (which also lists every opening it needs in
content/venues/stadium_main/circulation.json). This places them in the level:

  - SM_Circ_Towers: six stair towers behind the suites (200 concourse, suite levels 4 and 5, main concourse, 300
    level), two of them carrying on down to tunnels that come out at the back of the lower bowl, and beside those
    two an elevator shaft with a door at every level; solid, with the suites' finishes;
  - SM_Circ_Backstage: under the stand behind the stage, the artist's dressing room (the locker rooms, staged), rooms
    for dancers, wardrobe, catering and production, and the way from there to the stage: a lit tunnel up to the
    stand's own walkway, then a ramp and a walkway behind the LED columns onto the deck. A marker, SV_Artist_Start,
    stands where the artist starts (content/venues/stadium_main/circulation.json "backstage" has the path);
  - the elevators: a cab in each shaft and a pair of sliding doors at each of its six stops, run by one Level
    Sequence (LS_Circ_Lifts) that plays on its own and loops for as long as the level is open. A cab calls at every
    level on the way up and again on the way down, its doors open while it waits and shut before it leaves, so a
    fan walks in, rides and walks out; nothing has to be pressed (the project has no Blueprint graphs to press with);
  - the venue parts a door or well goes through (concourse glass wall, bowl frame) and the interior glass that hung
    through the suites: a cut copy takes each one's place, wearing its materials; the original is hidden and left in
    the level, so --restore puts everything back. (The bowl itself is re-cut by build_suites.py.)
  - a lamp at every landing, passage and along the tunnels;
  - SM_Circ_Signs: every lit sign (stairs, elevators, the way to the lower bowl and the floor, level names), one mesh
    showing T_Circ_Signs.png; not solid.

Run after build_suites.py and build_concourse.py, and before make_walkable.py (which makes it all solid, and builds
the aisle stairs around the new doors); build_venue.py runs them all in that order:
  UnrealEditor-Cmd <project> -run=pythonscript -script="<repo>/unreal/Scripts/build_circulation.py --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
Safe to re-run. --no-lights skips the lamps, --no-lifts leaves the elevators out (their shaft doors are then left
open on an empty shaft: for fault finding only), --restore takes it all out.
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
MERCH_MAT = "/Game/Venues/Stadium_Main/Merch/Materials/M_Merch_Garment"   # build_merch.py's, if the stores are built
MERCH_SHEET = os.path.join(REPO, "unreal/SourceArt/Merch/T_Merch_Garments.png")
CASE_SHEET = os.path.join(REPO, "unreal/SourceArt/Production/Textures/T_Prod_BrandCase.png")
PROD_CASE_TEX = "/Game/Production/Textures/T_Prod_BrandCase"   # build_production.py imports the same sheet here
FOLDER = "Venue/Circulation"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
FPS = 30
# the elevators' timetable: how long the doors take, how long they stand open, how fast a cab travels
LIFT = {"door_s": 0.8, "open_s": 3.6, "speed_m_s": 2.4, "shortest_ride_s": 2.5}
SIGN_GLOW = 2.2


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
    ap.add_argument("--no-lifts", action="store_true", help="leave the elevator cabs and doors out (fault finding)")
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


def import_texture(png, name):
    task = unreal.AssetImportTask()
    for k, v in (("filename", png), ("destination_path", f"{DEST}/Textures"), ("destination_name", name),
                 ("replace_existing", True), ("automated", True), ("save", True)):
        setp(task, k, v)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    path = f"{DEST}/Textures/{name}"
    # (asking first: loading a missing asset logs an Error and fails the run)
    if not EAL.does_asset_exist(path):
        # Unreal 5.3's importer can ignore the name asked for and name the asset after the file (seen on the Mac,
        # 2026-12-07: T_Prod_BrandCase.png arrived as .../Textures/T_Prod_BrandCase): use it where it landed
        landed = f"{DEST}/Textures/{os.path.splitext(os.path.basename(png))[0]}"
        if EAL.does_asset_exist(landed):
            return EAL.load_asset(landed)
    if not EAL.does_asset_exist(path):
        size = os.path.getsize(png) if os.path.exists(png) else -1
        log(f"texture {name}: the import of {os.path.basename(png)} made no asset ({size:,} bytes on disk)")
        return None
    return EAL.load_asset(path)


def cutout_material(name, tex, tiling=1.0, colour=None, rough=0.85):
    """Cloth cut out by a texture (masked, so it sorts and shadows like solid cloth), seen from both sides.
    colour None: the texture's own picture, cut out by its alpha (a merch photo). colour given: that colour, cut
    out by the texture's red (lace: white is thread)."""
    path = f"{DEST}/Materials/{name}"
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, f"{DEST}/Materials", unreal.Material,
                                                                  unreal.MaterialFactoryNew())
    setp(mat, "blend_mode", unreal.BlendMode.BLEND_MASKED)
    setp(mat, "two_sided", True)
    setp(mat, "opacity_mask_clip_value", 0.4)
    t = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -500, 0)
    setp(t, "texture", tex)
    if tiling != 1.0:
        uv = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -800, 0)
        setp(uv, "u_tiling", tiling)
        setp(uv, "v_tiling", tiling)
        MEL.connect_material_expressions(uv, "", t, "UVs")
    if colour is None:
        MEL.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
        MEL.connect_material_property(t, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
    else:
        c = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -500, 300)
        setp(c, "constant", unreal.LinearColor(colour[0], colour[1], colour[2], 1.0))
        MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
        MEL.connect_material_property(t, "R", unreal.MaterialProperty.MP_OPACITY_MASK)
    r = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 450)
    setp(r, "r", rough)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def special_materials(slots):
    """The finishes that are not plain colours, for the slots a mesh has: the wardrobe's lace, the label's merch
    photos, and the show's camera feed on the screens. -> {slot: material}"""
    out = {}
    if "WardrobeLace" in slots:
        tex = import_texture(os.path.join(SRC, "T_Circ_Lace.png"), "T_Circ_Lace")
        if tex:
            out["WardrobeLace"] = cutout_material("M_Circ_Lace", tex, tiling=4.0, colour=(0.012, 0.012, 0.014), rough=0.7)
        else:
            warn("wardrobe: T_Circ_Lace.png did not import: the lace pieces are left plain")
    if "MerchGarments" in slots:
        if EAL.does_asset_exist(MERCH_MAT):
            out["MerchGarments"] = EAL.load_asset(MERCH_MAT)
        elif os.path.exists(MERCH_SHEET):
            tex = import_texture(MERCH_SHEET, "T_Circ_Merch")
            if tex:
                out["MerchGarments"] = cutout_material("M_Circ_Merch", tex)
        if "MerchGarments" not in out:
            warn("backstage merch: no garment sheet (unreal/SourceArt/Merch/T_Merch_Garments.png): the merch is left plain")
    feed = f"{SUITE_MAT}/M_Suite_ShowFeed"
    if "Screen" in slots and EAL.does_asset_exist(feed):
        out["Screen"] = EAL.load_asset(feed)
    glass = f"{SUITE_MAT}/M_Suite_Glass"
    if "GlassClear" in slots and EAL.does_asset_exist(glass):
        out["GlassClear"] = EAL.load_asset(glass)
    if "BrandCase" in slots:   # the tour's StageVerse stencil on the road cases
        # its own material: the production build renews its prints when it runs
        tex = import_texture(CASE_SHEET, "T_Circ_CaseStencil") if os.path.exists(CASE_SHEET) else None
        if not tex and EAL.does_asset_exist(PROD_CASE_TEX):   # the show floor's copy of the same sheet
            tex = EAL.load_asset(PROD_CASE_TEX)
            log("road cases: stencil taken from the show floor's copy of the sheet")
        if tex:
            out["BrandCase"] = print_material("M_Circ_CaseStencil", tex)
        if "BrandCase" not in out:
            warn("road cases: no StageVerse stencil (unreal/SourceArt/Production/Textures/T_Prod_BrandCase.png): "
                 "the cases are left plain")
    return out


def print_material(name, tex):
    """A printed panel: the texture as its colour, faintly lit so white lettering reads in a dim corridor."""
    path = f"{DEST}/Materials/{name}"
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, f"{DEST}/Materials", unreal.Material,
                                                                  unreal.MaterialFactoryNew())
    t = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -500, 0)
    setp(t, "texture", tex)
    MEL.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    k = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -500, 300)
    setp(k, "r", 0.12)
    mul = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -250, 200)
    MEL.connect_material_expressions(t, "RGB", mul, "A")
    MEL.connect_material_expressions(k, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    r = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 450)
    setp(r, "r", 0.6)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def finish(comp, mesh, slots, what):
    """The suites' finishes on a mesh, by slot name; lace, merch photos and the show feed where it has them."""
    missing = []
    special = special_materials(slot_names(mesh))
    for i, nm in enumerate(slot_names(mesh)):
        if nm in special:
            comp.set_material(i, special[nm])
            continue
        path = f"{SUITE_MAT}/MI_Suite_{nm}"
        if not EAL.does_asset_exist(path):
            hits = [s for s in slots if nm.startswith(s)]
            path = f"{SUITE_MAT}/MI_Suite_{max(hits, key=len)}" if hits else path
        if EAL.does_asset_exist(path):
            comp.set_material(i, EAL.load_asset(path))
        else:
            missing.append(nm)
    if missing:
        warn(f"{what}: no finish for {', '.join(missing)}: run build_suites.py first, then this again")


def ue_loc(venue_loc, p):
    return unreal.Vector(venue_loc.x + p[0] * 100.0, venue_loc.y - p[1] * 100.0, venue_loc.z + p[2] * 100.0)


# ---------------- the towers and tunnels ----------------
def towers(venue_loc, part):
    name = os.path.splitext(part["file"])[0]
    mesh = import_mesh(os.path.join(SRC, part["file"]), name)
    solid_mesh(mesh)
    a = spawn_mesh_actor(mesh, name.replace("SM_", ""), venue_xf(venue_loc))
    comp = a.static_mesh_component
    finish(comp, mesh, part["slots"], "towers")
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


def sign_material(tex):
    """A lit sign face: the atlas glows, so a sign reads in a dark tunnel as well as on the concourse."""
    path = f"{DEST}/Materials/M_Circ_Sign"
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    mat = unreal.AssetToolsHelpers.get_asset_tools().create_asset("M_Circ_Sign", f"{DEST}/Materials", unreal.Material,
                                                                  unreal.MaterialFactoryNew())
    t = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -600, 0)
    setp(t, "texture", tex)
    for k, prop, y in ((SIGN_GLOW, unreal.MaterialProperty.MP_EMISSIVE_COLOR, 100), (0.25, unreal.MaterialProperty.MP_BASE_COLOR, 300)):
        c = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, y + 150)
        setp(c, "r", k)
        mul = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, y)
        MEL.connect_material_expressions(t, "RGB", mul, "A")
        MEL.connect_material_expressions(c, "", mul, "B")
        MEL.connect_material_property(mul, "", prop)
    r = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 600)
    setp(r, "r", 0.45)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def sign_boards(venue_loc, sb):
    """Every sign as one mesh showing the sign atlas; lit, and not solid (blade signs hang out over the walkways)."""
    if not sb or not sb.get("count"):
        return 0
    name = os.path.splitext(sb["atlas"])[0]
    task = unreal.AssetImportTask()
    for k, v in (("filename", os.path.join(SRC, sb["atlas"])), ("destination_path", f"{DEST}/Textures"),
                 ("destination_name", name), ("replace_existing", True), ("automated", True), ("save", True)):
        setp(task, k, v)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    tex = EAL.load_asset(f"{DEST}/Textures/{name}")
    if not tex:
        warn(f"signs: {sb['atlas']} did not import: the signs are left out")
        return 0
    mat = sign_material(tex)
    mesh = import_mesh(os.path.join(SRC, sb["file"]), os.path.splitext(sb["file"])[0])
    a = spawn_mesh_actor(mesh, "Circ_Signs", venue_xf(venue_loc))
    a.set_folder_path(f"{FOLDER}/Signs")
    comp = a.static_mesh_component
    for i in range(len(slot_names(mesh))):
        comp.set_material(i, mat)
    solid(comp, False)
    setp(comp, "cast_shadow", False)
    log(f"signs: {sb['count']} lit signs (stairs, elevators, lower bowl and floor, level names)")
    return sb["count"]


def artist_start(venue_loc, bs):
    """A marker where the artist starts, in the dressing room, facing the door (the show scripts read the same
    place and the path to the stage from circulation.json)."""
    if not bs:
        return False
    st = bs["artist_start"]
    a = sub().spawn_actor_from_class(unreal.TargetPoint, ue_loc(venue_loc, st["at_m"]), unreal.Rotator(0.0, 0.0, -st["yaw_deg"]))
    a.set_actor_label("SV_Artist_Start")
    a.set_folder_path(f"{FOLDER}/Backstage")
    log(f"backstage: {len(bs['rooms'])} rooms under the stand behind the stage; the artist starts in the dressing room "
        f"(SV_Artist_Start) and walks {bs['walk_m']:.0f} m to the stage's {bs['stage_mark']['id']} mark")
    return True


# ---------------- the elevators ----------------
def timetable(lifts):
    """When each cab is where. A cab calls at every stop going up, then at every stop coming down; the second cab
    starts from the top, so the two are never both at the far end. Every ride between the same two levels takes the
    same time in both shafts, so both share one loop.
    -> {lift id: (visits [(stop, arrive s, leave s)], rides [(leave s, arrive s, stop from, stop to)])}, loop seconds"""
    n = len(lifts[0]["stops"])
    wait = 2 * LIFT["door_s"] + LIFT["open_s"]

    def ride(i, j):
        dz = max(abs(l["stops"][i]["z_m"] - l["stops"][j]["z_m"]) for l in lifts)
        return round(max(LIFT["shortest_ride_s"], dz / LIFT["speed_m_s"]) * FPS) / FPS

    out, loop = {}, 0.0
    for k, l in enumerate(lifts):
        order = list(range(n)) + list(range(n - 2, 0, -1))
        if k % 2:
            order = order[n - 1:] + order[:n - 1]
        t, visits, rides = 0.0, [], []
        for i, s in enumerate(order):
            visits.append((s, t, t + wait))
            t += wait
            nxt = order[(i + 1) % len(order)]
            dt = ride(s, nxt)
            rides.append((t, t + dt, s, nxt))
            t += dt
        out[l["id"]] = (visits, rides)
        loop = t
    return out, loop


def frame(sec):
    return unreal.FrameNumber(int(round(sec * FPS)))


def key(ch, sec, v):
    try:
        ch.add_key(frame(sec), float(v), interpolation=unreal.MovieSceneKeyInterpolation.LINEAR)
    except TypeError:
        ch.add_key(frame(sec), float(v))


def track(seq, actor, end_frame):
    """A transform track on the actor, every channel holding where it stands now. -> its channels (x y z, roll
    pitch yaw, scale x y z)"""
    sec = seq.add_possessable(actor).add_track(unreal.MovieScene3DTransformTrack).add_section()
    sec.set_range(0, end_frame)
    ch = sec.get_all_channels()
    loc, rot, sc = actor.get_actor_location(), actor.get_actor_rotation(), actor.get_actor_scale3d()
    for i, v in enumerate((loc.x, loc.y, loc.z, rot.roll, rot.pitch, rot.yaw, sc.x, sc.y, sc.z)):
        key(ch[i], 0.0, v)
    return ch


def moving(mesh, label, loc, yaw_deg, slots, what):
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, loc, unreal.Rotator(0.0, 0.0, -yaw_deg))
    a.set_actor_label(label)
    a.set_folder_path(f"{FOLDER}/Elevators")
    c = a.static_mesh_component
    setp(c, "mobility", unreal.ComponentMobility.MOVABLE)
    c.set_static_mesh(mesh)
    finish(c, mesh, slots, what)
    solid(c)
    return a


def lifts(venue_loc, items, parts):
    """A cab and its landing doors in each shaft, and the looping sequence that runs them."""
    if not items:
        return 0
    cab_mesh = import_mesh(os.path.join(SRC, parts["cab"]["file"]), os.path.splitext(parts["cab"]["file"])[0])
    leaf_mesh = import_mesh(os.path.join(SRC, parts["leaf"]["file"]), os.path.splitext(parts["leaf"]["file"])[0])
    solid_mesh(cab_mesh)
    solid_mesh(leaf_mesh)
    table, loop = timetable(items)
    end_frame = frame(loop).value
    seq_path = f"{DEST}/LS_Circ_Lifts"
    if EAL.does_asset_exist(seq_path):
        EAL.delete_asset(seq_path)
    seq = unreal.AssetToolsHelpers.get_asset_tools().create_asset("LS_Circ_Lifts", DEST, unreal.LevelSequence,
                                                                  unreal.LevelSequenceFactoryNew())
    seq.set_display_rate(unreal.FrameRate(FPS, 1))
    seq.set_playback_start(0)
    seq.set_playback_end(end_frame)
    d, o = LIFT["door_s"], LIFT["open_s"]
    for l in items:
        visits, rides = table[l["id"]]
        zs = [venue_loc.z + s["z_m"] * 100.0 for s in l["stops"]]
        first = visits[0][0]
        cx, cy = l["cab"]["at_m"]
        cab = moving(cab_mesh, f"Circ_Lift_{l['id']}_Cab", ue_loc(venue_loc, (cx, cy, l["stops"][first]["z_m"])),
                     l["cab"]["yaw_deg"], parts["cab"]["slots"], "elevator cab")
        try:        # the cab's own light rides with it
            lamp = sub().spawn_actor_from_class(unreal.PointLight, ue_loc(venue_loc, (cx, cy, l["stops"][first]["z_m"] + l["cab"]["lamp_up_m"])))
            lamp.set_actor_label(f"Circ_Lift_{l['id']}_Light")
            lamp.set_folder_path(f"{FOLDER}/Elevators")
            lc = lamp.get_editor_property("point_light_component")
            lc.set_mobility(unreal.ComponentMobility.MOVABLE)
            for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", 55.0),
                         ("light_color", unreal.Color(255, 240, 220, 255)), ("attenuation_radius", 420.0),
                         ("source_radius", 20.0), ("cast_shadows", False), ("volumetric_scattering_intensity", 0.0)):
                setp(lc, k, v)
            lamp.attach_to_actor(cab, "", unreal.AttachmentRule.KEEP_WORLD, unreal.AttachmentRule.KEEP_WORLD,
                                 unreal.AttachmentRule.KEEP_WORLD, False)
        except Exception as exc:
            warn(f"{l['id']}: no light in the cab ({exc})")
        ch = track(seq, cab, end_frame)
        for t0, t1, a, b in rides:              # eased: a soft start and a soft stop at each level
            key(ch[2], t0, zs[a])
            for i in range(1, 10):
                f = i / 10.0
                key(ch[2], t0 + (t1 - t0) * f, zs[a] + (zs[b] - zs[a]) * f * f * (3.0 - 2.0 * f))
            key(ch[2], t1, zs[b])
        for door in l["doors"]:
            calls = [(t_in, t_out) for s, t_in, t_out in visits if s == door["stop"]]
            for j, leaf in enumerate(door["leaves"]):
                shut, wide = ue_loc(venue_loc, leaf["closed_m"]), ue_loc(venue_loc, leaf["open_m"])
                a = moving(leaf_mesh, f"Circ_Lift_{l['id']}_Door{door['stop']}{'AB'[j]}", shut, door["yaw_deg"],
                           parts["leaf"]["slots"], "elevator door")
                ch = track(seq, a, end_frame)
                for t_in, t_out in calls:
                    for i, (t, p) in enumerate(((t_in, shut), (t_in + d, wide), (t_in + d + o, wide), (t_out, shut))):
                        if t > 0.0:             # the key at the start already holds it shut
                            key(ch[0], t, p.x)
                            key(ch[1], t, p.y)
                if calls and calls[-1][1] < loop:
                    key(ch[0], loop, shut.x)
                    key(ch[1], loop, shut.y)
    EAL.save_loaded_asset(seq)
    lsa = sub().spawn_actor_from_class(unreal.LevelSequenceActor, ue_loc(venue_loc, (0.0, 0.0, 0.0)))
    lsa.set_actor_label("Circ_Lifts_Sequence")
    lsa.set_folder_path(f"{FOLDER}/Elevators")
    lsa.set_sequence(seq)
    ps = lsa.get_editor_property("playback_settings")
    ps.set_editor_property("auto_play", True)
    try:
        n = ps.get_editor_property("loop_count")
        n.set_editor_property("value", -1)                    # for ever
        ps.set_editor_property("loop_count", n)
    except Exception as exc:
        warn(f"elevators: the sequence could not be set to loop ({exc}): they stop after one round trip")
    lsa.set_editor_property("playback_settings", ps)
    names = ", ".join(s["label"].title() for s in items[0]["stops"])
    log(f"elevators: {len(items)} ({', '.join(l['id'] for l in items)}), each calling at {len(items[0]['stops'])} levels "
        f"({names}); a round trip takes {loop:.0f} s, doors stand open {o:.0f} s at each level")
    return len(items)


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
    n_signs = sign_boards(venue_loc, data.get("sign_boards"))
    artist_start(venue_loc, data.get("backstage"))
    n_lifts = 0 if a.no_lifts else lifts(venue_loc, data.get("lifts", []), data.get("lift_parts"))
    les.save_current_level()
    low = [t["id"] for t in data["towers"] if t.get("lower_door_m")]
    log(f"circulation built: {len(data['towers'])} stair towers (200 concourse, suite levels 4 and 5, main concourse, "
        f"300 level), {len(low)} of them down to the lower bowl by tunnel; {n_lifts} elevators; {n_signs} signs; "
        f"{'backstage and the way to the stage; ' if data.get('backstage') else ''}"
        f"{done} venue parts opened for their doors. Now run make_walkable.py.")


main()
