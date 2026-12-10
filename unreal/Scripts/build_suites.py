"""The Patio suites: two stacked levels of real, sellable suites between the 200 and 300 levels (UE 5.3).

The venue model has no rooms there, only a flat facade (the "blurred" band). This puts the real thing in, built to
the scale of the real building's Level 4 and Level 5 Patio suites, from pipeline/production/build_suite_assets.py:
  - the bowl with that facade cut away (SM_Stadium_Main_Bowl_Suites) takes the place of the bowl; the original bowl
    actor is hidden and left in the level, so --restore puts everything back;
  - per level a fitted shell: balcony deck, floor-to-ceiling glass with an open sliding door, carpeted rooms, party
    walls, back wall with the suite door, back corridor, ceilings with light panels, fascia;
  - the furniture of every suite (bar with fridge and bottles, buffet, TVs, sofa, lounge chair, coffee table,
    high-tops, balcony stools, a restroom pod), instanced;
  - one soft ceiling light per suite and lit ceiling panels;
  - everything solid (glass too); furniture you bump into;
  - the player starts inside the best suite on Level 4, at the glass, facing the stage (--start floor keeps the
    floor start from make_walkable.py).
The suite list (ids, seats, guests, view score, price tier) is content/venues/stadium_main/suites.json.

Run headless with the Unreal Editor CLOSED, after make_walkable.py:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_suites.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"
Safe to re-run. --restore takes the suites out and gives the original bowl back.
"""
import argparse
import json
import math
import os
import shlex
import sys

import unreal

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/Suites")
INVENTORY = os.path.join(REPO, "content/venues/stadium_main/suites.json")
DEST = "/Game/Venues/Stadium_Main/Suites"
MAT = f"{DEST}/Materials"
SURFACE_MASTER = "/Game/Production/Materials/M_Prod_Surface"
FOLDER = "Venue/Suites"
ORIGINAL_BOWL = "SM_Stadium_Main_Bowl"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary

# opaque finishes: colour, roughness, metallic
FINISHES = {
    "Carpet":       ((0.060, 0.052, 0.048), 0.95, 0.0),   # dark patterned suite carpet
    "Tile":         ((0.42, 0.41, 0.39), 0.35, 0.0),      # corridor porcelain tile
    "Plaster":      ((0.62, 0.60, 0.56), 0.85, 0.0),      # warm white walls and ceilings
    "WoodVeneer":   ((0.20, 0.11, 0.055), 0.45, 0.0),     # walnut veneer: bar front, doors, rail
    "Stone":        ((0.70, 0.69, 0.66), 0.25, 0.0),      # quartz counters and tops
    "Upholstery":   ((0.085, 0.09, 0.10), 0.90, 0.0),     # charcoal fabric sofa
    "Leather":      ((0.10, 0.05, 0.025), 0.55, 0.0),     # cognac leather chairs and stools
    "BrushedSteel": ((0.55, 0.55, 0.56), 0.35, 1.0),      # mullions, legs, trims
    "Bottle":       ((0.08, 0.16, 0.06), 0.10, 0.0),
    "Mirror":       ((0.90, 0.90, 0.92), 0.02, 1.0),
    "Porcelain":    ((0.85, 0.85, 0.84), 0.20, 0.0),      # sinks, toilet, buffet dishes
    "Concrete":     ((0.30, 0.30, 0.29), 0.80, 0.0),      # balcony deck and slab edges
    "Fascia":       ((0.025, 0.025, 0.028), 0.55, 0.2),   # dark fascia bands between levels
    "Fixture":      ((0.012, 0.012, 0.014), 0.45, 0.3),   # TV bezels
    # the luxury fit-out, in the Obsidian store's black and gold
    "LuxWall":      ((0.050, 0.034, 0.024), 0.42, 0.0),   # smoked walnut wall panels
    "LuxGloss":     ((0.008, 0.008, 0.009), 0.12, 0.0),   # piano black: bar, back wall, cabinets
    "LuxMarble":    ((0.010, 0.010, 0.012), 0.06, 0.2),   # polished black marble: floors, tops
    "LuxCeiling":   ((0.020, 0.020, 0.022), 0.80, 0.0),   # dark ceiling behind the cream tray
    "Gold":         ((0.80, 0.58, 0.27), 0.30, 0.55),     # Obsidian gold trim (part metal: it reads without mirrors)
    "Velvet":       ((0.52, 0.47, 0.40), 0.92, 0.0),      # cream boucle: sofa, rug
    # backstage: the show's wardrobe (all black) and the merch cartons (pipeline/circulation/wardrobe.py)
    "WardrobeVelvet": ((0.010, 0.010, 0.012), 1.00, 0.0),
    "WardrobeSatin":  ((0.016, 0.016, 0.020), 0.20, 0.0),
    "WardrobeFur":    ((0.022, 0.021, 0.022), 1.00, 0.0),
    "Carton":         ((0.36, 0.25, 0.14), 0.90, 0.0),
}
# glowing: colour, strength (ceiling light panels, TV screens)
GLOWS = {"CeilingLight": ((1.0, 0.93, 0.82), 6.0), "Screen": ((0.10, 0.22, 0.45), 0.6),
         "CoveLight": ((1.0, 0.78, 0.50), 8.0)}
