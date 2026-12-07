"""Obsidian, the stadium's naming sponsor, in Unreal (UE 5.3): showrooms with the turning car, and the branding.

Run headless with the Unreal Editor CLOSED, after the Blender steps (pipeline/obsidian/build_obsidian_car.py,
build_obsidian_assets.py, build_obsidian_branding.py) have written unreal/SourceArt/Obsidian/:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_obsidian.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

  - Showrooms (content/sponsor/obsidian.json): one on each concourse level; the Obsidian V8 Founder Edition at real
    size on a turntable that turns when you press Play (rotating movement, ~0.75 rpm), LED video wall, spec wall,
    the blueprint back-lit, halo light, gold LED rings that chase, six spot lights on the car, soft fill.
  - Branding: scrolling ribbon boards on the tier fascias, the LED ring under the centre board, OBSIDIAN STADIUM
    across the roof, monuments on the plaza (solid), banners down the Level 6 concourse.
  - --start showroom (default) puts the player start on the concourse in front of the first showroom.
Everything goes in the Outliner folder Venue/Obsidian and is rebuilt on every run (safe to re-run).
"""
import argparse
import json
import math
import os
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Obsidian")
DATA = os.path.join(REPO, "content/sponsor/obsidian.json")
DEST = "/Game/Sponsor/Obsidian"
MAT = f"{DEST}/Materials"
SURFACE_MASTER = "/Game/Production/Materials/M_Prod_Surface"
SUITE_GLASS = "/Game/Venues/Stadium_Main/Suites/Materials/M_Suite_Glass"
FOLDER = "Venue/Obsidian"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary

# opaque finishes: colour, roughness, metallic
FINISHES = {
    "ObsFloor": ((0.006, 0.006, 0.007), 0.05, 0.3),     # black mirror floor
    "ObsWall": ((0.018, 0.018, 0.020), 0.75, 0.0),      # matte black walls and ceiling
    "ObsGloss": ((0.008, 0.008, 0.009), 0.12, 0.0),     # piano black furniture, frames, plinth
    "ObsGold": ((0.78, 0.56, 0.28), 0.25, 1.0),         # Obsidian gold
    "ObsStone": ((0.72, 0.70, 0.66), 0.20, 0.0),
    "ObsRope": ((0.030, 0.012, 0.010), 0.90, 0.0),
    "CarPaint": ((0.010, 0.010, 0.012), 0.15, 0.6),     # carbon black
    "CarCarbon": ((0.018, 0.018, 0.020), 0.35, 0.2),
    "CarGold": ((0.78, 0.56, 0.28), 0.25, 1.0),
    "CarBronze": ((0.50, 0.36, 0.22), 0.35, 1.0),       # satin bronze
    "CarBadge": ((0.85, 0.65, 0.33), 0.20, 1.0),
    "CarIntake": ((0.003, 0.003, 0.004), 0.50, 0.0),
    "CarTyre": ((0.010, 0.010, 0.010), 0.90, 0.0),
    "CarRim": ((0.020, 0.020, 0.022), 0.35, 0.5),
    "CarBrakeDisc": ((0.40, 0.40, 0.42), 0.40, 1.0),
    "CarCaliper": ((0.72, 0.52, 0.26), 0.30, 0.8),
    "CarWell": ((0.008, 0.008, 0.008), 0.90, 0.0),
    "CarLeather": ((0.42, 0.25, 0.13), 0.55, 0.0),      # saddle tan
    "CarInterior": ((0.012, 0.012, 0.013), 0.60, 0.0),  # jet black
    "CarSatin": ((0.014, 0.014, 0.016), 0.42, 0.0),     # satin carbon black: the body of the V8 in parts (a generated
    "CarTrim": ((0.008, 0.008, 0.009), 0.55, 0.0),      # surface carries a satin sheen far better than a mirror coat)
}
# lit: colour, strength
GLOWS = {"CarHeadLED": ((0.85, 0.92, 1.0), 30.0), "CarTailLED": ((1.0, 0.03, 0.01), 25.0), "CarScreen": ((0.25, 0.55, 1.0), 2.0),
         "ObsLightWhite": ((1.0, 0.96, 0.90), 12.0)}
