"""The label's merch stores on the Level 6 concourse, stocked with the whole online catalog (UE 5.3).

From pipeline/merch (fetch_catalog.py -> build_merch_assets.py): two stores at street level on the concourse, one on
each sideline, every product of the online store hanging on the walls and racks from its own product photo, hats on
the hat wall, tees folded on the tables, lit headers per collection, a back-lit sign out front. Which product each
hanger holds, its price and its link to buy are in content/merch/stores.json (the in-game shop reads that).

Run headless with the Unreal Editor CLOSED, after make_walkable.py:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_merch.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
--start store (default) puts the player on the concourse at the East store's door; --start keep leaves it.
Safe to re-run.
"""
import argparse
import json
import math
import os
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Merch")
STORES = os.path.join(REPO, "content/merch/stores.json")
DEST = "/Game/Venues/Stadium_Main/Merch"
MAT = f"{DEST}/Materials"
SURFACE_MASTER = "/Game/Production/Materials/M_Prod_Surface"
FOLDER = "Venue/Merch"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary

FINISHES = {
    "StoreFloor": ((0.42, 0.42, 0.42), 0.22, 0.0),   # polished light-grey floor
    "StoreWall":  ((0.80, 0.80, 0.79), 0.60, 0.0),   # white walls and ceiling
    "Slatwall":   ((0.035, 0.035, 0.038), 0.50, 0.0),
    "Chrome":     ((0.90, 0.90, 0.90), 0.12, 1.0),
    "Wood":       ((0.42, 0.30, 0.19), 0.50, 0.0),   # light oak table tops, counter
    "BlackGloss": ((0.008, 0.008, 0.008), 0.18, 0.0),
    "Leather":    ((0.015, 0.015, 0.015), 0.50, 0.0),
    "Mirror":     ((0.92, 0.92, 0.94), 0.02, 1.0),
    "Fabric":     ((0.035, 0.035, 0.04), 0.90, 0.0), # the sides of folded stacks
}
GLOWS = {"LightPanel": ((1.0, 0.97, 0.92), 8.0), "Screen": ((0.25, 0.45, 1.0), 1.5)}


def log(m):
    unreal.log(f"[StageVerse] {m}")


def warn(m):
    unreal.log_warning(f"[StageVerse] {m}")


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
    ap.add_argument("--start", choices=("store", "keep"), default="store")
    return ap.parse_args(argv)


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def actors():
    return sub().get_all_level_actors()


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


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


# ---------------- import ----------------
def import_mesh(fbx, name):
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", f"{DEST}/Meshes"), ("destination_name", name),
                 ("replace_existing", True), ("automated", True), ("save", True)):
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
    tools().import_asset_tasks([task])
    mesh = EAL.load_asset(f"{DEST}/Meshes/{name}")
    if not mesh:
        raise RuntimeError(f"import failed: {fbx}")
    return mesh


def import_texture(png, name):
    task = unreal.AssetImportTask()
    for k, v in (("filename", png), ("destination_path", f"{DEST}/Textures"), ("destination_name", name),
                 ("replace_existing", True), ("automated", True), ("save", True)):
        setp(task, k, v)
    tools().import_asset_tasks([task])
    tex = EAL.load_asset(f"{DEST}/Textures/{name}")
    if not tex:
        raise RuntimeError(f"import failed: {png}")
    EAL.save_loaded_asset(tex)
    return tex


def solid_mesh(mesh):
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


# ---------------- materials ----------------
def fresh(path, cls, factory):
    if EAL.does_asset_exist(path):
        EAL.delete_asset(path)
    d, n = path.rsplit("/", 1)
    return tools().create_asset(n, d, cls, factory)