PROP_COLLISION = {"SM_Suite_TV": False}   # everything else you can bump into
SHOW_REEL = "/Game/Show/Media/MT_ShowLED"   # the show's produced video (build_show.py --led-reels makes it)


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
    ap.add_argument("--start", choices=("suite", "floor"), default="suite",
                    help="where Play starts you: inside the best Level 4 suite (default) or on the floor")
    ap.add_argument("--no-lights", action="store_true", help="skip the one light per suite (if the Mac struggles)")
    ap.add_argument("--restore", action="store_true", help="take the suites out and give the original bowl back")
    return ap.parse_args(argv)


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def actors():
    return sub().get_all_level_actors()


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def smt():
    try:
        s = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
        if s:
            return s
    except Exception:
        pass
    return unreal.EditorStaticMeshLibrary


def mesh_actor(exact, loose_skip=None):
    """The actor showing this mesh; with loose_skip, also a mesh whose name starts with it (an importer suffix) and
    contains none of those words."""
    loose = None
    for a in actors():
        if isinstance(a, unreal.StaticMeshActor):
            m = a.static_mesh_component.get_editor_property("static_mesh")
            if not m:
                continue
            n = m.get_name()
            if n == exact:
                return a
            if loose_skip is not None and n.startswith(exact) and not any(w in n for w in loose_skip):
                loose = loose or a
    return loose


def clear_folder():
    for a in list(actors()):
        f = str(a.get_folder_path())
        if f == FOLDER or f.startswith(FOLDER + "/"):
            sub().destroy_actor(a)


# ---------------- import ----------------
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
    tools().import_asset_tasks([task])
    mesh = EAL.load_asset(f"{DEST}/{name}")
    if not mesh:
        raise RuntimeError(f"import failed: {fbx}")
    return mesh


def solid_mesh(mesh):
    """The mesh's own triangles are its collision: exact for glass, door openings, counters, stairs."""
    try:
        bs = mesh.get_editor_property("body_setup")
        bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
        mesh.set_editor_property("body_setup", bs)
    except Exception as exc:
        warn(f"{mesh.get_name()}: complex collision not set ({exc}); adding a box")
        try:
            smt().add_simple_collisions(mesh, unreal.ScriptCollisionShapeType.BOX)
        except Exception as exc2:
            warn(f"{mesh.get_name()}: no collision ({exc2})")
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
    mat = fresh(f"{MAT}/M_Suite_Surface", unreal.Material, unreal.MaterialFactoryNew())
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
    mat = fresh(f"{MAT}/M_Suite_Glow", unreal.Material, unreal.MaterialFactoryNew())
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
    r = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 300)
    setp(r, "r", 0.2)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def glass_material():
    """Clear architectural glass: see-through, with reflections."""
    mat = fresh(f"{MAT}/M_Suite_Glass", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "used_with_instanced_static_meshes", True)
    setp(mat, "blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    for mode in ("TLM_SURFACE_PER_PIXEL_LIGHTING", "TLM_SURFACE"):
        if hasattr(unreal.TranslucencyLightingMode, mode):
            setp(mat, "translucency_lighting_mode", getattr(unreal.TranslucencyLightingMode, mode))
            break
    setp(mat, "two_sided", True)
    for v, prop, x in (((0.55, 0.62, 0.66), unreal.MaterialProperty.MP_BASE_COLOR, 0),):
        c = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -400, x)
        setp(c, "constant", unreal.LinearColor(*v, 1.0))
        MEL.connect_material_property(c, "", prop)
    for val, prop, y in ((0.14, unreal.MaterialProperty.MP_OPACITY, 150),
                         (0.04, unreal.MaterialProperty.MP_ROUGHNESS, 250),
                         (1.0, unreal.MaterialProperty.MP_SPECULAR, 350)):
        k = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, y)
        setp(k, "r", val)
        MEL.connect_material_property(k, "", prop)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    return mat


