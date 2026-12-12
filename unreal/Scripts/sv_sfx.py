"""The pyro and CO2 package in the show (build_show.py --sfx content/choreo/<slug>/sfx_cues.json).

pipeline/show/sfx.py writes the package (every unit's place) and the cues, locked to each song's downbeats. This builds
it on the stage and keys it into the show sequence:

- each unit: a small black box on the deck (the hardware) and the effect above it, an engine Cone or Cylinder with a
  procedural, additive, unlit material (M_SFX_<group>): a flame (white-gold core to orange tongues, flickering), a CO2
  plume (white, rolling), a gerb (gold streaks rising), a spark waterfall (streaks pouring down from the LED column
  tops); confetti is SM_SFX_Confetti (600 paper squares, pipeline/show/sfx_meshes.py) thrown up and fluttering down
  in the material (World Position Offset)
- MPC_ShowLights gets one scalar per group, Fx_<group> (0 = off, 1 = full); the cues become its keys (attack, hold,
  release per kind) through sv_lights.bind's extra_scalars, so the effects ride the same clock as the lights
- a warm point light over each flame bank, keyed with its flames, so the flames light the stage, the artist and the
  front rows
- the sounds (unreal/SourceArt/Audio/SFX, synthesised by sfx.py --sounds): one audio track per kind of effect

Re-running removes the previous SFX actors first.
"""
from __future__ import annotations

import json
import os

import unreal

MAT = "/Game/Production/SFX"
CONE = "/Engine/BasicShapes/Cone.Cone"           # 100 cm, apex +Z, pivot at the centre
CYL = "/Engine/BasicShapes/Cylinder.Cylinder"    # 100 cm, pivot at the centre
CUBE = "/Engine/BasicShapes/Cube.Cube"
FOLDER = "SFX"
# per kind: (mesh, flip so the narrow end is at the unit, width m, emissive strength)
LOOK = {"flame": (CONE, True, 1.6, 40.0), "co2": (CONE, True, 2.4, 5.0), "gerb": (CONE, True, 2.2, 25.0),
        "waterfall": (CYL, False, 1.4, 25.0)}

# LP: local position (cm, the engine shape: -50..50), T: time (s), I: the group's level from the show, S: strength,
# R: a random number per unit. t runs 0 at the unit's nozzle to 1 at the effect's far end.
FLAME_HLSL = r"""
float t = saturate((50.0 - LP.z) / 100.0);
float a = atan2(LP.y, LP.x);
float n = 0.5 + 0.5 * sin(LP.z * 0.21 - T * 19.0 + sin(a * 3.0 + T * 7.0 + R * 6.3) * 2.2);
n *= 0.6 + 0.4 * sin(LP.z * 0.07 - T * 11.0 + a * 5.0);
float reach = I * (0.85 + 0.15 * sin(T * 23.0 + R * 9.0));
float m = (1.0 - smoothstep(reach - 0.3, reach, t)) * smoothstep(0.0, 0.04, t);
float3 c = lerp(float3(1.0, 0.9, 0.65), float3(1.0, 0.32, 0.03), smoothstep(0.05, 0.6, t));
c = lerp(c, float3(0.35, 0.04, 0.0), smoothstep(0.6, 1.0, t / max(reach, 0.05)));
return c * m * (0.35 + 0.9 * n) * S * saturate(I * 3.0);
"""
CO2_HLSL = r"""
float t = saturate((50.0 - LP.z) / 100.0);
float a = atan2(LP.y, LP.x);
float n = 0.5 + 0.5 * sin(LP.z * 0.11 - T * 9.0 + sin(a * 4.0 + T * 3.0 + R * 5.0) * 2.5);
n = n * (0.55 + 0.45 * sin(a * 7.0 - T * 4.0 + LP.z * 0.05));
float reach = saturate(I * 1.25);
float m = (1.0 - smoothstep(reach - 0.35, reach, t)) * smoothstep(0.0, 0.03, t);
float dens = lerp(1.0, 0.25, t) * saturate(I * 2.0);
return float3(0.92, 0.96, 1.0) * m * dens * (0.4 + 0.8 * n) * S;
"""
GERB_HLSL = r"""
float t = saturate((50.0 - LP.z) / 100.0);
float a = atan2(LP.y, LP.x);
float lane = floor(a * 9.0);
float h = frac(sin(lane * 12.9898 + R * 78.233) * 43758.5453);
float s = pow(frac(t * 4.0 - T * (2.2 + h) + h * 7.0), 10.0);
float tw = step(0.4, frac(sin(floor(T * 30.0) + lane) * 43758.5453));
float m = (1.0 - smoothstep(0.7, 1.0, t)) * saturate(I * 2.0);
float3 c = lerp(float3(1.0, 0.95, 0.8), float3(1.0, 0.7, 0.3), t);
return c * s * (0.5 + 0.5 * tw) * m * S;
"""
WATERFALL_HLSL = r"""
float t = saturate((50.0 - LP.z) / 100.0);
float a = atan2(LP.y, LP.x);
float lane = floor(a * 12.0);
float h = frac(sin(lane * 12.9898 + R * 78.233) * 43758.5453);
float s = pow(frac(t * 3.0 - T * (0.9 + 0.5 * h) + h * 5.0), 12.0);
float pour = saturate(I * 1.3);
float m = (1.0 - smoothstep(pour - 0.15, pour, t)) * saturate(I * 2.0);
float3 c = lerp(float3(1.0, 0.97, 0.88), float3(1.0, 0.75, 0.4), t);
return c * s * m * S;
"""
# confetti: LP is the corner of a 4 cm square at the origin, UV1 two random numbers, UV2.x a third. P = the burst's
# phase (0 -> 1 over 14 s, 0 = parked). Returns the World Position Offset in cm.
# (no variable may be called "out": a reserved word in HLSL/Metal; the shader failed to compile, 2026-12-11)
CONFETTI_WPO = r"""
float s = P * 14.0;
float on = step(0.0001, P) * step(P, 0.9999);
float ang = R1.x * 6.2832;
float spread = 0.15 + 0.85 * R1.y;
float up = Hgt * 100.0 * (0.6 + 0.4 * R2.x) * (1.0 - exp(-s * 3.2)) - 120.0 * max(0.0, s - 0.8) * (0.7 + 0.6 * R1.x);
float reach = 1300.0 * spread * (1.0 - exp(-s * 2.4)) + 60.0 * s;
float3 p = float3(cos(ang) * reach + 40.0 * s, sin(ang) * reach, max(up, -Ground * 100.0 + 2.0));
float sp = s * (4.0 + 6.0 * R2.x) + R1.y * 6.2832;
float3 c = float3(LP.x * cos(sp), LP.y, LP.x * sin(sp));
return (p + c - LP) * on + (-LP) * (1.0 - on);
"""


