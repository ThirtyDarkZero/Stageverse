"""The stadium production (UE 5.3): the show floor, the bowl seats and every LED in the building.

Run headless with the Unreal Editor CLOSED, after build_stage_kit.py --floor has laid the sub-floor:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_production.py
      --kit <repo>/content/stages/stadium/stadium_horizon.json --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

Step "floor" (pipeline/production/build_floor_assets.py):
  - imports the floor hardware modelled by pipeline/production/build_floor_assets.py (folding chairs, barricade,
    front of house, camera riser, ADA platforms) and the black drapes over the killed seats;
  - builds real materials for them (white plastic, steel, aluminium, black deck, tent fabric, drape, consoles) and the
    grey turf-protection floor panels, tiled by world position so they never stretch;
  - places everything in the venue frame under the Outliner folder Show/Production/<stageKit>, and removes the old
    greybox barricade.
Step "bowl" (pipeline/production/build_bowl_assets.py):
  - a real stadium seat (pan folded up, standard, armrest, cup holder; three LODs) instanced on every one of the
    128,316 seats in seats.json, one instanced component per tier; the venue's own merged seat mesh is hidden;
  - M_Prod_LED: a real LED wall material (pixel grid with black faceplate that blends out with distance so it never
    shimmers, show graphics that change look every 8 bars, and the live camera picture in camera windows);
  - LED faces on every ribbon board round the bowl, both faces of the centre-hung sky board (a camera window at each
    end and side, inside and out) and the stage columns and IMAG towers (their greybox boxes become black cabinets);
  - the IMAG camera (Prod_IMAG_Camera -> RT_IMAG) keyed into the built show to follow the performer all night.
Step "steel" (pipeline/production/build_steel_assets.py):
  - truss backbones with rakers and ballast behind every LED column, IMAG towers carrying the side PA, main PA wings
    with main and flown sub hangs, delay / follow-spot towers, chain motors, lip fills, pleated deck skirts, edge
    tape, cable ramps; the kit's greybox LED and truss boxes are hidden; seats the steel stands on come out of the
    house (and are covered black).
Safe to re-run: it rebuilds the Show/Production/<stageKit> folder.
Options: --steps floor,bowl,steel (default all); --nanite builds Nanite meshes (Windows PC / Apple silicon), off for the
Intel Mac; --seat-shadows lets the 128k seats cast shadows (off: too heavy for the Mac).
Each property set is guarded so an engine-version difference logs a warning instead of stopping the build.
"""
import argparse
import json
import os
import shlex
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sv_imag  # noqa: E402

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
    "SeatPlastic":  ((0.028, 0.028, 0.030), 0.42, 0.0),   # charcoal moulded seat
    "SeatFrame":    ((0.045, 0.045, 0.048), 0.35, 0.8),   # black powder-coated cast standard
    "SteelBlack":   ((0.020, 0.020, 0.022), 0.45, 0.6),   # black-painted LED backbones, bases, IMAG towers
    "Ballast":      ((0.35, 0.35, 0.34), 0.85, 0.0),      # concrete blocks / water ballast
    "Chain":        ((0.30, 0.30, 0.30), 0.40, 1.0),
    "Motor":        ((0.030, 0.030, 0.035), 0.50, 0.3),   # chain hoists, follow-spot bodies
    "PABox":        ((0.012, 0.012, 0.012), 0.75, 0.0),   # textured black loudspeaker paint
    "PAGrille":     ((0.030, 0.030, 0.032), 0.40, 0.7),   # perforated steel grilles, vent panels
    "Skirt":        ((0.008, 0.008, 0.008), 0.95, 0.0),   # black wool serge
    "Tape":         ((0.85, 0.85, 0.82), 0.60, 0.0),      # white edge tape
    "CableRamp":    ((0.55, 0.42, 0.02), 0.60, 0.0),      # yellow cable ramp lids
}
# M_Prod_LED instances: pixels per metre (LED pitch), brightness under the night exposure
LEDS = {
    "Ribbon":   {"Pitch": 62.5, "Bright": 0.9, "FeedGain": 0.45},   # 16 mm ribbon boards
    "SkyBoard": {"Pitch": 40.0, "Bright": 1.0, "FeedGain": 0.45},   # 25 mm centre-hung board, read from 60 m+
    "Stage":    {"Pitch": 100.0, "Bright": 1.0, "FeedGain": 0.45},  # 10 mm touring panels
    # FeedGain: the camera picture is already a finished (tone-mapped) image; at full gain the night exposure
    # clipped it to white on Rob's Mac (2026-11-30), so it runs at 0.45
}
LED_HLSL = r"""
// UV0 metres along / up the face, UV1.x 0..1 round the bowl, UV1.y face height (m), UV2 camera picture coords
float2 p = UV0;
float ring = UV1.x;
float H = max(UV1.y, 0.2);
float beat = T * BPM / 60.0;
float pulse = exp(-frac(beat) * 5.0);
float3 L0, L1, L2, L3;
{   // chevrons racing round the bowl, every fourth one white
    float k = p.x / (H * 1.6) + abs(p.y / H - 0.5) * 0.9 - beat * 0.5;
    float c = frac(k);
    float a = smoothstep(0.0, 0.06, c) * (1.0 - smoothstep(0.38, 0.46, c));
    float3 tint = lerp(Red, Paste, step(0.74, frac(floor(k) / 4.0)));
    L0 = tint * a * (0.55 + 0.45 * pulse) + Red * 0.01;
}
{   // comet chase: one lap of the building every 4 bars, three echoes
    float d = frac(ring - beat / 16.0);
    float tail = exp(-d * 30.0) + exp(-(1.0 - d) * 400.0);
    float e = frac(ring * 3.0 + beat / 8.0);
    L1 = Ice * (0.012 + 1.6 * tail) + Ice * 0.25 * exp(-e * 25.0);
}
{   // flowing wave lines
    float y = p.y / H - 0.5;
    float w = 0.28 * sin(p.x * 0.35 - beat * 1.5708) + 0.1 * sin(p.x * 0.11 + beat * 0.4);
    float l1 = 1.0 - smoothstep(0.0, 0.07, abs(y - w));
    float l2 = 1.0 - smoothstep(0.0, 0.05, abs(y + w * 0.7));
    L2 = Ice * l1 * (0.7 + 0.5 * pulse) + Red * l2 * 0.8;
}
{   // sparkle field on the beat
    float2 cell = floor(p * float2(3.0, 3.0));
    float r = frac(sin(dot(cell, float2(12.9898, 78.233))) * 43758.5453);
    float on = step(0.9, frac(r + floor(beat * 2.0) * 0.6180339));
    L3 = Paste * on * (0.4 + 0.8 * pulse) + Ice * 0.006;
}
// a new look every 8 bars, cross-faded over one beat; Look >= 0 holds one look (for cues)
float blk = floor(beat / 32.0);
float cur = (Look >= 0.0) ? clamp(floor(Look), 0.0, 3.0) : fmod(blk, 4.0);
float prv = (Look >= 0.0) ? cur : fmod(blk + 3.0, 4.0);
float3 A = (prv < 0.5) ? L0 : ((prv < 1.5) ? L1 : ((prv < 2.5) ? L2 : L3));
float3 B = (cur < 0.5) ? L0 : ((cur < 1.5) ? L1 : ((cur < 2.5) ? L2 : L3));
float3 col = lerp(A, B, saturate(frac(beat / 32.0) * 32.0));
// live camera picture inside a camera window
if (FeedOn > 0.5 && UV2.x >= 0.0 && UV2.x <= 1.0 && UV2.y >= 0.0 && UV2.y <= 1.0) {
    col = Feed * FeedGain;
}
// LED pixels: square dies (60% of the pitch) on a black faceplate; when a pixel is smaller than a screen pixel the
// grid is averaged out so distant screens never shimmer
float2 g = p * Pitch;
float2 fw = max(fwidth(g), 1e-4);
float2 q = abs(frac(g) - 0.5);
float2 m = 1.0 - smoothstep(0.30 - fw, 0.30 + fw, q);
float die = m.x * m.y;
float far = saturate(max(fw.x, fw.y) * 1.5 - 0.3);
float mask = lerp(die * 2.6, 1.0, far);
return col * Bright * mask;
"""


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
    ap.add_argument("--steps", default="floor,bowl,steel", help="comma list: floor, bowl, steel")
    ap.add_argument("--seat-shadows", action="store_true")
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
    setp(mat, "used_with_instanced_static_meshes", True)  # the bowl seats are instanced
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