def surface_master():
    if EAL.does_asset_exist(SURFACE_MASTER):
        return EAL.load_asset(SURFACE_MASTER)
    mat = fresh(f"{MAT}/M_Merch_Surface", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "used_with_instanced_static_meshes", True)
    c = MEL.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -400, 0)
    setp(c, "parameter_name", "Color")
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for i, (pn, dv, prop) in enumerate((("Roughness", 0.5, unreal.MaterialProperty.MP_ROUGHNESS),
                                        ("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC))):
        s = MEL.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 200 + 150 * i)
        setp(s, "parameter_name", pn)
        setp(s, "default_value", dv)
        MEL.connect_material_property(s, "", prop)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def glow_master():
    mat = fresh(f"{MAT}/M_Merch_Glow", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "used_with_instanced_static_meshes", True)
    c = MEL.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -600, 0)
    setp(c, "parameter_name", "Color")
    s = MEL.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -600, 200)
    setp(s, "parameter_name", "Strength")
    setp(s, "default_value", 1.0)
    mul = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(c, "", mul, "A")
    MEL.connect_material_expressions(s, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def garment_material(tex):
    """The photo on the cloth: cut out by its alpha (masked, so it sorts and shadows like solid cloth), both sides."""
    mat = fresh(f"{MAT}/M_Merch_Garment", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "used_with_instanced_static_meshes", True)
    setp(mat, "blend_mode", unreal.BlendMode.BLEND_MASKED)
    setp(mat, "two_sided", True)
    setp(mat, "opacity_mask_clip_value", 0.4)
    t = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -500, 0)
    setp(t, "texture", tex)
    MEL.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(t, "A", unreal.MaterialProperty.MP_OPACITY_MASK)
    r = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 300)
    setp(r, "r", 0.85)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def sign_material(tex):
    """Back-lit lettering: the sign texture glows (white letters, black ground)."""
    mat = fresh(f"{MAT}/M_Merch_Sign", unreal.Material, unreal.MaterialFactoryNew())
    t = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -600, 0)
    setp(t, "texture", tex)
    k = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 250)
    setp(k, "r", 6.0)
    mul = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(t, "RGB", mul, "A")
    MEL.connect_material_expressions(k, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def glass_material():
    existing = "/Game/Venues/Stadium_Main/Suites/Materials/M_Suite_Glass"
    if EAL.does_asset_exist(existing):
        return EAL.load_asset(existing)
    mat = fresh(f"{MAT}/M_Merch_Glass", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    setp(mat, "two_sided", True)
    for val, prop, y in ((0.12, unreal.MaterialProperty.MP_OPACITY, 150), (0.04, unreal.MaterialProperty.MP_ROUGHNESS, 250),
                         (1.0, unreal.MaterialProperty.MP_SPECULAR, 350)):
        k = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, y)
        setp(k, "r", val)
        MEL.connect_material_property(k, "", prop)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def materials():
    master, glow = surface_master(), glow_master()
    gtex = import_texture(os.path.join(SRC, "T_Merch_Garments.png"), "T_Merch_Garments")
    stex = import_texture(os.path.join(SRC, "T_Merch_Signs.png"), "T_Merch_Signs")
    out = {"GlassClear": glass_material(), "Garment": garment_material(gtex), "SignText": sign_material(stex)}
    for slot, (col, rough, metal) in FINISHES.items():
        mi = fresh(f"{MAT}/MI_Merch_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, master)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
        MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
        EAL.save_loaded_asset(mi)
        out[slot] = mi
    for slot, (col, strength) in GLOWS.items():
        mi = fresh(f"{MAT}/MI_Merch_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, glow)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        MEL.set_material_instance_scalar_parameter_value(mi, "Strength", strength)
        EAL.save_loaded_asset(mi)
        out[slot] = mi
    return out


def slot_key(mats, name):
    if name in mats:
        return name
    hits = [k for k in mats if name.startswith(k)]
    return max(hits, key=len) if hits else None


def dress(comp, mesh, mats, label):
    for i, sl in enumerate(mesh.get_editor_property("static_materials")):
        nm = str(sl.get_editor_property("material_slot_name"))
        key = slot_key(mats, nm)
        if key:
            comp.set_material(i, mats[key])
        else:
            warn(f"{label}: no material for slot {nm}")


def add_hism(host, name):
    try:
        sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        root = sds.k2_gather_subobject_data_for_instance(host)[0]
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
    return host.add_component_by_class(unreal.HierarchicalInstancedStaticMeshComponent, False, unreal.Transform(), False)


# ---------------- placing ----------------
def ue_loc(venue_loc, p):
    return unreal.Vector(venue_loc.x + p[0] * 100.0, venue_loc.y - p[1] * 100.0, venue_loc.z + p[2] * 100.0)


def stores_step(venue_loc, data, mats):
    store = import_mesh(os.path.join(SRC, "SM_Merch_Store.fbx"), "SM_Merch_Store")
    solid_mesh(store)
    signs = import_mesh(os.path.join(SRC, "SM_Merch_Signs.fbx"), "SM_Merch_Signs")
    for s in data["stores"]:
        for mesh, hard in ((store, True), (signs, False)):
            a = sub().spawn_actor_from_class(unreal.StaticMeshActor, ue_loc(venue_loc, s["origin_m"]),
                                             unreal.Rotator(0.0, 0.0, -s["yaw_deg"]))
            a.set_actor_label(f"{s['id']}_{mesh.get_name().replace('SM_Merch_', '')}")
            a.set_folder_path(FOLDER)
            c = a.static_mesh_component
            c.set_static_mesh(mesh)
            setp(c, "mobility", unreal.ComponentMobility.STATIC)
            dress(c, mesh, mats, mesh.get_name())
            solid(c, hard)
        store_lights(venue_loc, s)
    log(f"stores: {', '.join(s['name'] for s in data['stores'])}")


def store_lights(venue_loc, s):
    """Bright, even shop light: six soft ceiling lights inside and two over the sign."""
    th = math.radians(s["yaw_deg"])
    ox, oy, oz = s["origin_m"]
    spots = [(x, y, 3.9) for x in (2.2, 5.0, 7.8) for y in (-4.5, 4.5)]
    for k, (x, y, z) in enumerate(spots):
        p = (ox + x * math.cos(th) - y * math.sin(th), oy + x * math.sin(th) + y * math.cos(th), oz + z)
        a = sub().spawn_actor_from_class(unreal.PointLight, ue_loc(venue_loc, p))
        a.set_actor_label(f"{s['id']}_Light_{k}")
        a.set_folder_path(f"{FOLDER}/Lights")
        c = a.get_editor_property("point_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        for key, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", 450.0),
                       ("light_color", unreal.Color(255, 248, 240, 255)), ("attenuation_radius", 1100.0),
                       ("source_radius", 80.0), ("cast_shadows", False), ("volumetric_scattering_intensity", 0.0)):
            setp(c, key, v)


def stock_step(venue_loc, data, mats):
    """Every hanger, garment, hat and folded stack of every store, one instanced component per mesh."""
    xfs = {}
    for s in data["stores"]:
        for it in s["items"]:
            x, y, z = it["pos_m"]
            sc = it.get("scale", 1.0)
            xfs.setdefault(it["mesh"], []).append(unreal.Transform(
                unreal.Vector(x * 100.0, -y * 100.0, z * 100.0),
                unreal.Rotator(0.0, it.get("pitch_deg", 0.0), -it["yaw_deg"]), unreal.Vector(sc, sc, sc)))
    host = sub().spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z))
    host.set_actor_label("Merch_Stock")
    host.set_folder_path(FOLDER)
    setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
    total = 0
    for name, xf in sorted(xfs.items()):
        mesh = import_mesh(os.path.join(SRC, f"{name}.fbx"), name)
        hard = name == "SM_Merch_FoldStack"
        if hard:
            solid_mesh(mesh)
        comp = add_hism(host, name.replace("SM_Merch_", ""))
        comp.set_static_mesh(mesh)
        setp(comp, "mobility", unreal.ComponentMobility.STATIC)
        setp(comp, "cast_shadow", False)
        dress(comp, mesh, mats, name)
        solid(comp, hard)
        comp.add_instances(xf, False)
        total += len(xf)
    n_products = len(data["products"])
    log(f"stock: {total:,} pieces, all {n_products} products of the online store in every store")


