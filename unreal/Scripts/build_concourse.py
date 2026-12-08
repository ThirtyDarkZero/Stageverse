"""The concourse fit-out for Stadium_Main in Unreal (UE 5.3): colour, finishes, food and drink, signs, light, people.

Run headless with the Unreal Editor CLOSED, after pipeline/concourse/build_concourse_assets.py has written
unreal/SourceArt/Concourse/:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_concourse.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

  - Level 6 main concourse: polished concrete floor with a colour band per quadrant, painted wall with murals, colour
    wraps on the 72 columns, dark soffit with the duct, light lines and high bays; along the wall concession stands
    (seven brands), cocktail bars, restrooms, ATMs, water stations, bins; hanging wayfinding, poster totems, carts,
    planter benches, TV pairs.
  - 300 level view decks and the open-air 400 level: floor finish, lights, carts, bins, signs, totems.
  - Lights: one point light per fitting, no shadows (--no-lights to skip, --fewer-lights for every second one).
  - People: fans from the stadium crowd standing in the queues, at the bars and in groups (--no-people to skip).
    They need the crowd in the level (build_production.py --steps crowd); without it they are left out.
  - --start bar puts the player start on Level 6 by the first bar (default: leave it where it is).
Everything goes in the Outliner folder Venue/Concourse and is rebuilt on every run (safe to re-run).
"""
import argparse
import json
import math
import os
import random
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Concourse")
DEST = "/Game/Venues/Stadium_Main/Concourse"
MAT = f"{DEST}/Materials"
SURFACE_MASTER = "/Game/Production/Materials/M_Prod_Surface"
FOLDER = "Venue/Concourse"
CROWD_HOSTS = ("Prod_CrowdBowl", "Prod_CrowdFloor")
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
# ring meshes: thin finishes on top of the building's own (solid) slabs and walls
NO_COLLISION = ("SM_CC_L6_Floor", "SM_CC_L6_Wall", "SM_CC_L6_Ceiling", "SM_CC_L6_Columns", "SM_CC_L6_LED", "SM_CC_L300_Decks")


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
    ap.add_argument("--no-lights", action="store_true", help="no concourse lights (the signs and lamps still glow)")
    ap.add_argument("--fewer-lights", action="store_true", help="every second light, twice as bright (lighter on the GPU)")
    ap.add_argument("--no-people", action="store_true", help="no fans on the concourses")
    ap.add_argument("--start", choices=("keep", "bar"), default="keep",
                    help="bar: put the player start on Level 6 by the first bar")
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


def lin(c):
    """sRGB 0-255 -> linear."""
    return tuple(((v / 255.0) / 12.92 if v / 255.0 < 0.04045 else ((v / 255.0 + 0.055) / 1.055) ** 2.4) for v in c)


# ---------------- import ----------------
def import_mesh(name):
    fbx = os.path.join(SRC, f"{name}.fbx")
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


def const(mat, val, prop, y):
    k = expr(mat, unreal.MaterialExpressionConstant, -300, y, r=val)
    MEL.connect_material_property(k, "", prop)


def finish(mat):
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def surface_master():
    if EAL.does_asset_exist(SURFACE_MASTER):
        return EAL.load_asset(SURFACE_MASTER)
    mat = fresh(f"{MAT}/M_CC_Surface", unreal.Material, unreal.MaterialFactoryNew())
    c = expr(mat, unreal.MaterialExpressionVectorParameter, -400, 0, parameter_name="Color")
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for i, (pn, dv, prop) in enumerate((("Roughness", 0.5, unreal.MaterialProperty.MP_ROUGHNESS),
                                        ("Metallic", 0.0, unreal.MaterialProperty.MP_METALLIC))):
        s = expr(mat, unreal.MaterialExpressionScalarParameter, -400, 200 + 150 * i, parameter_name=pn, default_value=dv)
        MEL.connect_material_property(s, "", prop)
    return finish(mat)