def feed_material():
    """The show on a screen: the show's produced multi-camera video (its LED reel), glowing. Not the live IMAG
    camera: filming the stadium a second time every frame is more than a Mac can draw. None until build_show.py
    --led-reels has made the reel (the screens then keep their plain glow; run this again after it)."""
    if not EAL.does_asset_exist(SHOW_REEL):
        log("screens: no show video yet (build_show.py --led-reels makes it): the TVs keep their plain glow")
        return None
    mat = fresh(f"{MAT}/M_Suite_ShowFeed", unreal.Material, unreal.MaterialFactoryNew())
    setp(mat, "used_with_instanced_static_meshes", True)
    t = MEL.create_material_expression(mat, unreal.MaterialExpressionTextureSample, -600, 0)
    reel = EAL.load_asset(SHOW_REEL)
    setp(t, "texture", reel)
    # a Media Texture is sampled as "External" (as "Linear Color" if it was made with its new-style output); with
    # the wrong type the material does not compile and the TVs show the engine's default checker
    kind = "SAMPLERTYPE_EXTERNAL"
    try:
        if reel.get_editor_property("new_style_output"):
            kind = "SAMPLERTYPE_LINEAR_COLOR"
    except Exception:
        pass
    kind = getattr(unreal.MaterialSamplerType, kind, None)
    if kind is not None:
        setp(t, "sampler_type", kind)
    k = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -600, 250)
    setp(k, "r", 1.6)
    mul = MEL.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 100)
    MEL.connect_material_expressions(t, "RGB", mul, "A")
    MEL.connect_material_expressions(k, "", mul, "B")
    MEL.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    b = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 300)
    setp(b, "r", 0.01)
    MEL.connect_material_property(b, "", unreal.MaterialProperty.MP_BASE_COLOR)
    r = MEL.create_material_expression(mat, unreal.MaterialExpressionConstant, -300, 450)
    setp(r, "r", 0.15)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.recompile_material(mat)
    EAL.save_loaded_asset(mat)
    log("screens: the TVs play the show's video (MT_ShowLED)")
    return mat