def start_at_store(venue_loc, s):
    th = math.radians(s["yaw_deg"])
    ox, oy, oz = s["origin_m"]
    d = 10.0 + 6.0                                   # 6 m out from the shop front, on the concourse
    p = (ox + d * math.cos(th), oy + d * math.sin(th), oz + 1.0)
    for a in list(actors()):
        if isinstance(a, unreal.PlayerStart):
            sub().destroy_actor(a)
    ps = sub().spawn_actor_from_class(unreal.PlayerStart, ue_loc(venue_loc, p), unreal.Rotator(0.0, 0.0, -(s["yaw_deg"] + 180.0)))
    ps.set_actor_label("SV_PlayerStart_Merch")
    log(f"player start: on the Level 6 concourse, facing the {s['name']}")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    seats = mesh_actor("SM_Stadium_Main_Seats")
    venue_loc = seats.get_actor_location() if seats else unreal.Vector(0, 0, 0)
    if not seats:
        warn("SM_Stadium_Main_Seats not found: placing the stores at the level origin")
    data = json.load(open(STORES))
    clear_folder()
    mats = materials()
    stores_step(venue_loc, data, mats)
    stock_step(venue_loc, data, mats)
    if a.start == "store":
        start_at_store(venue_loc, data["stores"][0])
    les.save_current_level()
    log("merch built: press Play and walk in")


main()