# the V8 in real parts (pipeline/obsidian/build_obsidian_parts.py): its material slots and the finish each one wears
V8_PARTS = {"V8_Paint": "CarSatin", "V8_Carbon": "CarTrim", "V8_GlassDark": "CarGlassCoat", "V8_Glass": "CarGlass",
            "V8_LampWhite": "CarHeadLED", "V8_LampRed": "CarTailLED", "V8_Badge": "CarBadge", "V8_Bronze": "CarBronze",
            "V8_Tyre": "CarTyre", "V8_Rim": "CarRim", "V8_Caliper": "CarCaliper", "V8_Interior": "CarInterior",
            "V8_Leather": "CarLeather", "V8_Screen": "CarScreen"}
# clear-coated finish for the dark engine-cover glass: colour, roughness under the coat, metallic
COATED = {"CarGlassCoat": ((0.004, 0.005, 0.006), 0.05, 0.0)}
V8_IN_PARTS = os.path.exists(os.path.join(SRC, "obsidian_v8_parts.json"))
NO_COLLISION = ("ShowroomGlow", "Ribbons", "CentreRing", "Roof", "Banners")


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
    ap.add_argument("--start", choices=("showroom", "keep"), default="showroom",
                    help="put the player start in front of the first showroom (default) or leave it where it is")
    ap.add_argument("--no-branding", action="store_true", help="showrooms only")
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
    n = 0
    for a in list(actors()):
        f = str(a.get_folder_path())
        if f == FOLDER or f.startswith(FOLDER + "/"):
            sub().destroy_actor(a)
            n += 1
    return n