def log(m):
    unreal.log(f"[StageVerse] {m}")


def _setp(o, k, v):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        log(f"sfx: could not set {k} ({exc})")
        return False


def _tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def _new_material(name):
    path = f"{MAT}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    return _tools().create_asset(name, MAT, unreal.Material, unreal.MaterialFactoryNew())


def _custom(mat, code, out_type, inputs, x, y):
    mel = unreal.MaterialEditingLibrary
    e = mel.create_material_expression(mat, unreal.MaterialExpressionCustom, x, y)
    _setp(e, "code", code)
    _setp(e, "output_type", out_type)
    cins = []
    for n in inputs:
        c = unreal.CustomInput()
        _setp(c, "input_name", n)
        cins.append(c)
    _setp(e, "inputs", cins)
    for n, (src, pin) in inputs.items():
        mel.connect_material_expressions(src, pin, e, n)
    return e


def param(group):
    return f"Fx_{group}"


def ensure_params(mpc, groups):
    """Fx_<group> scalars in MPC_ShowLights, default 0; the others are kept with their ids."""
    S = list(mpc.get_editor_property("scalar_parameters") or [])
    have = {str(p.get_editor_property("parameter_name")) for p in S}
    for g in groups:
        if param(g) not in have:
            p = unreal.CollectionScalarParameter()
            p.set_editor_property("parameter_name", param(g))
            p.set_editor_property("default_value", 0.0)
            S.append(p)
    mpc.set_editor_property("scalar_parameters", S)
    unreal.EditorAssetLibrary.save_loaded_asset(mpc)


def _local_position(mat, x, y):
    """The vertex's position in the actor's own space. UE 5.4 has a LocalPosition node; UE 5.3 does not, so there it
    is the world position carried into local space (TransformPosition, World -> Local): the same value."""
    mel = unreal.MaterialEditingLibrary
    if hasattr(unreal, "MaterialExpressionLocalPosition"):
        return mel.create_material_expression(mat, unreal.MaterialExpressionLocalPosition, x, y)
    wp = mel.create_material_expression(mat, unreal.MaterialExpressionWorldPosition, x - 250, y)
    tp = mel.create_material_expression(mat, unreal.MaterialExpressionTransformPosition, x, y)
    _setp(tp, "transform_source_type", unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_WORLD)
    _setp(tp, "transform_type", unreal.MaterialPositionTransformSource.TRANSFORMPOSSOURCE_LOCAL)
    mel.connect_material_expressions(wp, "", tp, "")
    return tp