# ---------------- bowl: seats ----------------
def static_mesh_tools():
    # In the UE 5.3 commandlet get_editor_subsystem(StaticMeshEditorSubsystem) returns None instead of raising,
    # so fall back to the older EditorStaticMeshLibrary (same functions) on None too.
    try:
        smt = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    except Exception:
        smt = None
    return smt or getattr(unreal, "EditorStaticMeshLibrary", None)


def seat_mesh(src, bm, dest):
    """The stadium seat with hand-made LODs (auto-reduced LODs if the import of a LOD file is not available)."""
    smt = static_mesh_tools()
    mesh = import_mesh(os.path.join(src, bm["seat"]["LOD0"]["file"]), "SM_Prod_StadiumSeat", dest, False)
    try:  # LOD1 beyond ~30 m, LOD2 beyond ~90 m
        opts = unreal.EditorScriptingMeshReductionOptions()
        setp(opts, "auto_compute_lod_screen_size", False)
        rs = []
        for pct, size in ((1.0, 1.0), (0.3, 0.03), (0.08, 0.01)):
            r = unreal.EditorScriptingMeshReductionSettings()
            setp(r, "percent_triangles", pct)
            setp(r, "screen_size", size)
            rs.append(r)
        setp(opts, "reduction_settings", rs)
        smt.set_lods(mesh, opts)
        log("seat: 3 LODs")
    except Exception as exc:
        warn(f"seat LODs not set ({exc}); one LOD only")
        return mesh
    for lod in (1, 2):
        try:  # replace the auto-reduced LODs with the modelled ones, and stop the reducer touching them
            smt.import_lod(mesh, lod, os.path.join(src, bm["seat"][f"LOD{lod}"]["file"]))
            rset = smt.get_lod_reduction_settings(mesh, lod)
            setp(rset, "percent_triangles", 1.0)
            smt.set_lod_reduction_settings(mesh, lod, rset)
        except Exception as exc:
            warn(f"seat LOD{lod}: kept the auto-reduced version ({exc})")
    unreal.EditorAssetLibrary.save_loaded_asset(mesh)
    return mesh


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


