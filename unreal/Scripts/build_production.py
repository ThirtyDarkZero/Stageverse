"""Step 1 of the stadium production: the show floor and the bowl (UE 5.3).

Run headless with the Unreal Editor CLOSED, after build_stage_kit.py --floor has laid the sub-floor:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_production.py
      --kit <repo>/content/stages/stadium/stadium_horizon.json --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

What it does:
  - imports the floor hardware modelled by pipeline/production/build_floor_assets.py (folding chairs, barricade,
    front of house, camera riser, ADA platforms) and the black drapes over the killed seats;
  - builds real materials for them (white plastic, steel, aluminium, black deck, tent fabric, drape, consoles) and the
    grey turf-protection floor panels, tiled by world position so they never stretch;
  - places everything in the venue frame under the Outliner folder Show/Production/<stageKit>, and removes the old
    greybox barricade. Safe to re-run: it rebuilds the folder.
Options: --nanite builds Nanite meshes (Windows PC / Apple silicon); off by default for the Intel Mac.
Each property set is guarded so an engine-version difference logs a warning instead of stopping the build.
"""
import argparse
import json
import os
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DEST = "/Game/Production"
MAT = f"{DEST}/Materials"
TEX = f"{DEST}/Textures"
# slot: (colour, roughness, metallic)
SURFACES = {
    "ChairPlastic": ((0.80, 0.80, 0.78), 0.45, 0.0),
    "Steel":        ((0.30, 0.30, 0.32), 0.38, 1.0),
    "Aluminium":    ((0.78, 0.79, 0.80), 0.32, 1.0),
    "DeckBlack":    ((0.015, 0.015, 0.015), 0.70, 0.0),
    "TentFabric":   ((0.012, 0.012, 0.013), 0.90, 0.0),
    "Drape":        ((0.006, 0.006, 0.006), 0.97, 0.0),
    "Console":      ((0.035, 0.035, 0.04), 0.45, 0.2),
    "Glass":        ((0.02, 0.03, 0.05), 0.08, 0.0),
}


def log(msg):
    unreal.log(f"[StageVerse] {msg}")


def warn(msg):
    unreal.log_warning(f"[StageVerse] {msg}")


def setp(obj, prop, value):
    try:
        obj.set_editor_property(prop, value)
        return True
    except Exception as exc:
        warn(f"could not set {prop} on {obj}: {exc}")
        return False


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--kit", required=True)
    ap.add_argument("--level", required=True)
    ap.add_argument("--nanite", action="store_true")
    return ap.parse_args(argv)


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def actors():
    return sub().get_all_level_actors()