def effect_material(group, kind, mpc):
    mel = unreal.MaterialEditingLibrary
    mat = _new_material(f"M_SFX_{group}")
    _setp(mat, "blend_mode", unreal.BlendMode.BLEND_ADDITIVE)
    _setp(mat, "shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    _setp(mat, "two_sided", True)
    lp = _local_position(mat, -900, 0)
    tm = mel.create_material_expression(mat, unreal.MaterialExpressionTime, -900, 120)
    lv = mel.create_material_expression(mat, unreal.MaterialExpressionCollectionParameter, -900, 240)
    _setp(lv, "collection", mpc)
    _setp(lv, "parameter_name", param(group))
    st = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -900, 360)
    _setp(st, "parameter_name", "Strength")
    _setp(st, "default_value", LOOK[kind][3])
    # a random number per unit from where it stands, so neighbouring flames never flicker in step
    op = mel.create_material_expression(mat, unreal.MaterialExpressionObjectPositionWS, -1200, 480)
    rnd = _custom(mat, "return frac(sin(dot(O.xy, float2(0.0129898, 0.078233))) * 43758.5453);",
                  unreal.CustomMaterialOutputType.CMOT_FLOAT1, {"O": (op, "")}, -900, 480)
    code = {"flame": FLAME_HLSL, "co2": CO2_HLSL, "gerb": GERB_HLSL, "waterfall": WATERFALL_HLSL}[kind]
    e = _custom(mat, code, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                {"LP": (lp, ""), "T": (tm, ""), "I": (lv, ""), "S": (st, ""), "R": (rnd, "")}, -500, 200)
    mel.connect_material_property(e, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def confetti_material(group, mpc, height_m, ground_m):
    """Paper squares in Rob's colours (black, red, gold, white), thrown up and drifting down (WPO)."""
    import types
    import sv_crowd
    mel = unreal.MaterialEditingLibrary
    path = f"{MAT}/M_SFX_{group}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    pin = None
    if getattr(unreal.MaterialProperty, "MP_WORLD_POSITION_OFFSET", None) is None:
        h = types.SimpleNamespace(unreal=unreal, setp=_setp, warn=log, log=log, tools=_tools)
        mat, pin = sv_crowd.wpo_material(h, path)
        if mat is None:
            return None
    else:
        mat = _tools().create_asset(f"M_SFX_{group}", MAT, unreal.Material, unreal.MaterialFactoryNew())
    _setp(mat, "two_sided", True)
    _setp(mat, "blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    lp = _local_position(mat, -1100, 0)
    uv1 = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1100, 120)
    _setp(uv1, "coordinate_index", 1)
    uv2 = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1100, 240)
    _setp(uv2, "coordinate_index", 2)
    r2 = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -950, 240)
    _setp(r2, "r", True)
    mel.connect_material_expressions(uv2, "", r2, "")
    ph = mel.create_material_expression(mat, unreal.MaterialExpressionCollectionParameter, -1100, 360)
    _setp(ph, "collection", mpc)
    _setp(ph, "parameter_name", param(group))
    hg = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -1100, 480)
    _setp(hg, "r", float(height_m))
    gd = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -1100, 560)
    _setp(gd, "r", float(ground_m))
    w = _custom(mat, CONFETTI_WPO, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                {"LP": (lp, ""), "R1": (uv1, ""), "R2": (r2, ""), "P": (ph, ""), "Hgt": (hg, ""), "Ground": (gd, "")},
                -700, 200)
    if pin is not None:
        mel.connect_material_expressions(w, "", pin, "A")
    else:
        mel.connect_material_property(w, "", unreal.MaterialProperty.MP_WORLD_POSITION_OFFSET)
    col = _custom(mat, "float k = floor(R.x * 4.0); return k < 1 ? float3(0.02,0.02,0.02) : (k < 2 ? float3(0.75,0.03,0.04)"
                       " : (k < 3 ? float3(0.83,0.62,0.22) : float3(0.9,0.9,0.88)));",
                  unreal.CustomMaterialOutputType.CMOT_FLOAT3, {"R": (uv2, "")}, -700, 500)
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    rough = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -700, 650)
    _setp(rough, "r", 0.35)
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def hardware_material():
    path = f"{MAT}/M_SFX_Hardware"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.EditorAssetLibrary.load_asset(path)
    mel = unreal.MaterialEditingLibrary
    mat = _tools().create_asset("M_SFX_Hardware", MAT, unreal.Material, unreal.MaterialFactoryNew())
    c = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -400, 0)
    _setp(c, "constant", unreal.LinearColor(0.02, 0.02, 0.022, 1))
    mel.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    r = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -400, 150)
    _setp(r, "r", 0.45)
    mel.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def _mesh_actor(sub, mesh, loc, rot, scale, mat, label, folder):
    a = sub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*loc), unreal.Rotator(*rot))
    c = a.get_editor_property("static_mesh_component")
    c.set_static_mesh(mesh)
    c.set_material(0, mat)
    _setp(c, "cast_shadow", False)
    a.set_actor_scale3d(unreal.Vector(*scale))
    a.set_actor_label(label)
    a.set_folder_path(folder)
    return a