def bowl_seats(folder, venue_loc, mesh, mats, shadows, tread_cm):
    seats = json.load(open(os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/seats.json")))
    host = sub().spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z))
    host.set_actor_label("Prod_BowlSeats")
    host.set_folder_path(folder)
    setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
    tiers, skipped = {}, 0
    kills = structure_kills()
    for sec in seats["sections"]:
        out = set(kills.get(sec["id"], []))
        skipped += len(out)
        tiers.setdefault(sec["tier"], []).extend(st for k, st in enumerate(sec["seats"]) if k not in out)
    if skipped:
        log(f"seats: {skipped:,} taken out where the stage and steel stand")
    slots = [str(sl.get_editor_property("material_slot_name")) for sl in mesh.get_editor_property("static_materials")]
    total = 0
    for tier, rows in tiers.items():
        comp = add_instanced_component(host, "Seats_" + tier.replace(" ", ""))
        comp.set_static_mesh(mesh)
        setp(comp, "mobility", unreal.ComponentMobility.STATIC)
        setp(comp, "cast_shadow", bool(shadows))
        try:
            comp.set_collision_profile_name("NoCollision")
        except Exception:
            pass
        for i, name in enumerate(slots):
            key = next((k for k in mats if name.startswith(k)), None)
            if key:
                comp.set_material(i, mats[key])
        xf = [unreal.Transform(unreal.Vector(x, y, z - tread_cm), unreal.Rotator(0, 0, yaw), unreal.Vector(1, 1, 1))
              for x, y, z, yaw, _row, _view in rows]
        for k in range(0, len(xf), 20000):
            comp.add_instances(xf[k:k + 20000], False)
        total += len(xf)
        log(f"seats {tier}: {len(xf):,}")
    return total


STEEL_MANIFEST = None  # set by main(): unreal/SourceArt/Production/<kit>/steel_manifest.json


def structure_kills():
    if STEEL_MANIFEST and os.path.exists(STEEL_MANIFEST):
        return json.load(open(STEEL_MANIFEST))["structureKills"]["seats"]
    return {}