def materials():
    master, glow = surface_master(), glow_master()
    out = {"GlassClear": glass_material()}
    for slot, (col, rough, metal) in FINISHES.items():
        mi = fresh(f"{MAT}/MI_Suite_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, master)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
        MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
        EAL.save_loaded_asset(mi)
        out[slot] = mi
    for slot, (col, strength) in GLOWS.items():
        mi = fresh(f"{MAT}/MI_Suite_{slot}", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        MEL.set_material_instance_parent(mi, glow)
        MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        MEL.set_material_instance_scalar_parameter_value(mi, "Strength", strength)
        EAL.save_loaded_asset(mi)
        out[slot] = mi
    feed = feed_material()
    if feed:
        out["Screen"] = feed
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


# ---------------- placing ----------------
def spawn_mesh_actor(mesh, label, xf):
    a = sub().spawn_actor_from_class(unreal.StaticMeshActor, xf.translation, xf.rotation.rotator())
    a.set_actor_scale3d(xf.scale3d)
    a.set_actor_label(label)
    a.set_folder_path(FOLDER)
    c = a.static_mesh_component
    c.set_static_mesh(mesh)
    setp(c, "mobility", unreal.ComponentMobility.STATIC)
    return a


def bounds_gap(a, b):
    oa, ea = a.get_actor_bounds(False)
    ob, eb = b.get_actor_bounds(False)
    return max(abs(oa.x - ob.x), abs(oa.y - ob.y), abs(oa.z - ob.z), abs(ea.x - eb.x), abs(ea.y - eb.y), abs(ea.z - eb.z))


def bowl(old, venue_loc):
    """The cut bowl in the old bowl's place, wearing the old bowl's materials; the old one hidden, not deleted."""
    mesh = import_mesh(os.path.join(SRC, "SM_Stadium_Main_Bowl_Suites.fbx"), "SM_Stadium_Main_Bowl_Suites")
    solid_mesh(mesh)
    # the same transform as the bowl it replaces; if that does not line up (a different import route), the venue frame
    cands = [old.get_actor_transform(),
             unreal.Transform(unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z), unreal.Rotator(0, 0, 0), unreal.Vector(1, 1, 1))]
    best, best_gap = None, None
    for xf in cands:
        a = spawn_mesh_actor(mesh, "Venue_Bowl_Suites", xf)
        gap = bounds_gap(a, old)
        if best is None or gap < best_gap:
            if best:
                sub().destroy_actor(best)
            best, best_gap = a, gap
        else:
            sub().destroy_actor(a)
    if best_gap > 100.0:
        warn(f"the new bowl is {best_gap / 100:.1f} m off the old one: check it in the viewport")
    else:
        log(f"bowl: facade cut, lined up with the original within {best_gap:.0f} cm")
    # materials by slot name (fallback: same slot order: the cut copy keeps the original's slots)
    old_comp, new_comp = old.static_mesh_component, best.static_mesh_component
    old_names = [str(s.get_editor_property("material_slot_name")) for s in
                 old_comp.get_editor_property("static_mesh").get_editor_property("static_materials")]
    for i, s in enumerate(mesh.get_editor_property("static_materials")):
        nm = str(s.get_editor_property("material_slot_name"))
        j = old_names.index(nm) if nm in old_names else (i if i < len(old_names) else None)
        if j is not None:
            new_comp.set_material(i, old_comp.get_material(j))
    solid(new_comp)
    # the original: hidden in the editor and the game, not solid, kept for --restore
    setp(old_comp, "visible", False)
    old.set_actor_hidden_in_game(True)
    solid(old_comp, False)
    return best


def shells(venue_loc, man, mats):
    for p in man["parts"]:
        if p["frame"] != "venue":
            continue
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(SRC, p["file"]), name)
        solid_mesh(mesh)
        xf = unreal.Transform(unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z), unreal.Rotator(0, 0, 0), unreal.Vector(1, 1, 1))
        a = spawn_mesh_actor(mesh, name.replace("SM_Suite_", "Suites_"), xf)
        dress(a.static_mesh_component, mesh, mats, name)
        solid(a.static_mesh_component)
        _, e = a.get_actor_bounds(False)
        log(f"{name}: {p['tris']:,} triangles, {2 * e.x / 100:.0f} x {2 * e.y / 100:.0f} m")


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


def furniture(venue_loc, man, suites, mats):
    host = sub().spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z))
    host.set_actor_label("Suites_Furniture")
    host.set_folder_path(FOLDER)
    setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
    xfs = {}
    for s in suites:
        for f in s["furniture"]:
            x, y, z = f["pos_m"]
            xfs.setdefault(f["mesh"], []).append(unreal.Transform(unreal.Vector(x * 100.0, -y * 100.0, z * 100.0),
                                                                  unreal.Rotator(0.0, 0.0, -f["yaw_deg"]),
                                                                  unreal.Vector(1, 1, 1)))
    total = 0
    for p in man["parts"]:
        name = os.path.splitext(p["file"])[0]
        if p["frame"] != "own" or name not in xfs:
            continue
        mesh = import_mesh(os.path.join(SRC, p["file"]), name)
        hard = PROP_COLLISION.get(name, True)
        if hard:
            solid_mesh(mesh)
        comp = add_hism(host, name.replace("SM_Suite_", ""))
        comp.set_static_mesh(mesh)
        setp(comp, "mobility", unreal.ComponentMobility.STATIC)
        dress(comp, mesh, mats, name)
        solid(comp, hard)
        comp.add_instances(xfs[name], False)
        total += len(xfs[name])
    log(f"furniture: {total:,} pieces in {len(suites)} suites")