def import_confetti(repo, dest):
    fbx = os.path.join(repo, "unreal/SourceArt/Production/SFX/SM_SFX_Confetti.fbx")
    path = f"{dest}/SM_SFX_Confetti"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        return unreal.EditorAssetLibrary.load_asset(path)
    if not os.path.isfile(fbx):
        log(f"sfx: {fbx} missing (pipeline/show/sfx_meshes.py): no confetti")
        return None
    t = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", dest), ("destination_name", "SM_SFX_Confetti"),
                 ("automated", True), ("replace_existing", True), ("save", True)):
        t.set_editor_property(k, v)
    _tools().import_asset_tasks([t])
    return unreal.EditorAssetLibrary.load_asset(path)


def keys(cues_doc, offsets_by_title):
    """{group: [(show ms, level)]} from the cues and each kind's envelope."""
    env = cues_doc["envelope"]
    pkg = cues_doc["package"]
    out = {g: [(0.0, 0.0)] for g in pkg}
    for s in cues_doc["songs"]:
        off = offsets_by_title.get(s["title"].lower())
        if off is None:
            continue
        for c in s["cues"]:
            g = c["group"]
            kind = pkg[g]["kind"]
            att, hold, rel = env[kind]
            hold = c.get("hold") or hold
            t0 = off + c["ms"]
            ks = out[g]
            if kind == "confetti":  # a phase ramp 0 -> 1 over the burst, then parked
                ks += [(t0 - 1, 0.0), (t0, 0.0001), (t0 + hold * 1000.0, 0.9999), (t0 + hold * 1000.0 + 1, 0.0)]
                continue
            # a new hit while the last is still up starts from where that one is
            ks += [(t0, 0.0 if ks[-1][0] < t0 else ks[-1][1]), (t0 + att * 1000, 1.0),
                   (t0 + (att + hold) * 1000, 1.0), (t0 + (att + hold + rel) * 1000, 0.0)]
    for g in out:
        out[g].sort(key=lambda kv: kv[0])
    return out


