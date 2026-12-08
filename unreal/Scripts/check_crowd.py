"""Why is the crowd standing still? A read-only check of what build_production.py --steps crowd made (UE 5.3).

Nothing is changed. Prints one [StageVerse] report:
  - M_CrowdVAT: how its outputs are wired (World Position Offset is what moves the fans), which pins of its
    Make Material Attributes node are connected, and what the Python API can and cannot reach in this Unreal;
  - one fan: UV channels per LOD (the move addresses live in UV 1), bounds, its material instance's values;
  - one move texture: size, format, streaming;
  - MPC_ShowLights: the clock and crowd values the material reads;
  - the placed crowd: components, instances, and each component's World Position Offset switches;
  - the texture streaming pool.

Run (editor closed):
    UnrealEditor-Cmd "<project>.uproject" -run=pythonscript -script="<repo>/unreal/Scripts/check_crowd.py"
"""
import sys

import unreal

DEST = "/Game/Production/Crowd"
LEVEL = "/Game/Venues/Stadium_Main/Stadium_Main_Blockout"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
lines = []


def out(m):
    lines.append(str(m))


def get(o, k, default="?"):
    try:
        return o.get_editor_property(k)
    except Exception as exc:
        return f"{default} ({type(exc).__name__})"


def name_of(e):
    try:
        return e.get_class().get_name() + (f" '{e.get_editor_property('desc')}'" if e.get_editor_property("desc") else "")
    except Exception:
        try:
            return e.get_class().get_name()
        except Exception:
            return str(e)


def pin_names(e):
    for fn in ("get_material_expression_input_names",):
        f = getattr(MEL, fn, None)
        if f:
            try:
                return [str(n) for n in f(e)]
            except Exception as exc:
                out(f"  {fn} failed: {exc}")
    return None


def material():
    out("== M_CrowdVAT ==")
    mp = unreal.MaterialProperty
    out(f"  Python MaterialProperty has MP_WORLD_POSITION_OFFSET: {hasattr(mp, 'MP_WORLD_POSITION_OFFSET')}, "
        f"MP_MATERIAL_ATTRIBUTES: {hasattr(mp, 'MP_MATERIAL_ATTRIBUTES')}")
    out(f"  MaterialEditingLibrary has get_material_expression_input_names: "
        f"{hasattr(MEL, 'get_material_expression_input_names')}, get_inputs_for_material_expression: "
        f"{hasattr(MEL, 'get_inputs_for_material_expression')}")
    mat = EAL.load_asset(f"{DEST}/M_CrowdVAT")
    if not mat:
        out("  MISSING: M_CrowdVAT was not built")
        return
    out(f"  use_material_attributes={get(mat, 'use_material_attributes')} "
        f"used_with_instanced_static_meshes={get(mat, 'used_with_instanced_static_meshes')} "
        f"tangent_space_normal={get(mat, 'tangent_space_normal')} expressions={MEL.get_num_material_expressions(mat)}")
    for pname in ("MP_MATERIAL_ATTRIBUTES", "MP_WORLD_POSITION_OFFSET", "MP_BASE_COLOR", "MP_NORMAL"):
        prop = getattr(mp, pname, None)
        if prop is None:
            continue
        try:
            node = MEL.get_material_property_input_node(mat, prop)
        except Exception as exc:
            node = f"(failed: {exc})"
        out(f"  {pname} <- {name_of(node) if node else 'nothing'}")
        if node and pname == "MP_MATERIAL_ATTRIBUTES":
            names = pin_names(node)
            try:
                ins = MEL.get_inputs_for_material_expression(mat, node)
            except Exception as exc:
                ins = None
                out(f"  get_inputs_for_material_expression failed: {exc}")
            if ins is not None:
                names = names or [f"#{i}" for i in range(len(ins))]
                for n, src in zip(names, ins):
                    if src:
                        out(f"    pin {n} <- {name_of(src)}")
                out(f"    ({len(ins)} pins; unconnected pins not listed; pin names: {names})")
    try:
        stats = MEL.get_statistics(mat)
        out(f"  statistics: vertex shader instructions={get(stats, 'num_vertex_shader_instructions')} "
            f"pixel={get(stats, 'num_pixel_shader_instructions')} samplers={get(stats, 'num_samplers')} "
            f"vs texture samples={get(stats, 'num_vertex_texture_samples')}")
    except Exception as exc:
        out(f"  statistics unavailable ({exc})")