def suite_lights(venue_loc, suites):
    """One soft, shadowless light per suite, just under its ring pendant (the lit coves and panels carry the look;
    this fills the room: the walls and floor are dark now, so it is a little stronger)."""
    n = 0
    for s in suites:
        table = next((f for f in s["furniture"] if f["mesh"] == "SM_Suite_CoffeeTable"), None)
        if not table:
            continue
        x, y, z = table["pos_m"]
        loc = unreal.Vector(venue_loc.x + x * 100.0, venue_loc.y - y * 100.0, venue_loc.z + z * 100.0 + 225.0)
        a = sub().spawn_actor_from_class(unreal.PointLight, loc)
        a.set_actor_label(f"Suites_Light_{s['id']}")
        a.set_folder_path(f"{FOLDER}/Lights")
        c = a.get_editor_property("point_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", 170.0),
                     ("light_color", unreal.Color(255, 226, 190, 255)), ("attenuation_radius", 750.0),
                     ("source_radius", 60.0), ("cast_shadows", False), ("volumetric_scattering_intensity", 0.0)):
            setp(c, k, v)
        n += 1
    log(f"lights: {n} warm ceiling lights, one per suite")


def start_in_suite(venue_loc, suites):
    """Between the two high-tops at the glass of the best Level 4 suite, facing the field."""
    l4 = [s for s in suites if s["level"] == 4]
    best = max(l4, key=lambda s: s["viewScore"])
    tops = [f["pos_m"] for f in best["furniture"] if f["mesh"] == "SM_Suite_HighTop"]
    if len(tops) < 2:
        warn("no spot found in the suite for the player start")
        return
    x, y = (tops[0][0] + tops[1][0]) / 2, (tops[0][1] + tops[1][1]) / 2
    z = tops[0][2]
    cx, cy = best["centre_m"][0], best["centre_m"][1]       # the suite's seats, toward the field
    yaw = -math.degrees(math.atan2(cy - y, cx - x))
    for a in list(actors()):
        if isinstance(a, unreal.PlayerStart):
            sub().destroy_actor(a)
    ps = sub().spawn_actor_from_class(unreal.PlayerStart,
                                      unreal.Vector(venue_loc.x + x * 100.0, venue_loc.y - y * 100.0, venue_loc.z + z * 100.0 + 100.0),
                                      unreal.Rotator(0.0, 0.0, yaw))
    ps.set_actor_label("SV_PlayerStart_Suite")
    log(f"player start: suite {best['id']} ({best['priceTier']}, view {best['viewScore']}), at the glass, facing the stage")


def restore(old):
    clear_folder()
    if old:
        c = old.static_mesh_component
        setp(c, "visible", True)
        old.set_actor_hidden_in_game(False)
        solid(c)
    log("restored: suites removed, original bowl back (run make_walkable.py again for the floor player start)")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    old = mesh_actor(ORIGINAL_BOWL, ("Frame", "Suites"))
    if a.restore:
        restore(old)
        les.save_current_level()
        return
    if not old:
        raise RuntimeError(f"no actor shows {ORIGINAL_BOWL}: is this the Stadium_Main level?")
    seats = mesh_actor("SM_Stadium_Main_Seats")
    venue_loc = seats.get_actor_location() if seats else old.get_actor_location()
    man = json.load(open(os.path.join(SRC, "suites_manifest.json")))
    suites = json.load(open(INVENTORY))["suites"]
    clear_folder()
    mats = materials()
    bowl(old, venue_loc)
    shells(venue_loc, man, mats)
    furniture(venue_loc, man, suites, mats)
    if not a.no_lights:
        suite_lights(venue_loc, suites)
    if a.start == "suite":
        start_in_suite(venue_loc, suites)
    les.save_current_level()
    tiers = {}
    for s in suites:
        tiers[s["priceTier"]] = tiers.get(s["priceTier"], 0) + 1
    log(f"suites built: {len(suites)} Patio suites on Levels 4 and 5 ({', '.join(f'{v} {k}' for k, v in tiers.items())}), "
        f"{sum(s['guests'] for s in suites):,} guests. Press Play: you start in a suite.")


main()