def build(ctx):
    """ctx: a (args with sfx), seq, sub, songs [(plan, audio)], offsets, world_pt, fr, import_sound, log, repo, kit,
    dest. Returns {MPC parameter name: [(ms, v)]} for sv_lights.bind(extra_scalars=...)."""
    a, seq, sub = ctx["a"], ctx["seq"], ctx["sub"]
    say = ctx.get("log", log)
    doc = json.load(open(a.sfx))
    pkg = doc["package"]
    mpc = unreal.EditorAssetLibrary.load_asset("/Game/Production/Lights/MPC_ShowLights")
    if not mpc:
        say("sfx: no MPC_ShowLights (build_production.py --steps lights): no effects")
        return {}
    ensure_params(mpc, pkg.keys())
    folder = f"Show/{ctx['kit']['stageKit']}/{FOLDER}"
    for x in sub.get_all_level_actors():
        if x.get_actor_label().startswith(("SFX_", "SFXBox_", "SFXLight_")):
            sub.destroy_actor(x)
    hw = hardware_material()
    cube = unreal.load_asset(CUBE)
    world_pt = ctx["world_pt"]
    lights = {}
    n = 0
    for g, p in pkg.items():
        kind, H = p["kind"], p["height"]
        if kind == "confetti":
            mesh = import_confetti(ctx["repo"], MAT)
            mat = confetti_material(g, mpc, H, min(u[2] for u in p["units"])) if mesh else None
            if not mat:
                continue
        else:
            mesh_path, flip, width, _ = LOOK[kind]
            mesh = unreal.load_asset(mesh_path)
            mat = effect_material(g, kind, mpc)
        for i, (x, y, z) in enumerate(p["units"]):
            base = world_pt(x, y, z)
            if kind == "confetti":
                _mesh_actor(sub, mesh, base, (0, 0, 0), (1, 1, 1), mat, f"SFX_{g}_{i + 1}", folder)
            elif kind == "waterfall":  # hangs from the column top
                _mesh_actor(sub, mesh, (base[0], base[1], base[2] - H * 50.0), (0, 0, 0), (width, width, H), mat,
                            f"SFX_{g}_{i + 1}", folder)
            else:
                _mesh_actor(sub, mesh, (base[0], base[1], base[2] + 40.0 + H * 50.0), (180.0 if flip else 0, 0, 0),
                            (width, width, H), mat, f"SFX_{g}_{i + 1}", folder)
            if kind in ("flame", "co2", "gerb", "confetti"):  # the unit itself, on the deck
                _mesh_actor(sub, cube, (base[0], base[1], base[2] + 20.0), (0, 0, 0), (0.5, 0.5, 0.4), hw,
                            f"SFXBox_{g}_{i + 1}", folder)
            n += 1
        if kind == "flame":  # one warm light over the bank, keyed with it
            cx = sum(u[0] for u in p["units"]) / len(p["units"])
            cy = sum(u[1] for u in p["units"]) / len(p["units"])
            cz = max(u[2] for u in p["units"]) + H * 0.4
            L = sub.spawn_actor_from_class(unreal.PointLight, unreal.Vector(*world_pt(cx, cy, cz)))
            L.set_actor_label(f"SFXLight_{g}")
            L.set_folder_path(folder)
            lc = L.get_editor_property("point_light_component")
            for k, v in (("intensity", 0.0), ("light_color", unreal.Color(255, 140, 50, 255)),
                         ("attenuation_radius", 4500.0), ("cast_shadows", False)):
                _setp(lc, k, v)
            lights[g] = lc
    say(f"sfx: {n} units in {len(pkg)} groups")
    offs = {pl["song"].lower(): off for (pl, _), off in zip(ctx["songs"], ctx["offsets"])}
    ks = keys(doc, offs)
    fr, fps = ctx["fr"], ctx.get("fps", 30)
    end = seq.get_playback_end()
    full = 60000.0  # candela at full: three banks of gas flame across the downstage edge
    for g, lc in lights.items():
        try:
            b = seq.add_possessable(lc)
            t = b.add_track(unreal.MovieSceneFloatTrack)
            t.set_property_name_and_path("Intensity", "Intensity")
            s = t.add_section()
            s.set_range(0, end)
            ch = s.get_all_channels()[0]
            last = {}
            for ms, v in ks[g]:
                last[fr(ms).value] = v
            for f, v in sorted(last.items()):
                ch.add_key(unreal.FrameNumber(f), float(v) * full)
        except Exception as exc:
            say(f"sfx: {g} light not keyed ({exc})")
    # sounds: one track per kind
    snd = {}
    sdir = os.path.join(ctx["repo"], "unreal/SourceArt/Audio/SFX")
    add_track = getattr(seq, "add_track", None) or seq.add_master_track
    tracks = {}
    na = 0
    for s in doc["songs"]:
        off = offs.get(s["title"].lower())
        if off is None:
            continue
        for c in s["cues"]:
            kind = pkg[c["group"]]["kind"]
            name = doc["sounds"].get(kind)
            wav = os.path.join(sdir, f"{name}.wav") if name else None
            if not wav or not os.path.isfile(wav):
                continue
            if name not in snd:
                snd[name] = ctx["import_sound"](wav, f"{ctx['dest']}/Audio")
            if kind not in tracks:
                tracks[kind] = add_track(unreal.MovieSceneAudioTrack)
                try:
                    tracks[kind].set_display_name(f"SFX {kind}")
                except Exception:
                    pass
            t0 = off + c["ms"]
            length = snd[name].get_editor_property("duration") * 1000.0
            if kind in ("gerb", "waterfall"):
                length = max(length, (c.get("hold") or doc["envelope"][kind][1]) * 1000.0)
            sec = tracks[kind].add_section()
            sec.set_sound(snd[name])
            sec.set_range(fr(t0).value, fr(t0 + length).value)
            try:
                sec.set_editor_property("looping", True)
            except Exception:
                pass
            na += 1
    say(f"sfx: {sum(len(s['cues']) for s in doc['songs'])} cues keyed, {na} sounds")
    return {param(g): v for g, v in ks.items()}