# ---------------- import ----------------
def import_mesh(fbx, name, dest, nanite):
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", dest), ("destination_name", name), ("replace_existing", True),
                 ("automated", True), ("save", True)):
        setp(task, k, v)
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", False), ("import_materials", False), ("import_textures", False),
                 ("import_animations", False), ("automated_import_should_detect_type", False)):
        setp(ui, k, v)
    setp(ui, "mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH)
    sm = ui.get_editor_property("static_mesh_import_data")
    for k, v in (("combine_meshes", True), ("generate_lightmap_u_vs", False), ("auto_generate_collision", False),
                 ("remove_degenerates", False), ("build_nanite", bool(nanite))):
        setp(sm, k, v)
    setp(task, "options", ui)
    tools().import_asset_tasks([task])
    mesh = unreal.EditorAssetLibrary.load_asset(f"{dest}/{name}")
    if not mesh:
        raise RuntimeError(f"import failed: {fbx}")
    return mesh


def import_texture(png, name, kind):
    task = unreal.AssetImportTask()
    for k, v in (("filename", png), ("destination_path", TEX), ("destination_name", name), ("replace_existing", True),
                 ("automated", True), ("save", True)):
        setp(task, k, v)
    tools().import_asset_tasks([task])
    tex = unreal.EditorAssetLibrary.load_asset(f"{TEX}/{name}")
    if kind == "normal":
        setp(tex, "compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        setp(tex, "srgb", False)
    elif kind == "mask":
        setp(tex, "compression_settings", unreal.TextureCompressionSettings.TC_GRAYSCALE)
        setp(tex, "srgb", False)
    unreal.EditorAssetLibrary.save_loaded_asset(tex)
    return tex


# ---------------- materials ----------------
def new_material(name):
    path = f"{MAT}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    return tools().create_asset(name, MAT, unreal.Material, unreal.MaterialFactoryNew())


def surface_master():
    """M_Prod_Surface: Color / Roughness / Metallic parameters, for every hard surface on the floor."""
    mel = unreal.MaterialEditingLibrary
    mat = new_material("M_Prod_Surface")
    c = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -400, 0)
    setp(c, "parameter_name", "Color")
    setp(c, "default_value", unreal.LinearColor(0.5, 0.5, 0.5, 1))
    mel.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for i, (pname, dv, prop) in enumerate((("Roughness", 0.5, unreal.MaterialProperty.MP_ROUGHNESS),
                                           ("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC))):
        s = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -400, 200 + 150 * i)
        setp(s, "parameter_name", pname)
        setp(s, "default_value", dv)
        mel.connect_material_property(s, "", prop)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def surface(master, slot):
    mel = unreal.MaterialEditingLibrary
    name = f"MI_Prod_{slot}"
    path = f"{MAT}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    mi = tools().create_asset(name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, master)
    col, rough, metal = SURFACES[slot]
    mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
    mel.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
    mel.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)
    return mi


def floor_material():
    """M_Prod_FloorPanel: grey turf-protection panels, 2 m texture tile laid by world position."""
    mel = unreal.MaterialEditingLibrary
    base = os.path.join(REPO, "unreal/SourceArt/Production/Textures")
    tex = {
        "BaseColor": import_texture(os.path.join(base, "T_Prod_FloorPanel_BaseColor.png"), "T_Prod_FloorPanel_BaseColor", "color"),
        "Normal": import_texture(os.path.join(base, "T_Prod_FloorPanel_Normal.png"), "T_Prod_FloorPanel_Normal", "normal"),
        "Roughness": import_texture(os.path.join(base, "T_Prod_FloorPanel_Roughness.png"), "T_Prod_FloorPanel_Roughness", "mask"),
    }
    mat = new_material("M_Prod_FloorPanel")
    wp = mel.create_material_expression(mat, unreal.MaterialExpressionWorldPosition, -1300, 200)
    mask = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -1100, 200)
    for ch, on in (("r", True), ("g", True), ("b", False), ("a", False)):
        setp(mask, ch, on)
    div = mel.create_material_expression(mat, unreal.MaterialExpressionDivide, -900, 200)
    setp(div, "const_b", 200.0)  # 200 cm per tile (four 1 m panels)
    mel.connect_material_expressions(wp, "", mask, "")
    mel.connect_material_expressions(mask, "", div, "A")
    rows = (("BaseColor", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, "RGB", unreal.MaterialProperty.MP_BASE_COLOR),
            ("Normal", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, "RGB", unreal.MaterialProperty.MP_NORMAL),
            ("Roughness", unreal.MaterialSamplerType.SAMPLERTYPE_GRAYSCALE, "R", unreal.MaterialProperty.MP_ROUGHNESS))
    for i, (key, st, pin, prop) in enumerate(rows):
        ts = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -600, i * 260)
        setp(ts, "texture", tex[key])
        setp(ts, "sampler_type", st)
        mel.connect_material_expressions(div, "", ts, "UVs")
        mel.connect_material_property(ts, pin, prop)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


# ---------------- placement ----------------
def clear_folder(folder):
    for a in list(actors()):
        if str(a.get_folder_path()).startswith(folder):
            sub().destroy_actor(a)