# ---------------- bowl: LED ----------------
def render_target():
    path = f"{DEST}/LED/RT_IMAG"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        rt = unreal.EditorAssetLibrary.load_asset(path)
    else:
        rt = tools().create_asset("RT_IMAG", f"{DEST}/LED", unreal.TextureRenderTarget2D, unreal.TextureRenderTargetFactoryNew())
    setp(rt, "size_x", 1280)
    setp(rt, "size_y", 720)
    setp(rt, "render_target_format", unreal.TextureRenderTargetFormat.RTF_RGBA8_SRGB)
    setp(rt, "clear_color", unreal.LinearColor(0, 0, 0, 1))
    unreal.EditorAssetLibrary.save_loaded_asset(rt)
    return rt


def led_master(rt):
    """M_Prod_LED: graphics + live camera picture, shown through an LED pixel grid (see LED_HLSL)."""
    mel = unreal.MaterialEditingLibrary
    mat = new_material("M_Prod_LED")

    def expr(cls, x, y):
        return mel.create_material_expression(mat, cls, x, y)

    def scalar(name, v, y):
        e = expr(unreal.MaterialExpressionScalarParameter, -1200, y)
        setp(e, "parameter_name", name)
        setp(e, "default_value", v)
        return e

    def vector(name, c, y):
        e = expr(unreal.MaterialExpressionVectorParameter, -1200, y)
        setp(e, "parameter_name", name)
        setp(e, "default_value", unreal.LinearColor(*c, 1.0))
        return e

    uvs = []
    for k in range(3):
        t = expr(unreal.MaterialExpressionTextureCoordinate, -1500, k * 120)
        setp(t, "coordinate_index", k)
        uvs.append(t)
    # the camera picture: UV2 with V flipped (picture row 0 is the top)
    fuv = expr(unreal.MaterialExpressionCustom, -1200, -300)
    setp(fuv, "code", "return float2(UV2.x, 1.0 - UV2.y);")
    setp(fuv, "output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT2)
    ci = unreal.CustomInput()
    setp(ci, "input_name", "UV2")
    setp(fuv, "inputs", [ci])
    mel.connect_material_expressions(uvs[2], "", fuv, "UV2")
    feed = expr(unreal.MaterialExpressionTextureSample, -900, -300)
    setp(feed, "texture", rt)
    setp(feed, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
    mel.connect_material_expressions(fuv, "", feed, "UVs")
    time = expr(unreal.MaterialExpressionTime, -1500, 400)
    ins = {"UV0": (uvs[0], ""), "UV1": (uvs[1], ""), "UV2": (uvs[2], ""), "T": (time, ""), "Feed": (feed, "RGB"),
           "Pitch": (scalar("Pitch", 50.0, 500), ""), "Bright": (scalar("Bright", 1.0, 600), ""),
           "BPM": (scalar("BPM", 120.0, 700), ""), "Look": (scalar("Look", -1.0, 800), ""),
           "FeedOn": (scalar("FeedOn", 1.0, 900), ""), "FeedGain": (scalar("FeedGain", 1.0, 1000), ""),
           "Ice": (vector("Ice", (0.66, 0.91, 1.0), 1100), ""), "Red": (vector("Red", (1.0, 0.12, 0.18), 1200), ""),
           "Paste": (vector("Paste", (0.95, 0.93, 0.91), 1300), "")}
    led = expr(unreal.MaterialExpressionCustom, -500, 300)
    setp(led, "code", LED_HLSL)
    setp(led, "output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3)
    setp(led, "description", "LED wall")
    cins = []
    for n in ins:
        c = unreal.CustomInput()
        setp(c, "input_name", n)
        cins.append(c)
    setp(led, "inputs", cins)
    for n, (src, pin) in ins.items():
        mel.connect_material_expressions(src, pin, led, n)
    mel.connect_material_property(led, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    base = expr(unreal.MaterialExpressionConstant3Vector, -500, 0)
    setp(base, "constant", unreal.LinearColor(0.004, 0.004, 0.0045, 1))  # black faceplate and louvres
    mel.connect_material_property(base, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for v, prop, y in ((0.35, unreal.MaterialProperty.MP_ROUGHNESS, 100), (0.3, unreal.MaterialProperty.MP_SPECULAR, 200)):
        c = expr(unreal.MaterialExpressionConstant, -500, y)
        setp(c, "r", v)
        mel.connect_material_property(c, "", prop)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    out = {}
    for role, params in LEDS.items():
        name = f"MI_Prod_LED_{role}"
        path = f"{MAT}/{name}"
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            unreal.EditorAssetLibrary.delete_asset(path)
        mi = tools().create_asset(name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, mat)
        for k, v in params.items():
            mel.set_material_instance_scalar_parameter_value(mi, k, v)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
        out[role] = mi
    return out


def full_precision_uvs(mesh):
    """UVs here are in metres (up to ~700 m round a ring): 16-bit UVs would smear the pixel grid."""
    smt = static_mesh_tools()
    try:
        bs = smt.get_lod_build_settings(mesh, 0)
        setp(bs, "use_full_precision_u_vs", True)
        smt.set_lod_build_settings(mesh, 0, bs)
        unreal.EditorAssetLibrary.save_loaded_asset(mesh)
    except Exception as exc:
        warn(f"{mesh.get_name()}: could not switch on full-precision UVs ({exc})")


def imag_camera(folder, floor_z_cm, kit_path, rt):
    """The long-lens camera on the front-of-house riser; keyed into the built show to follow the performer."""
    plan = json.load(open(os.path.splitext(kit_path)[0] + ".floor.json"))
    riser = next((i for i in plan["items"] if i["kind"] == "camera_riser"), {"x": 28.5, "y": 0.0})
    lens = unreal.Vector(riser["x"] * 100.0, -riser["y"] * 100.0, floor_z_cm + 180.0 + 150.0)
    cam = sub().spawn_actor_from_class(unreal.SceneCapture2D, lens)
    cam.set_actor_label(sv_imag.CAMERA_LABEL)
    cam.set_folder_path(folder)
    setp(cam, "tags", [unreal.Name(f"{sv_imag.RISER_TAG}{lens.x:.0f},{lens.y:.0f},{lens.z:.0f}")])
    cc = cam.get_editor_property("capture_component2d")
    setp(cc, "texture_target", rt)
    setp(cc, "capture_source", unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    setp(cc, "fov_angle", sv_imag.FOV_DEG)
    setp(cc, "capture_every_frame", True)
    setp(cc, "capture_on_movement", True)
    cam.set_actor_rotation(unreal.Rotator(0, -2, 180), False)  # down the room toward the stage until the show moves it
    shows = [x for x in actors() if isinstance(x, unreal.LevelSequenceActor) and x.get_actor_label().startswith("SV_Show_")]
    if not shows:
        warn("no built show in this level: the IMAG camera stays on the riser looking at the stage. Rebuild the show "
             "(build_show.py) and it will follow the performer.")
    for lsa in shows:
        try:
            seq = lsa.get_sequence()
        except Exception:
            seq = lsa.get_editor_property("level_sequence_asset")
        if not seq:
            continue
        who, n = sv_imag.follow_in_show(seq, cam)
        unreal.EditorAssetLibrary.save_loaded_asset(seq)
        log(f"IMAG camera follows {who} in {seq.get_name()}: {n} keys")
    return cam


def bowl_step(a, kit, src, folder, venue_loc, floor_z_cm, mats):
    bm = json.load(open(os.path.join(src, "bowl_manifest.json")))
    dest = f"{DEST}/{kit['stageKit']}"
    # seats
    old = mesh_actor_of("SM_Stadium_Main_Seats")
    if old:  # the venue's merged seat mesh: our instanced seats sit exactly where its seats are
        setp(old.static_mesh_component, "visible", False)
        old.set_actor_hidden_in_game(True)
        log("hid the venue's merged seat mesh (SM_Stadium_Main_Seats)")
    seat = seat_mesh(src, bm, dest)
    n = bowl_seats(f"{folder}/Bowl", venue_loc, seat, mats, a.seat_shadows, bm["seat"]["tread_below_seat_m"] * 100.0)
    # LED
    rt = render_target()
    leds = led_master(rt)
    for p in bm["led"]:
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(src, p["file"]), name, dest, False)
        full_precision_uvs(mesh)
        loc = unreal.Vector(0, 0, floor_z_cm) if p["frame"] == "floor" else unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z)
        role = {"RibbonLED": "Ribbon", "SkyBoardLED": "SkyBoard", "StageLED": "Stage"}[p["role"]]
        place(mesh, name.replace("SM_Prod_", "Prod_"), f"{folder}/Bowl", loc, {"LED": leds[role]}, p["bbox_m"])
        log(f"{name}: {p['tris']:,} triangles of LED ({role})")
    # the kit's greybox LED boxes become black cabinets behind the new LED faces
    ids = {e["id"] for e in kit["elements"] if e["kind"] == "led_surface"}
    for x in actors():
        lab = x.get_actor_label()
        if lab.startswith(kit["stageKit"] + "_") and lab[len(kit["stageKit"]) + 1:] in ids and isinstance(x, unreal.StaticMeshActor):
            x.static_mesh_component.set_material(0, mats["Console"])
    imag_camera(f"{folder}/IMAG", floor_z_cm, a.kit, rt)
    return n


def steel_step(a, kit, src, folder, venue_loc, floor_z_cm, mats):
    sm = json.load(open(os.path.join(src, "steel_manifest.json")))
    dest = f"{DEST}/{kit['stageKit']}"
    for p in sm["parts"]:
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(src, p["file"]), name, dest, a.nanite)
        loc = unreal.Vector(0, 0, floor_z_cm) if p["frame"] == "floor" else unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z)
        place(mesh, name.replace("SM_Prod_", "Prod_"), f"{folder}/Steel", loc, mats, p["bbox_m"])
        log(f"{name}: {p['tris']:,} triangles placed")
    # the kit's greybox LED boxes and truss towers give way to the real cabinets and steel
    ids = {e["id"] for e in kit["elements"] if e["kind"] in ("led_surface", "truss")}
    n = 0
    for x in actors():
        lab = x.get_actor_label()
        if lab.startswith(kit["stageKit"] + "_") and lab[len(kit["stageKit"]) + 1:] in ids and isinstance(x, unreal.StaticMeshActor):
            setp(x.static_mesh_component, "visible", False)
            x.set_actor_hidden_in_game(True)
            n += 1
    log(f"hid {n} greybox LED / truss boxes; {sm['structureKills']['count']:,} seats are out where the steel stands")


def clear_sub(folder):
    for x in list(actors()):
        f = str(x.get_folder_path())
        if f == folder or f.startswith(folder + "/"):
            sub().destroy_actor(x)


def main():
    global STEEL_MANIFEST
    a = args()
    steps = {x.strip() for x in a.steps.split(",") if x.strip()}
    kit = json.load(open(a.kit))
    src = os.path.join(REPO, "unreal/SourceArt/Production", kit["stageKit"])
    STEEL_MANIFEST = os.path.join(src, "steel_manifest.json")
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
    folder = f"Show/Production/{kit['stageKit']}"

    if "floor" in steps:
        manifest = json.load(open(os.path.join(src, "manifest.json")))
        fm = floor_material()
        if floor:
            floor.static_mesh_component.set_material(0, fm)
            log("floor: turf-protection panels on the sub-floor")
        for x in list(actors()):  # step-1 builds put the floor parts straight in the folder
            if str(x.get_folder_path()) == folder:
                sub().destroy_actor(x)
        clear_sub(f"{folder}/Floor")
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
            place(mesh, name.replace("SM_Prod_", "Prod_"), f"{folder}/Floor", loc, mats, p["bbox_m"])
            log(f"{name}: {p['tris']:,} triangles placed ({p['frame']} frame)")
        les.save_current_level()
        plan = json.load(open(os.path.splitext(a.kit)[0] + ".floor.json"))
        c = plan["capacity"]
        log(f"floor built: {c['floor_chairs']:,} floor chairs, {c['floor_ga']:,} GA, {c['bowl_killed']:,} killed seats draped; "
            f"show capacity {c['show_total']:,}.")

    if "steel" in steps:
        clear_sub(f"{folder}/Steel")
        steel_step(a, kit, src, folder, venue_loc, floor_z_cm, mats)
        les.save_current_level()
        log("steel built: LED backbones and rakers, IMAG towers, PA wings and hangs, delay towers, deck skirts.")

    if "bowl" in steps:
        clear_sub(f"{folder}/Bowl")
        clear_sub(f"{folder}/IMAG")
        n = bowl_step(a, kit, src, folder, venue_loc, floor_z_cm, mats)
        les.save_current_level()
        log(f"bowl built: {n:,} seats, ribbon boards, sky board and stage LED with the live IMAG feed. Press Play.")


main()