# ---------------- import ----------------
def import_mesh(name, normals=False, clean=False):
    """clean: throw the old asset away first. A re-import over an asset keeps that asset's material slots, so a mesh
    whose materials changed (the car: many finishes then, one captured finish now) would keep its old ones."""
    fbx = os.path.join(SRC, f"{name}.fbx")
    if clean and EAL.does_asset_exist(f"{DEST}/Meshes/{name}"):
        if not EAL.delete_asset(f"{DEST}/Meshes/{name}"):
            warn(f"{name}: the old asset could not be removed; its old material slots may remain")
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
    if normals:   # the car: keep the smooth normals made in Blender
        setp(sm, "normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
        # Tangents: Unreal's own, each triangle counting equally. With MikkTSpace, or with area-weighted tangents,
        # the car's tiny triangles (the raised lettering, a few body slivers) come out with zero tangents; the import
        # then warns, and on a Mac a warning from a headless import opens the Message Log window and crashes the
        # editor. The car has no normal map, so the tangent method does not change its look.
        setp(sm, "normal_generation_method", unreal.FBXNormalGenerationMethod.BUILT_IN)
        setp(sm, "compute_weighted_normals", False)
    setp(task, "options", ui)
    tools().import_asset_tasks([task])
    mesh = EAL.load_asset(f"{DEST}/Meshes/{name}")
    if not mesh:
        raise RuntimeError(f"import failed: {fbx}")
    return mesh


def import_texture(name):
    task = unreal.AssetImportTask()
    for k, v in (("filename", os.path.join(SRC, f"{name}.png")), ("destination_path", f"{DEST}/Textures"),
                 ("destination_name", name), ("replace_existing", True), ("automated", True), ("save", True)):
        setp(task, k, v)
    tools().import_asset_tasks([task])
    tex = EAL.load_asset(f"{DEST}/Textures/{name}")
    if not tex:
        raise RuntimeError(f"import failed: {name}.png")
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


def expr(mat, cls, x, y, **props):
    e = MEL.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        setp(e, k, v)
    return e


def surface_master():
    if EAL.does_asset_exist(SURFACE_MASTER):
        return EAL.load_asset(SURFACE_MASTER)
    mat = fresh(f"{MAT}/M_Obs_Surface", unreal.Material, unreal.MaterialFactoryNew())
    c = expr(mat, unreal.MaterialExpressionVectorParameter, -400, 0, parameter_name="Color")
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for i, (pn, dv, prop) in enumerate((("Roughness", 0.5, unreal.MaterialProperty.MP_ROUGHNESS),
                                        ("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC))):
        s = expr(mat, unreal.MaterialExpressionScalarParameter, -400, 200 + 150 * i, parameter_name=pn, default_value=dv)
        MEL.connect_material_property(s, "", prop)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def glow_master():
    mat = fresh(f"{MAT}/M_Obs_Glow", unreal.Material, unreal.MaterialFactoryNew())
    c = expr(mat, unreal.MaterialExpressionVectorParameter, -600, 0, parameter_name="Color")
    s = expr(mat, unreal.MaterialExpressionScalarParameter, -600, 200, parameter_name="Strength", default_value=1.0)
    mul = expr(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(c, "", mul, "A")
    MEL.connect_material_expressions(s, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def chase_material():
    """Gold LED strip with light chasing along it: brightness = 0.55 + 0.45 sin(position - time)."""
    mat = fresh(f"{MAT}/M_Obs_LEDChase", unreal.Material, unreal.MaterialFactoryNew())
    wp = expr(mat, unreal.MaterialExpressionWorldPosition, -1200, 0)
    dirv = expr(mat, unreal.MaterialExpressionConstant3Vector, -1200, 150, constant=unreal.LinearColor(0.004, 0.004, 0.0, 0.0))
    dot = expr(mat, unreal.MaterialExpressionDotProduct, -1000, 50)
    MEL.connect_material_expressions(wp, "", dot, "A")
    MEL.connect_material_expressions(dirv, "", dot, "B")
    t = expr(mat, unreal.MaterialExpressionTime, -1200, 300)
    spd = expr(mat, unreal.MaterialExpressionConstant, -1200, 400, r=3.0)
    ts = expr(mat, unreal.MaterialExpressionMultiply, -1000, 300)
    MEL.connect_material_expressions(t, "", ts, "A")
    MEL.connect_material_expressions(spd, "", ts, "B")
    sb = expr(mat, unreal.MaterialExpressionSubtract, -800, 150)
    MEL.connect_material_expressions(dot, "", sb, "A")
    MEL.connect_material_expressions(ts, "", sb, "B")
    sn = expr(mat, unreal.MaterialExpressionSine, -650, 150)
    MEL.connect_material_expressions(sb, "", sn, "")
    amp = expr(mat, unreal.MaterialExpressionConstant, -650, 300, r=0.45)
    m1 = expr(mat, unreal.MaterialExpressionMultiply, -500, 150)
    MEL.connect_material_expressions(sn, "", m1, "A")
    MEL.connect_material_expressions(amp, "", m1, "B")
    base = expr(mat, unreal.MaterialExpressionConstant, -500, 300, r=0.55)
    ad = expr(mat, unreal.MaterialExpressionAdd, -350, 150)
    MEL.connect_material_expressions(m1, "", ad, "A")
    MEL.connect_material_expressions(base, "", ad, "B")
    col = expr(mat, unreal.MaterialExpressionConstant3Vector, -500, -100, constant=unreal.LinearColor(1.0, 0.62, 0.25, 1.0))
    st = expr(mat, unreal.MaterialExpressionConstant, -500, -200, r=10.0)
    cs = expr(mat, unreal.MaterialExpressionMultiply, -350, -100)
    MEL.connect_material_expressions(col, "", cs, "A")
    MEL.connect_material_expressions(st, "", cs, "B")
    out = expr(mat, unreal.MaterialExpressionMultiply, -200, 50)
    MEL.connect_material_expressions(cs, "", out, "A")
    MEL.connect_material_expressions(ad, "", out, "B")
    MEL.connect_material_property(out, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def screen_material(tex, name, strength, pan=0.0):
    """A lit screen showing a texture (signs, the LED wall, ribbon boards); pan > 0 scrolls it sideways."""
    mat = fresh(f"{MAT}/{name}", unreal.Material, unreal.MaterialFactoryNew())
    t = expr(mat, unreal.MaterialExpressionTextureSample, -600, 0, texture=tex)
    if pan:
        uv = expr(mat, unreal.MaterialExpressionTextureCoordinate, -1000, 0)
        p = expr(mat, unreal.MaterialExpressionPanner, -800, 0, speed_x=pan, speed_y=0.0)
        MEL.connect_material_expressions(uv, "", p, "Coordinate")
        MEL.connect_material_expressions(p, "", t, "UVs")
    k = expr(mat, unreal.MaterialExpressionConstant, -600, 250, r=strength)
    mul = expr(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(t, "RGB", mul, "A")
    MEL.connect_material_expressions(k, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    dim = expr(mat, unreal.MaterialExpressionConstant, -600, 350, r=0.2)
    bc = expr(mat, unreal.MaterialExpressionMultiply, -300, 300)
    MEL.connect_material_expressions(t, "RGB", bc, "A")
    MEL.connect_material_expressions(dim, "", bc, "B")
    MEL.connect_material_property(bc, "", unreal.MaterialProperty.MP_BASE_COLOR)
    r = expr(mat, unreal.MaterialExpressionConstant, -300, 450, r=0.3)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def glass(name, color, opacity):
    if name == "ObsGlass" and EAL.does_asset_exist(SUITE_GLASS):
        return EAL.load_asset(SUITE_GLASS)
    mat = fresh(f"{MAT}/M_{name}", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    for mode in ("TLM_SURFACE_PER_PIXEL_LIGHTING", "TLM_SURFACE"):
        if hasattr(unreal.TranslucencyLightingMode, mode):
            setp(mat, "translucency_lighting_mode", getattr(unreal.TranslucencyLightingMode, mode))
            break
    setp(mat, "two_sided", True)
    c = expr(mat, unreal.MaterialExpressionConstant3Vector, -400, 0, constant=unreal.LinearColor(*color, 1.0))
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for val, prop, y in ((opacity, unreal.MaterialProperty.MP_OPACITY, 150), (0.03, unreal.MaterialProperty.MP_ROUGHNESS, 250),
                         (1.0, unreal.MaterialProperty.MP_SPECULAR, 350)):
        k = expr(mat, unreal.MaterialExpressionConstant, -400, y, r=val)
        MEL.connect_material_property(k, "", prop)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def car_material():
    """The captured V8's whole finish on one material, from three textures: T_ObsV8_Base (colour), T_ObsV8_MRC
    (red metallic, green roughness, blue clear coat) and T_ObsV8_Glow (lamps). Clear-coat shading, so the paint has
    its mirror layer over the metallic black while the tyres, intakes and rims (coat 0) stay as they are."""
    base, glow = import_texture("T_ObsV8_Base"), import_texture("T_ObsV8_Glow")
    mrc = import_texture("T_ObsV8_MRC")
    setp(mrc, "srgb", False)
    setp(mrc, "compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
    EAL.save_loaded_asset(mrc)
    mat = fresh(f"{MAT}/M_Obs_CarCapture", unreal.Material, unreal.MaterialFactoryNew())
    tb = expr(mat, unreal.MaterialExpressionTextureSample, -800, 0, texture=base)
    # the sampler has to agree with how the texture ended up stored, or the material fails and shows the grey default
    ST = unreal.MaterialSamplerType
    try:
        linear = not mrc.get_editor_property("srgb")
        masks = linear and mrc.get_editor_property("compression_settings") == unreal.TextureCompressionSettings.TC_MASKS
    except Exception:
        linear = masks = False
    sampler = ST.SAMPLERTYPE_MASKS if masks else ST.SAMPLERTYPE_LINEAR_COLOR if linear else ST.SAMPLERTYPE_COLOR
    if not masks:
        warn("car: T_ObsV8_MRC did not take its mask settings; the finish will read a little off")
    tm = expr(mat, unreal.MaterialExpressionTextureSample, -800, 300, texture=mrc, sampler_type=sampler)
    tg = expr(mat, unreal.MaterialExpressionTextureSample, -800, 650, texture=glow)
    MEL.connect_material_property(tb, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(tm, "R", unreal.MaterialProperty.MP_METALLIC)
    coat, coat_rough = (getattr(unreal.MaterialProperty, n, None) for n in ("MP_CUSTOM_DATA0", "MP_CUSTOM_DATA1"))
    if coat is not None and coat_rough is not None:
        setp(mat, "shading_model", unreal.MaterialShadingModel.MSM_CLEAR_COAT)
        MEL.connect_material_property(tm, "G", unreal.MaterialProperty.MP_ROUGHNESS)
        MEL.connect_material_property(tm, "B", coat)
        cr = expr(mat, unreal.MaterialExpressionConstant, -500, 500, r=0.05)
        MEL.connect_material_property(cr, "", coat_rough)
    else:       # no clear-coat pins in this Unreal's Python: one glossy layer where the coat would be
        warn("car: clear coat is not reachable from Python here; using a single gloss layer")
        gloss = expr(mat, unreal.MaterialExpressionConstant, -650, 500, r=0.07)
        mix = expr(mat, unreal.MaterialExpressionLinearInterpolate, -450, 400)
        MEL.connect_material_expressions(tm, "G", mix, "A")
        MEL.connect_material_expressions(gloss, "", mix, "B")
        MEL.connect_material_expressions(tm, "B", mix, "Alpha")
        MEL.connect_material_property(mix, "", unreal.MaterialProperty.MP_ROUGHNESS)
    k = expr(mat, unreal.MaterialExpressionConstant, -800, 900, r=25.0)
    mul = expr(mat, unreal.MaterialExpressionMultiply, -500, 750)
    MEL.connect_material_expressions(tg, "RGB", mul, "A")
    MEL.connect_material_expressions(k, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    log("car: captured V8 finish (paint, glass, rims, lamps) from 3 textures")
    return mat


def coat_master():
    """Clear-coat car finish: Color, Roughness and Metallic for the layer under a mirror coat."""
    mat = fresh(f"{MAT}/M_Obs_CarCoat", unreal.Material, unreal.MaterialFactoryNew())
    c = expr(mat, unreal.MaterialExpressionVectorParameter, -400, 0, parameter_name="Color")
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    m = expr(mat, unreal.MaterialExpressionScalarParameter, -400, 350, parameter_name="Metallic", default_value=0.0)
    MEL.connect_material_property(m, "", unreal.MaterialProperty.MP_METALLIC)
    r = expr(mat, unreal.MaterialExpressionScalarParameter, -400, 200, parameter_name="Roughness", default_value=0.3)
    pins = [getattr(unreal.MaterialProperty, n, None) for n in ("MP_CUSTOM_DATA0", "MP_CUSTOM_DATA1")]
    if None not in pins:
        setp(mat, "shading_model", unreal.MaterialShadingModel.MSM_CLEAR_COAT)
        MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
        for val, pin, y in ((1.0, pins[0], 500), (0.05, pins[1], 600)):
            k = expr(mat, unreal.MaterialExpressionConstant, -400, y, r=val)
            MEL.connect_material_property(k, "", pin)
    else:       # no clear-coat pins in this Unreal's Python: one glossy layer where the coat would be
        warn("car: clear coat is not reachable from Python here; using a single gloss layer")
        k = expr(mat, unreal.MaterialExpressionConstant, -400, 500, r=0.07)
        MEL.connect_material_property(k, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def materials():
    master, glow = surface_master(), glow_master()
    signs = import_texture("T_Obsidian_Signs")
    out = {"ObsGlass": glass("ObsGlass", (0.6, 0.65, 0.7), 0.12), "CarGlass": glass("CarGlass", (0.01, 0.012, 0.015), 0.6),
           "ObsLightGold": chase_material(), "ObsScreen": screen_material(signs, "M_Obs_Screen", 2.5)}
    if os.path.exists(os.path.join(SRC, "T_ObsV8_Base.png")) and not V8_IN_PARTS:      # the one-piece captured car
        out["CarCapture"] = car_material()
    if os.path.exists(os.path.join(SRC, "T_Obsidian_Ribbon.png")):
        out["ObsRibbon"] = screen_material(import_texture("T_Obsidian_Ribbon"), "M_Obs_Ribbon", 3.0, pan=0.035)
    for slot, (col, rough, metal) in FINISHES.items():
        mi = fresh(f"{MAT}/MI_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, master)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
        MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
        EAL.save_loaded_asset(mi)
        out[slot] = mi
    for slot, (col, strength) in GLOWS.items():
        mi = fresh(f"{MAT}/MI_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, glow)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        MEL.set_material_instance_scalar_parameter_value(mi, "Strength", strength)
        EAL.save_loaded_asset(mi)
        out[slot] = mi
    if V8_IN_PARTS:
        coat = coat_master()
        for slot, (col, rough, metal) in COATED.items():
            mi = fresh(f"{MAT}/MI_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            MEL.set_material_instance_parent(mi, coat)
            MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
            MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
            MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
            EAL.save_loaded_asset(mi)
            out[slot] = mi
    for slot, finish in V8_PARTS.items():      # the V8's own slot names: the car in parts, or the cabin in the captured car
        if finish in out:
            out[slot] = out[finish]
    return out


def dress(comp, mesh, mats, only=None):
    """Materials by slot name. only: one material for every slot, whatever the slots are called."""
    for i, sl in enumerate(mesh.get_editor_property("static_materials")):
        nm = str(sl.get_editor_property("material_slot_name"))
        key = nm if nm in mats else max((k for k in mats if nm.startswith(k)), key=len, default=None)
        if only is not None:
            comp.set_material(i, only)
        elif key:
            comp.set_material(i, mats[key])
        else:
            warn(f"{mesh.get_name()}: no material for slot {nm}")


# ---------------- placing ----------------
def ue_loc(venue_loc, p):
    return unreal.Vector(venue_loc.x + p[0] * 100.0, venue_loc.y - p[1] * 100.0, venue_loc.z + p[2] * 100.0)


def place(mesh, label, loc, yaw_deg, mats, hard, folder=FOLDER, movable=False, only=None):
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, loc, unreal.Rotator(0.0, 0.0, -yaw_deg))
    a.set_actor_label(label)
    a.set_folder_path(folder)
    c = a.static_mesh_component
    setp(c, "mobility", unreal.ComponentMobility.MOVABLE if movable else unreal.ComponentMobility.STATIC)
    c.set_static_mesh(mesh)
    dress(c, mesh, mats, only)
    solid(c, hard)
    return a


def add_rotation(actor, deg_per_s):
    """A RotatingMovementComponent: the actor (and the car attached to it) turns when the game runs."""
    comp = None
    try:
        sds = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        root = sds.k2_gather_subobject_data_for_instance(actor)[0]
        params = unreal.AddNewSubobjectParams(parent_handle=root, new_class=unreal.RotatingMovementComponent,
                                              blueprint_context=None)
        handle, fail = sds.add_new_subobject(params)
        comp = unreal.SubobjectDataBlueprintFunctionLibrary.get_object(unreal.SubobjectDataBlueprintFunctionLibrary.get_data(handle))
        if not comp:
            warn(f"turntable: {fail}")
    except Exception as exc:
        warn(f"turntable: could not add rotation ({exc})")
    if comp:
        setp(comp, "rotation_rate", unreal.Rotator(0.0, 0.0, deg_per_s))
    return comp is not None


def spot(loc, target, label, cd, cone, shadows, folder):
    a = sub().spawn_actor_from_class(unreal.SpotLight, loc,
                                     unreal.MathLibrary.find_look_at_rotation(loc, target))
    a.set_actor_label(label)
    a.set_folder_path(folder)
    c = a.get_editor_property("spot_light_component")
    c.set_mobility(unreal.ComponentMobility.MOVABLE)
    for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", cd),
                 ("light_color", unreal.Color(255, 244, 228, 255)), ("outer_cone_angle", cone),
                 ("inner_cone_angle", cone * 0.55), ("attenuation_radius", 2400.0), ("source_radius", 6.0),
                 ("cast_shadows", shadows), ("volumetric_scattering_intensity", 0.0)):
        setp(c, k, v)


def showrooms(venue_loc, data, mats):
    meshes = {}
    skin = mats.get("CarCapture")       # the captured car's body wears one finish, made from its three textures
    car = import_mesh("SM_Obsidian_V8", normals=True, clean=skin is not None or V8_IN_PARTS)
    slots = [str(sl.get_editor_property("material_slot_name")) for sl in car.get_editor_property("static_materials")]
    # the captured car with a cabin (build_obsidian_reveal.py --cabin): its body slot, a see-through glass slot and the
    # cabin's own slots; each wears its finish by name, as the car in parts does
    cabin = skin is not None and len(slots) > 1
    if V8_IN_PARTS or cabin:            # on the mesh itself too, so it is never left on the grey default
        known = list(V8_PARTS) + ["CarCapture", "CarGlass"]
        for i, nm in enumerate(slots):
            key = max((k for k in known if nm.startswith(k) and k in mats), key=len, default=None)
            if key is None and skin is None:
                warn(f"car: no finish for slot {nm}")
                continue
            if key is None:
                warn(f"car: no finish for slot {nm}; it wears the body's")
            try:
                car.set_material(i, mats[key] if key else skin)
            except Exception as exc:
                warn(f"car: finish not set on the mesh ({exc})")
        EAL.save_loaded_asset(car)
        log(f"car: {'body, glass and cabin' if cabin else 'in parts'}, {len(slots)} finishes {slots}")
    elif skin is not None:
        for i in range(len(slots)):     # on the mesh itself too, so it is never left on the grey default
            try:
                car.set_material(i, skin)
            except Exception as exc:
                warn(f"car: finish not set on the mesh ({exc})")
        log(f"car: material slots {slots}, all wearing {skin.get_name()}")
    solid_mesh(car)
    table = import_mesh("SM_Obsidian_Turntable")
    solid_mesh(table)
    turning = 0
    for s in data["showrooms"]:
        h = f"_H{int(round(s['size_m'][2] * 10))}"
        for part in ("Showroom", "ShowroomGlow"):
            name = f"SM_Obsidian_{part}{h}"
            if name not in meshes:
                meshes[name] = import_mesh(name)
                if part == "Showroom":
                    solid_mesh(meshes[name])
            place(meshes[name], f"{s['id']}_{part}", ue_loc(venue_loc, s["origin_m"]), s["yaw_deg"], mats,
                  part == "Showroom", f"{FOLDER}/Showrooms")
        tt = place(table, f"{s['id']}_Turntable", ue_loc(venue_loc, s["turntable_m"]), s["yaw_deg"], mats, True,
                   f"{FOLDER}/Showrooms", movable=True)
        c = place(car, f"{s['id']}_ObsidianV8", ue_loc(venue_loc, s["car_m"]), s["yaw_deg"] - 35.0, mats, True,
                  f"{FOLDER}/Showrooms", movable=True, only=None if cabin else skin)
        c.attach_to_actor(tt, "", unreal.AttachmentRule.KEEP_WORLD, unreal.AttachmentRule.KEEP_WORLD,
                          unreal.AttachmentRule.KEEP_WORLD, False)
        turning += add_rotation(tt, s.get("rpm", 0.75) * 6.0)
        try:    # the paint's mirror layer shows the room around it, not the open sky
            cm = s["car_m"]
            rc0 = sub().spawn_actor_from_class(unreal.SphereReflectionCapture,
                                               ue_loc(venue_loc, (cm[0], cm[1], cm[2] + 1.7)))
            rc0.set_actor_label(f"{s['id']}_Reflections")
            rc0.set_folder_path(f"{FOLDER}/Showrooms/Lights")
            setp(rc0.get_editor_property("capture_component"), "influence_radius", 900.0)
        except Exception as exc:
            warn(f"showroom reflections: {exc}")
        L = s["lights"]
        tgt = ue_loc(venue_loc, L["target"])
        for k, p in enumerate(L["spots"]):
            spot(ue_loc(venue_loc, p), tgt, f"{s['id']}_Spot_{k}", 5000.0, 24.0, k < 2, f"{FOLDER}/Showrooms/Lights")
        r = sub().spawn_actor_from_class(unreal.RectLight, ue_loc(venue_loc, L["rect"]), unreal.Rotator(0.0, -90.0, 0.0))
        r.set_actor_label(f"{s['id']}_Halo")
        r.set_folder_path(f"{FOLDER}/Showrooms/Lights")
        rc = r.get_editor_property("rect_light_component")
        rc.set_mobility(unreal.ComponentMobility.MOVABLE)
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", 900.0), ("source_width", 700.0),
                     ("source_height", 500.0), ("attenuation_radius", 1600.0), ("cast_shadows", False),
                     ("light_color", unreal.Color(255, 248, 238, 255))):
            setp(rc, k, v)
        for k, p in enumerate(L["fills"]):
            f = sub().spawn_actor_from_class(unreal.PointLight, ue_loc(venue_loc, p))
            f.set_actor_label(f"{s['id']}_Fill_{k}")
            f.set_folder_path(f"{FOLDER}/Showrooms/Lights")
            fc = f.get_editor_property("point_light_component")
            fc.set_mobility(unreal.ComponentMobility.MOVABLE)
            for kk, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", 350.0),
                          ("attenuation_radius", 1400.0), ("source_radius", 60.0), ("cast_shadows", False),
                          ("light_color", unreal.Color(255, 240, 220, 255)), ("volumetric_scattering_intensity", 0.0)):
                setp(fc, kk, v)
        log(f"showroom: {s['name']}")
    log(f"showrooms: {len(data['showrooms'])}, the car turning on {turning} of them when you press Play")


def branding(venue_loc, mats):
    man = json.load(open(os.path.join(SRC, "obsidian_manifest.json")))
    n = 0
    for p in man["parts"]:
        if p.get("frame") != "venue":
            continue
        name = os.path.splitext(p["file"])[0]
        if not os.path.exists(os.path.join(SRC, p["file"])):
            continue
        mesh = import_mesh(name)
        hard = not any(w in name for w in NO_COLLISION)
        if hard:
            solid_mesh(mesh)
        a = place(mesh, name.replace("SM_", ""), unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z), 0.0, mats, hard,
                  f"{FOLDER}/Branding")
        if not hard:
            setp(a.static_mesh_component, "cast_shadow", False)
        n += 1
    b = json.load(open(DATA)).get("branding", {})
    log(f"branding: {n} parts: {b.get('ribbon_total_m', 0):,.0f} m of ribbon boards, the centre-board ring, the roof, "
        f"{len(b.get('monuments', []))} plaza monuments, {len(b.get('banners', []))} concourse banners")


def start_at_showroom(venue_loc, s):
    th = math.radians(s["yaw_deg"])
    ox, oy, oz = s["origin_m"]
    d = s["size_m"][0] + 9.0
    p = (ox + d * math.cos(th), oy + d * math.sin(th), oz + 1.0)
    for a in list(actors()):
        if isinstance(a, unreal.PlayerStart):
            sub().destroy_actor(a)
    ps = sub().spawn_actor_from_class(unreal.PlayerStart, ue_loc(venue_loc, p), unreal.Rotator(0.0, 0.0, -(s["yaw_deg"] + 180.0)))
    ps.set_actor_label("SV_PlayerStart_Obsidian")
    log(f"player start: on the concourse, facing the {s['name']}")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    seats = mesh_actor("SM_Stadium_Main_Seats")
    venue_loc = seats.get_actor_location() if seats else unreal.Vector(0, 0, 0)
    if not seats:
        warn("SM_Stadium_Main_Seats not found: placing Obsidian at the level origin")
    data = json.load(open(DATA))
    removed = clear_folder()
    if removed:
        log(f"rebuilding: {removed} old Obsidian actors removed")
    mats = materials()
    showrooms(venue_loc, data, mats)
    if not a.no_branding:
        branding(venue_loc, mats)
    if a.start == "showroom":
        start_at_showroom(venue_loc, data["showrooms"][0])
    les.save_current_level()
    log("Obsidian built: press Play")


main()