def find_label(label):
    return next((a for a in actors() if a.get_actor_label() == label), None)


def mesh_actor_of(name_part):
    for a in actors():
        if isinstance(a, unreal.StaticMeshActor):
            m = a.static_mesh_component.get_editor_property("static_mesh")
            if m and name_part in m.get_name():
                return a
    return None


def place(mesh, label, folder, loc, mats, expect_bbox_m):
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, loc)
    a.set_actor_label(label)
    a.set_folder_path(folder)
    comp = a.static_mesh_component
    comp.set_static_mesh(mesh)
    setp(comp, "mobility", unreal.ComponentMobility.STATIC)
    try:
        comp.set_collision_profile_name("NoCollision")
    except Exception:
        pass
    for i, slot in enumerate(mesh.get_editor_property("static_materials")):
        name = str(slot.get_editor_property("material_slot_name"))
        key = next((k for k in mats if name.startswith(k)), None)
        if key:
            comp.set_material(i, mats[key])
        else:
            warn(f"{label}: no material for slot {name}")
    # size check: the FBX is metres; Unreal must show it at real size (cm). Fix a 100x unit slip if one happens.
    lo, hi = expect_bbox_m
    want = max(hi[0] - lo[0], hi[1] - lo[1]) * 100.0
    _, ext = a.get_actor_bounds(False)
    got = max(ext.x, ext.y) * 2.0
    if got > 0 and not (0.8 < got / want < 1.25):
        k = want / got
        a.set_actor_scale3d(unreal.Vector(k, k, k))
        # keep the venue frame: the mesh pivot is the venue origin, so scaling about the actor location is right
        warn(f"{label}: imported at {got / 100:.1f} m wide, expected {want / 100:.1f} m; scaled x{k:g}")
    return a


def main():
    a = args()
    kit = json.load(open(a.kit))
    src = os.path.join(REPO, "unreal/SourceArt/Production", kit["stageKit"])
    manifest = json.load(open(os.path.join(src, "manifest.json")))
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")

    # the floor top: the sub-floor laid by build_stage_kit.py --floor
    floor = find_label("Floor_ConcreteSubfloor")
    if floor:
        o, e = floor.get_actor_bounds(False)
        floor_z_cm = o.z + e.z
    else:
        floor_z_cm = 0.0
        warn("Floor_ConcreteSubfloor not found: run build_stage_kit.py --floor first; placing the floor at z=0")
    seats = mesh_actor_of("SM_Stadium_Main_Seats")
    venue_loc = seats.get_actor_location() if seats else unreal.Vector(0, 0, 0)

    master = surface_master()
    mats = {slot: surface(master, slot) for slot in SURFACES}
    fm = floor_material()
    if floor:
        floor.static_mesh_component.set_material(0, fm)
        log("floor: turf-protection panels on the sub-floor")

    folder = f"Show/Production/{kit['stageKit']}"
    clear_folder(folder)
    old = find_label(f"{kit['stageKit']}_barricade")
    if old:
        sub().destroy_actor(old)
        log("removed the greybox barricade")
    dest = f"{DEST}/{kit['stageKit']}"
    for p in manifest["parts"]:
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(src, p["file"]), name, dest, a.nanite)
        if p["frame"] == "floor":
            loc = unreal.Vector(0, 0, floor_z_cm)
        else:
            loc = unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z)
        place(mesh, name.replace("SM_Prod_", "Prod_"), folder, loc, mats, p["bbox_m"])
        log(f"{name}: {p['tris']:,} triangles placed ({p['frame']} frame)")
    les.save_current_level()
    plan = json.load(open(os.path.splitext(a.kit)[0] + ".floor.json"))
    c = plan["capacity"]
    log(f"production step 1 built: {c['floor_chairs']:,} floor chairs, {c['floor_ga']:,} GA, {c['bowl_killed']:,} killed seats draped; "
        f"show capacity {c['show_total']:,}. Press Play and walk the floor.")


main()