def glow_master():
    mat = fresh(f"{MAT}/M_CC_Glow", unreal.Material, unreal.MaterialFactoryNew())
    c = expr(mat, unreal.MaterialExpressionVectorParameter, -600, 0, parameter_name="Color")
    s = expr(mat, unreal.MaterialExpressionScalarParameter, -600, 200, parameter_name="Strength", default_value=1.0)
    mul = expr(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(c, "", mul, "A")
    MEL.connect_material_expressions(s, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    return finish(mat)


def textured(name, tex, tile_m, rough, metal, tint):
    """A tiling finish: the meshes carry 1 UV = 1 m, so the texture repeats every tile_m metres."""
    mat = fresh(f"{MAT}/M_{name}", unreal.Material, unreal.MaterialFactoryNew())
    uv = expr(mat, unreal.MaterialExpressionTextureCoordinate, -1000, 0, u_tiling=1.0 / tile_m, v_tiling=1.0 / tile_m)
    t = expr(mat, unreal.MaterialExpressionTextureSample, -750, 0, texture=tex)
    MEL.connect_material_expressions(uv, "", t, "UVs")
    c = expr(mat, unreal.MaterialExpressionConstant3Vector, -750, 250, constant=unreal.LinearColor(*tint, 1.0))
    mul = expr(mat, unreal.MaterialExpressionMultiply, -450, 100)
    MEL.connect_material_expressions(t, "RGB", mul, "A")
    MEL.connect_material_expressions(c, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_BASE_COLOR)
    const(mat, rough, unreal.MaterialProperty.MP_ROUGHNESS, 400)
    const(mat, metal, unreal.MaterialProperty.MP_METALLIC, 500)
    return finish(mat)


def sheet(name, tex, strength, rough, screen):
    """A sign from a texture sheet. screen: a lit display (mostly emissive); otherwise a print that takes the light."""
    mat = fresh(f"{MAT}/M_{name}", unreal.Material, unreal.MaterialFactoryNew())
    t = expr(mat, unreal.MaterialExpressionTextureSample, -600, 0, texture=tex)
    k = expr(mat, unreal.MaterialExpressionConstant, -600, 250, r=strength)
    mul = expr(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(t, "RGB", mul, "A")
    MEL.connect_material_expressions(k, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    if screen:
        dim = expr(mat, unreal.MaterialExpressionConstant, -600, 350, r=0.2)
        bc = expr(mat, unreal.MaterialExpressionMultiply, -300, 300)
        MEL.connect_material_expressions(t, "RGB", bc, "A")
        MEL.connect_material_expressions(dim, "", bc, "B")
        MEL.connect_material_property(bc, "", unreal.MaterialProperty.MP_BASE_COLOR)
    else:
        MEL.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    const(mat, rough, unreal.MaterialProperty.MP_ROUGHNESS, 450)
    return finish(mat)


def led(name, tex, strength, pan):
    """A moving LED surface: the texture scrolls along its length (pan = runs of the texture a second) and glows."""
    mat = fresh(f"{MAT}/M_{name}", unreal.Material, unreal.MaterialFactoryNew())
    uv = expr(mat, unreal.MaterialExpressionTextureCoordinate, -1100, 0)
    p = expr(mat, unreal.MaterialExpressionPanner, -850, 0, speed_x=pan, speed_y=0.0)
    MEL.connect_material_expressions(uv, "", p, "Coordinate")
    t = expr(mat, unreal.MaterialExpressionTextureSample, -600, 0, texture=tex)
    MEL.connect_material_expressions(p, "", t, "UVs")
    for k, prop, y in ((strength, unreal.MaterialProperty.MP_EMISSIVE_COLOR, 100), (0.15, unreal.MaterialProperty.MP_BASE_COLOR, 300)):
        c = expr(mat, unreal.MaterialExpressionConstant, -600, y + 150, r=k)
        mul = expr(mat, unreal.MaterialExpressionMultiply, -300, y)
        MEL.connect_material_expressions(t, "RGB", mul, "A")
        MEL.connect_material_expressions(c, "", mul, "B")
        MEL.connect_material_property(mul, "", prop)
    const(mat, 0.35, unreal.MaterialProperty.MP_ROUGHNESS, 600)
    return finish(mat)


def glass(name, color, opacity):
    mat = fresh(f"{MAT}/M_{name}", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    for mode in ("TLM_SURFACE_PER_PIXEL_LIGHTING", "TLM_SURFACE"):
        if hasattr(unreal.TranslucencyLightingMode, mode):
            setp(mat, "translucency_lighting_mode", getattr(unreal.TranslucencyLightingMode, mode))
            break
    setp(mat, "two_sided", True)
    c = expr(mat, unreal.MaterialExpressionConstant3Vector, -400, 0, constant=unreal.LinearColor(*color, 1.0))
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    const(mat, opacity, unreal.MaterialProperty.MP_OPACITY, 150)
    const(mat, 0.03, unreal.MaterialProperty.MP_ROUGHNESS, 250)
    const(mat, 1.0, unreal.MaterialProperty.MP_SPECULAR, 350)
    return finish(mat)


def materials(table):
    """The manifest's material table (one row per slot name) -> Unreal materials."""
    master, glow = surface_master(), glow_master()
    tex = {}
    out = {}
    for slot, m in table.items():
        k = m["kind"]
        if "tex" in m and m["tex"] not in tex:
            tex[m["tex"]] = import_texture(m["tex"])
        if k == "flat":
            mi = fresh(f"{MAT}/MI_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            MEL.set_material_instance_parent(mi, master)
            MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*lin(m["color"]), 1.0))
            MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", m["rough"])
            MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", m["metal"])
            EAL.save_loaded_asset(mi)
            out[slot] = mi
        elif k == "glow":
            mi = fresh(f"{MAT}/MI_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
            MEL.set_material_instance_parent(mi, glow)
            MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*lin(m["color"]), 1.0))
            MEL.set_material_instance_scalar_parameter_value(mi, "Strength", m["strength"])
            EAL.save_loaded_asset(mi)
            out[slot] = mi
        elif k == "glass":
            out[slot] = glass(slot, lin(m["color"]), m["opacity"])
        elif k == "tex":
            out[slot] = textured(slot, tex[m["tex"]], m["tile_m"], m["rough"], m["metal"], lin(m["color"]))
        elif k == "led":
            out[slot] = led(slot, tex[m["tex"]], m["strength"], m["pan"])
        elif k in ("screen", "print"):
            out[slot] = sheet(slot, tex[m["tex"]], m["strength"], m.get("rough", 0.3), k == "screen")
        else:
            warn(f"material {slot}: unknown kind {k}")
    log(f"materials: {len(out)} ({len(tex)} textures)")
    return out


def dress(comp, mesh, mats):
    for i, sl in enumerate(mesh.get_editor_property("static_materials")):
        nm = str(sl.get_editor_property("material_slot_name"))
        key = nm if nm in mats else max((k for k in mats if nm.startswith(k)), key=len, default=None)
        if key:
            comp.set_material(i, mats[key])
        else:
            warn(f"{mesh.get_name()}: no material for slot {nm}")


# ---------------- placing ----------------
def ue_loc(venue_loc, p):
    return unreal.Vector(venue_loc.x + p[0] * 100.0, venue_loc.y - p[1] * 100.0, venue_loc.z + p[2] * 100.0)


def level_folder(z):
    return "Level6" if z < 36.0 else "Level300" if z < 44.0 else "Level400"


def place(mesh, label, loc, yaw_deg, mats, hard, folder, shadows=True):
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, loc, unreal.Rotator(0.0, 0.0, -yaw_deg))
    a.set_actor_label(label)
    a.set_folder_path(folder)
    c = a.static_mesh_component
    setp(c, "mobility", unreal.ComponentMobility.STATIC)
    c.set_static_mesh(mesh)
    dress(c, mesh, mats)
    solid(c, hard)
    if not shadows:
        setp(c, "cast_shadow", False)
    return a


def fit_out(venue_loc, man, mats):
    meshes = {}
    for p in man["parts"]:
        name = os.path.splitext(p["file"])[0]
        meshes[name] = import_mesh(name)
        if name not in NO_COLLISION:
            solid_mesh(meshes[name])
        if p["frame"] == "venue":
            place(meshes[name], name.replace("SM_CC_", "CC_"), unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z), 0.0,
                  mats, False, f"{FOLDER}/Shell", shadows=False)
    count = {}
    for i, p in enumerate(man["placements"]):
        kind = p["mesh"].replace("SM_CC_", "")
        count[kind] = count.get(kind, 0) + 1
        label = p.get("id") or f"CC_{kind}_{count[kind]:03d}"
        place(meshes[p["mesh"]], label if label.startswith("CC_") else f"CC_{label}_{kind}", ue_loc(venue_loc, p["pos_m"]),
              p["yaw_deg"], mats, bool(p.get("solid", True)), f"{FOLDER}/{level_folder(p['pos_m'][2])}")
    stands = sum(v for k, v in count.items() if k.startswith("Concession"))
    log(f"fit-out: {len(man['parts'])} meshes, {len(man['placements'])} placed: {stands} concession stands, "
        f"{count.get('Bar', 0)} bars, {count.get('Restroom', 0)} restrooms, "
        f"{sum(v for k, v in count.items() if k.startswith('Kiosk'))} carts, "
        f"{sum(v for k, v in count.items() if k.startswith('Way'))} wayfinding signs, "
        f"{sum(v for k, v in count.items() if k.startswith('Totem'))} poster totems")


def lights(venue_loc, man, fewer):
    rows = man["lights"][::2] if fewer else man["lights"]
    for i, L in enumerate(rows):
        a = sub().spawn_actor_from_class(unreal.PointLight, ue_loc(venue_loc, L["pos_m"]))
        a.set_actor_label(f"CC_Light_{i:03d}")
        a.set_folder_path(f"{FOLDER}/Lights/{level_folder(L['pos_m'][2])}")
        c = a.get_editor_property("point_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        col = L["color"]
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", L["cd"] * (2.0 if fewer else 1.0)),
                     ("attenuation_radius", L["radius_m"] * 100.0 * (1.3 if fewer else 1.0)), ("source_radius", 20.0),
                     ("cast_shadows", False), ("light_color", unreal.Color(int(col[0]), int(col[1]), int(col[2]), 255)),
                     ("volumetric_scattering_intensity", 0.0)):
            setp(c, k, v)
    log(f"lights: {len(rows)} point lights, no shadows" + (" (every second one, brighter)" if fewer else ""))


# ---------------- people ----------------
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


def crowd_fans():
    """The fans already in the level: (mesh, [materials]) per crowd component of the bowl or floor crowd."""
    out, seen = [], set()
    for a in actors():
        if a.get_actor_label() not in CROWD_HOSTS:
            continue
        try:
            comps = a.get_components_by_class(unreal.HierarchicalInstancedStaticMeshComponent)
        except Exception as exc:
            warn(f"crowd: could not read {a.get_actor_label()} ({exc})")
            continue
        for c in comps:
            mesh = c.get_editor_property("static_mesh")
            if not mesh or mesh.get_name() in seen:
                continue
            seen.add(mesh.get_name())
            out.append((mesh, [c.get_material(i) for i in range(c.get_num_materials())]))
    return out


def people(venue_loc, man):
    fans = crowd_fans()
    if not fans:
        log("people: no crowd in this level yet (build_production.py --steps crowd), so the concourses stay empty")
        return
    host = sub().spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z))
    host.set_actor_label("CC_Fans")
    host.set_folder_path(f"{FOLDER}/People")
    setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
    rng = random.Random(606)
    buckets = [[] for _ in fans]
    for x, y, z, yaw in man["people"]:
        sc = rng.uniform(0.95, 1.05)
        # the fan mesh faces +Y; yaw is the way the person faces in the venue frame (Unreal yaw = -venue yaw)
        buckets[rng.randrange(len(fans))].append(
            unreal.Transform(unreal.Vector(x * 100.0, -y * 100.0, z * 100.0), unreal.Rotator(0.0, 0.0, -yaw - 90.0),
                             unreal.Vector(sc, sc, sc)))
    n = 0
    for (mesh, mats), xf in zip(fans, buckets):
        if not xf:
            continue
        comp = add_instanced_component(host, f"CCFans_{mesh.get_name()}")
        comp.set_static_mesh(mesh)
        setp(comp, "mobility", unreal.ComponentMobility.STATIC)
        setp(comp, "cast_shadow", False)
        try:
            comp.set_collision_profile_name("NoCollision")
        except Exception:
            pass
        for i, m in enumerate(mats):
            if m:
                comp.set_material(i, m)
        comp.add_instances(xf, False)
        n += len(xf)
    log(f"people: {n} fans on the concourses, from {len(fans)} of the crowd's people (they move with the crowd)")