def fan():
    out("== one fan (F01) ==")
    smt = unreal.get_editor_subsystem(unreal.StaticMeshEditorSubsystem)
    mesh = EAL.load_asset(f"{DEST}/Meshes/SM_Crowd_F01")
    if not mesh:
        out("  MISSING: SM_Crowd_F01")
        return
    try:
        n = smt.get_lod_count(mesh)
        out(f"  LODs {n}: " + ", ".join(f"LOD{i} uv channels={smt.get_num_uv_channels(mesh, i)}" for i in range(n)))
    except Exception as exc:
        out(f"  LOD info failed: {exc}")
    try:
        out(f"  lightmap uv index={get(mesh, 'light_map_coordinate_index')}")
        b = mesh.get_bounding_box()
        out(f"  bounds min=({b.min.x:.0f},{b.min.y:.0f},{b.min.z:.0f}) max=({b.max.x:.0f},{b.max.y:.0f},{b.max.z:.0f})")
    except Exception as exc:
        out(f"  bounds failed: {exc}")
    try:
        bs = smt.get_lod_build_settings(mesh, 0)
        out(f"  LOD0 full precision uvs={get(bs, 'use_full_precision_u_vs')} generate lightmap uvs="
            f"{get(bs, 'generate_lightmap_u_vs')} dst lightmap index={get(bs, 'dst_lightmap_index')}")
    except Exception as exc:
        out(f"  build settings failed: {exc}")
    reg = unreal.AssetRegistryHelpers.get_asset_registry()
    mis = [a for a in reg.get_assets_by_path(f"{DEST}/Materials") if str(a.asset_name).startswith("MI_Crowd_F01_")]
    if mis:
        mi = EAL.load_asset(str(mis[0].package_name))
        vals = {k: MEL.get_material_instance_scalar_parameter_value(mi, k) for k in
                ("Rows", "Height", "Width", "AxisX", "AxisY", "Role")}
        pos = MEL.get_material_instance_texture_parameter_value(mi, "Pos")
        out(f"  {mi.get_name()}: {vals} Pos={pos.get_name() if pos else None}")


def texture():
    out("== one move texture ==")
    tex = EAL.load_asset(f"{DEST}/VAT/T_Crowd_F01_Pos")
    if not tex:
        out("  MISSING: T_Crowd_F01_Pos")
        return
    try:
        out(f"  {tex.blueprint_get_size_x()} x {tex.blueprint_get_size_y()} compression={get(tex, 'compression_settings')} "
            f"srgb={get(tex, 'srgb')} filter={get(tex, 'filter')} never_stream={get(tex, 'never_stream')} "
            f"mips={get(tex, 'mip_gen_settings')}")
    except Exception as exc:
        out(f"  texture info failed: {exc}")


def mpc():
    out("== MPC_ShowLights ==")
    m = EAL.load_asset("/Game/Production/Lights/MPC_ShowLights") or next(
        (EAL.load_asset(str(a.package_name)) for a in unreal.AssetRegistryHelpers.get_asset_registry().get_assets_by_path(
            "/Game", recursive=True) if str(a.asset_name) == "MPC_ShowLights"), None)
    if not m:
        out("  MISSING")
        return
    out(f"  {m.get_path_name()}")
    for p in m.get_editor_property("scalar_parameters") or []:
        out(f"  {p.get_editor_property('parameter_name')} = {p.get_editor_property('default_value')}")


def level():
    out("== placed crowd ==")
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(LEVEL):
        out(f"  could not load {LEVEL}")
        return
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for x in sub.get_all_level_actors():
        lab = x.get_actor_label()
        if not lab.startswith("Prod_Crowd"):
            continue
        comps = x.get_components_by_class(unreal.InstancedStaticMeshComponent)
        n = sum(c.get_instance_count() for c in comps)
        out(f"  {lab}: {len(comps)} components, {n:,} fans")
        if comps:
            c = comps[0]
            m = c.get_material(0)
            out(f"    {c.get_name()}: mesh={c.static_mesh.get_name() if c.static_mesh else None} material0="
                f"{m.get_name() if m else None} evaluate_world_position_offset="
                f"{get(c, 'evaluate_world_position_offset')} wpo_disable_distance="
                f"{get(c, 'world_position_offset_disable_distance')} mobility={get(c, 'mobility')}")
    for cv in ("r.Streaming.PoolSize", "r.OptimizedWPO"):
        try:
            v = unreal.SystemLibrary.get_console_variable_int_value(cv)
            out(f"  {cv} = {v}")
        except Exception as exc:
            out(f"  {cv}: {exc}")


def main():
    for step in (material, fan, texture, mpc, level):
        try:
            step()
        except Exception as exc:
            out(f"  {step.__name__} failed: {exc}")
    unreal.log("[StageVerse] crowd check\n" + "\n".join(f"[StageVerse] {m}" for m in lines))
    print("\n".join(lines))


main()