def start_at_bar(venue_loc, man):
    bar = next((p for p in man["placements"] if p["mesh"] == "SM_CC_Bar"), None)
    if not bar:
        return
    th = math.radians(bar["yaw_deg"])
    x, y, z = bar["pos_m"]
    p = (x + 13.0 * math.cos(th), y + 13.0 * math.sin(th), z + 1.0)
    for a in list(actors()):
        if isinstance(a, unreal.PlayerStart):
            sub().destroy_actor(a)
    ps = sub().spawn_actor_from_class(unreal.PlayerStart, ue_loc(venue_loc, p), unreal.Rotator(0.0, 0.0, -(bar["yaw_deg"] + 180.0)))
    ps.set_actor_label("SV_PlayerStart_Concourse")
    log("player start: on the Level 6 concourse, facing the first bar")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    seats = mesh_actor("SM_Stadium_Main_Seats")
    venue_loc = seats.get_actor_location() if seats else unreal.Vector(0, 0, 0)
    if not seats:
        warn("SM_Stadium_Main_Seats not found: placing the concourse at the level origin")
    man = json.load(open(os.path.join(SRC, "concourse_manifest.json")))
    removed = clear_folder()
    if removed:
        log(f"rebuilding: {removed} old concourse actors removed")
    mats = materials(man["materials"])
    fit_out(venue_loc, man, mats)
    if not a.no_lights:
        lights(venue_loc, man, a.fewer_lights)
    if not a.no_people:
        people(venue_loc, man)
    if a.start == "bar":
        start_at_bar(venue_loc, man)
    les.save_current_level()
    log("concourse built: press Play")


main()
