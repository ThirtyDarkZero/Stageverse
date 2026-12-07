"""The look pass (UE 5.3): surface detail on every venue finish, a lens and contact-shading pass, and a read-out of
what this machine is rendering with.

Run headless with the Unreal Editor CLOSED, after the venue is built (build_venue.py runs it last):
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_look.py
      --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

  - Surfaces. Every hard surface in the venue (suites, concourse, stores, showrooms, backstage, stage steel, seats)
    is an instance of one flat material: a colour, a roughness, a metal value. This rebuilds that material in place
    so it also carries detail laid over the surface by position (no mesh needs new UVs): tone break-up, roughness
    break-up, a fine bump, and veins for marble. Each finish then gets the detail of its kind (concrete, carpet,
    wood, marble, brushed metal, leather, fabric, tile, plaster, plastic) from unreal/SourceArt/Look/look.json.
    With the detail values at zero the material is exactly the old flat one, and
        --surfaces flat   puts the old flat material back.
  - Shell. The stadium itself (bowl, frame, roof, inner structure: the purchased model) comes in with one flat
    colour per material. Each part gets our own finish on top: cast concrete in formwork panels with joints, tie
    holes and run-off stains, painted steel, seamed roof cladding, black cabinets behind the LED boards. The
    model's own materials are not edited, and
        --shell original  puts them back.
  - Lens (--lens off to skip): an unbound post-process volume, SV_LookPost, that only adds what the night look
    does not set: contact shading in corners, screen-space reflections on polished floors and metal, a little film
    grain and lens fringe, slightly firmer contrast.
        --gi screen       also turns on screen-space bounce light (costs frame rate; off by default)
  - Read-out: the quality levels and rendering methods this editor is using, for tuning the next pass.
Safe to re-run. Run it again after any script that rebuilds materials (build_production.py, build_suites.py, ...).
"""
import argparse
import json
import os
import re
import shlex
import sys

import unreal

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "unreal", "SourceArt", "Look")
DEST = "/Game/StageVerse/Look"
TEX = f"{DEST}/Textures"
EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
# the flat surface materials the build scripts make (all of them use the first one when it exists)
MASTERS = ("/Game/Production/Materials/M_Prod_Surface",
           "/Game/Venues/Stadium_Main/Suites/Materials/M_Suite_Surface",
           "/Game/Venues/Stadium_Main/Concourse/Materials/M_CC_Surface",
           "/Game/Sponsor/Obsidian/Materials/M_Obs_Surface",
           "/Game/Venues/Stadium_Main/Merch/Materials/M_Merch_Surface")
# where their instances live
INSTANCE_DIRS = ("/Game/Production/Materials", "/Game/Venues/Stadium_Main", "/Game/Sponsor/Obsidian")
POST = "SV_LookPost"

# one node: the detail texture laid on three planes by position, blended by which way the surface faces.
# D: position relative to the object (cm); N: the surface normal; Scale: cm per tile.
# Macro: how much of the same texture, laid on again 13 times larger, shifts the tone (big surfaces only).
# -> xyz: the normal with the fine bump, w: the tone (0.5 = leave alone)
DETAIL_HLSL = r"""
float3 p = D / max(Scale, 1.0);
float3 w = abs(N);
w = w * w;
w = w * w;
w = w / (w.x + w.y + w.z + 0.0001);
float3 tx = Texture2DSample(Tex, TexSampler, p.yz).rgb;
float3 ty = Texture2DSample(Tex, TexSampler, p.xz).rgb;
float3 tz = Texture2DSample(Tex, TexSampler, p.xy).rgb;
float tone = tx.r * w.x + ty.r * w.y + tz.r * w.z;
float2 mu = lerp(lerp(p.xz, p.yz, step(abs(N.y), abs(N.x))), p.xy, step(0.7, abs(N.z))) / 13.0;
float big = Texture2DSample(Tex, TexSampler, mu).r;
tone = saturate(tone + Macro * (big * 2.0 - 1.0));
float2 gx = (tx.gb - 0.50196) * 2.0;
float2 gy = (ty.gb - 0.50196) * 2.0;
float2 gz = (tz.gb - 0.50196) * 2.0;
float3 o = float3(0.0, gx.x, gx.y) * w.x + float3(gy.x, 0.0, gy.y) * w.y + float3(gz.x, gz.y, 0.0) * w.z;
return float4(normalize(N + o * Bump), tone);
"""
COLOR_HLSL = r"""
float s = Det.w * 2.0 - 1.0;
float3 c = Base.rgb * (1.0 + CVar * s);
return lerp(c, Acc.rgb, saturate(AAmt * Det.w));
"""
ROUGH_HLSL = r"""
return clamp(Rough + RVar * (Det.w * 2.0 - 1.0), 0.02, 1.0);
"""


def log(m):
    unreal.log(f"[StageVerse] {m}")


def warn(m):
    unreal.log_warning(f"[StageVerse] {m}")


def setp(o, k, v):
    try:
        o.set_editor_property(k, v)
        return True
    except Exception as exc:
        warn(f"could not set {k} on {o.get_name()}: {exc}")
        return False


def args():
    argv = sys.argv[1:]
    if len(argv) == 1 and " " in argv[0]:
        argv = shlex.split(argv[0])
    ap = argparse.ArgumentParser()
    ap.add_argument("--level", required=True)
    ap.add_argument("--surfaces", choices=("detail", "flat"), default="detail")
    ap.add_argument("--shell", choices=("detail", "original"), default="detail",
                    help="the stadium's own concrete, steel and roof: our finishes, or the purchased model's flat colours")
    ap.add_argument("--lens", choices=("on", "off"), default="on")
    ap.add_argument("--gi", choices=("off", "screen"), default="off")
    return ap.parse_args(argv)


# ---------------- textures ----------------
def import_detail(name):
    """One detail texture, stored as plain numbers (not colour). None if it could not be made that way: a texture
    read as colour would not match the material's sampler, and a material that fails to compile shows as grey."""
    png = os.path.join(SRC, name + ".png")
    if not os.path.exists(png):
        warn(f"{png} not found (git lfs pull?)")
        return None
    task = unreal.AssetImportTask()
    for k, v in (("filename", png), ("destination_path", TEX), ("destination_name", name), ("replace_existing", True),
                 ("automated", True), ("save", True)):
        setp(task, k, v)
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    tex = EAL.load_asset(f"{TEX}/{name}") if EAL.does_asset_exist(f"{TEX}/{name}") else None
    if not tex:
        warn(f"{name}: not imported")
        return None
    setp(tex, "srgb", False)
    comp = getattr(unreal.TextureCompressionSettings, "TC_VECTOR_DISPLACEMENTMAP", None)
    if comp is not None:
        setp(tex, "compression_settings", comp)     # uncompressed: the slopes survive, and it is only 512 x 512
    try:
        still_colour = bool(tex.get_editor_property("srgb"))
    except Exception:
        still_colour = True
    if still_colour:
        warn(f"{name}: could not be stored as plain numbers")
        return None
    EAL.save_loaded_asset(tex)
    return tex


# ---------------- the surface material ----------------
def node(mat, cls, x, y, **props):
    e = MEL.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        setp(e, k, v)
    return e


def custom(mat, code, out_type, inputs, x, y, desc):
    e = MEL.create_material_expression(mat, unreal.MaterialExpressionCustom, x, y)
    setp(e, "code", code)
    setp(e, "output_type", out_type)
    setp(e, "description", desc)
    cins = []
    for n in inputs:
        c = unreal.CustomInput()
        setp(c, "input_name", n)
        cins.append(c)
    setp(e, "inputs", cins)
    for n, (src, pin) in inputs.items():
        if not MEL.connect_material_expressions(src, pin, e, n):
            raise RuntimeError(f"{desc}: input {n} did not connect")
    return e


def params(mat):
    c = node(mat, unreal.MaterialExpressionVectorParameter, -1500, 0, parameter_name="Color",
             default_value=unreal.LinearColor(0.5, 0.5, 0.5, 1.0))
    r = node(mat, unreal.MaterialExpressionScalarParameter, -1500, 250, parameter_name="Roughness", default_value=0.5)
    m = node(mat, unreal.MaterialExpressionScalarParameter, -1500, 400, parameter_name="Metallic", default_value=0.0)
    return c, r, m


def flat_graph(mat):
    """The material as the build scripts make it: Color, Roughness, Metallic."""
    MEL.delete_all_material_expressions(mat)
    setp(mat, "tangent_space_normal", True)
    c, r, m = params(mat)
    MEL.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    MEL.connect_material_property(r, "", unreal.MaterialProperty.MP_ROUGHNESS)
    MEL.connect_material_property(m, "", unreal.MaterialProperty.MP_METALLIC)


def detail_graph(mat, neutral):
    """Color, Roughness, Metallic as before, plus DetailTex / DetailScale / ColorVar / RoughVar / Bump / Macro /
    Accent / AccentAmt. At their defaults (all zero, the neutral texture) the result is the flat material."""
    MP = unreal.MaterialProperty
    CM = unreal.CustomMaterialOutputType
    MEL.delete_all_material_expressions(mat)
    c, r, m = params(mat)

    def scalar(name, val, y):
        return node(mat, unreal.MaterialExpressionScalarParameter, -1500, y, parameter_name=name, default_value=val)

    scale, cvar, rvar = scalar("DetailScale", 100.0, 550), scalar("ColorVar", 0.0, 700), scalar("RoughVar", 0.0, 850)
    bump, amt = scalar("Bump", 0.0, 1000), scalar("AccentAmt", 0.0, 1150)
    macro = scalar("Macro", 0.0, 1220)
    accent = node(mat, unreal.MaterialExpressionVectorParameter, -1500, 1300, parameter_name="Accent",
                  default_value=unreal.LinearColor(0.5, 0.5, 0.5, 1.0))
    tex = node(mat, unreal.MaterialExpressionTextureObjectParameter, -1500, 1550, parameter_name="DetailTex",
               texture=neutral, sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
    wp = node(mat, unreal.MaterialExpressionWorldPosition, -1500, 1800)
    piv = node(mat, unreal.MaterialExpressionObjectPositionWS, -1500, 1950)
    rel = node(mat, unreal.MaterialExpressionSubtract, -1250, 1850)
    for src, pin in ((wp, "A"), (piv, "B")):
        if not MEL.connect_material_expressions(src, "", rel, pin):
            raise RuntimeError("position did not connect")
    nrm = node(mat, unreal.MaterialExpressionVertexNormalWS, -1500, 2100)
    det = custom(mat, DETAIL_HLSL, CM.CMOT_FLOAT4,
                 {"D": (rel, ""), "N": (nrm, ""), "Scale": (scale, ""), "Bump": (bump, ""), "Macro": (macro, ""),
                  "Tex": (tex, "")},
                 -1000, 1500, "Surface detail")
    col = custom(mat, COLOR_HLSL, CM.CMOT_FLOAT3,
                 {"Base": (c, ""), "Acc": (accent, ""), "Det": (det, ""), "CVar": (cvar, ""),
                  "AAmt": (amt, "")}, -600, 0, "Surface colour")
    rough = custom(mat, ROUGH_HLSL, CM.CMOT_FLOAT1,
                   {"Rough": (r, ""), "RVar": (rvar, ""), "Det": (det, "")}, -600, 300, "Surface roughness")
    for e, prop in ((col, MP.MP_BASE_COLOR), (rough, MP.MP_ROUGHNESS), (m, MP.MP_METALLIC)):
        if not MEL.connect_material_property(e, "", prop):
            raise RuntimeError(f"{prop} did not connect")
    # the bump: the node's normal is in world space, so the material must say so; if either part fails, no bump
    wn = node(mat, unreal.MaterialExpressionComponentMask, -600, 600, r=True, g=True, b=True, a=False)
    ok = MEL.connect_material_expressions(det, "", wn, "") and setp(mat, "tangent_space_normal", False)
    if ok and getattr(MP, "MP_NORMAL", None) is not None and MEL.connect_material_property(wn, "", MP.MP_NORMAL):
        return True
    setp(mat, "tangent_space_normal", True)
    warn(f"{mat.get_name()}: fine bump not connected (tone and roughness detail still are)")
    return False


def masters(how, neutral):
    out = []
    for path in MASTERS:
        if not EAL.does_asset_exist(path):
            continue
        mat = EAL.load_asset(path)
        made = "flat"
        if how == "detail" and neutral is not None:
            try:
                made = "detail with bump" if detail_graph(mat, neutral) else "detail"
            except Exception as exc:
                warn(f"{mat.get_name()}: detail not built ({exc}); left flat")
                flat_graph(mat)
        else:
            flat_graph(mat)
        MEL.recompile_material(mat)
        EAL.save_loaded_asset(mat)
        log(f"{mat.get_name()}: {made}")
        if made != "flat":
            out.append(mat)
    return out


def kind_of(name, table):
    if any(re.search(rx, name) for rx in table["skip"]):
        return None
    low = name.lower()
    return next((kind for word, kind in table["rules"] if word in low), None)


def detail_values(mi, k, texture):
    """One kind's detail on one material instance. -> the names of the values that did not take (none = all good).

    An instance made earlier in the same Unreal session (the production step makes MI_Prod_* just before this one
    runs) still holds its parent's old list of parameters, from before the parent was rebuilt with the detail on it.
    Giving it its parent again makes it read the list afresh. Unreal's own yes/no answer from the setter is not
    relied on (it said no for every MI_Prod_* on Rob's Mac, 2026-12-06): each value is read back instead."""
    par = mi.get_editor_property("parent")
    if par:
        MEL.set_material_instance_parent(mi, par)
    MEL.set_material_instance_texture_parameter_value(mi, "DetailTex", texture)
    missed = []
    for pn, val in (("DetailScale", k["tile_m"] * 100.0), ("ColorVar", k["tone"]), ("RoughVar", k["rough"]),
                    ("Bump", k["bump"]), ("AccentAmt", k.get("accent", 0.0)), ("Macro", k.get("macro", 0.0))):
        MEL.set_material_instance_scalar_parameter_value(mi, pn, float(val))
        try:
            got = float(MEL.get_material_instance_scalar_parameter_value(mi, pn))
        except Exception:
            got = None
        if got is None or abs(got - float(val)) > 1e-3 * max(1.0, abs(float(val))):
            missed.append(pn)
    return missed


def instances(mats, table, tex):
    """Give every instance of the surface materials the detail of its kind."""
    parents = {m.get_name() for m in mats}
    counts, plain = {}, []
    seen = set()
    for d in INSTANCE_DIRS:
        if not EAL.does_directory_exist(d):
            continue
        for path in EAL.list_assets(d, True, False):
            base = str(path).split("/")[-1].split(".")[0]
            if not base.startswith("MI_") or path in seen:
                continue
            seen.add(path)
            mi = EAL.load_asset(str(path).split(".")[0])
            if not isinstance(mi, unreal.MaterialInstanceConstant):
                continue
            par = mi.get_editor_property("parent")
            if not par or par.get_name() not in parents:
                continue
            kind = kind_of(base, table)
            if kind is None or tex.get(kind) is None:
                plain.append(base)
                continue
            k = table["kinds"][kind]
            missed = detail_values(mi, k, tex[kind])
            if k.get("accent"):
                c = MEL.get_material_instance_vector_parameter_value(mi, "Color")
                dark = (0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b) < 0.15
                vein = unreal.LinearColor(0.62, 0.50, 0.32, 1.0) if dark else unreal.LinearColor(c.r * 0.45, c.g * 0.45, c.b * 0.45, 1.0)
                MEL.set_material_instance_vector_parameter_value(mi, "Accent", vein)
            if missed:
                warn(f"{base}: detail values not taken ({', '.join(missed)})")
            MEL.update_material_instance(mi)
            EAL.save_loaded_asset(mi)
            counts[kind] = counts.get(kind, 0) + 1
    total = sum(counts.values())
    log(f"surface detail: {total} finishes (" + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) + ")"
        if total else "surface detail: no finishes found (build the venue first)")
    if plain:
        log(f"left plain: {len(plain)} ({', '.join(sorted(plain)[:12])}{', ...' if len(plain) > 12 else ''})")
    return total


# ---------------- the stadium's own shell ----------------
SHELL_DEST = f"{DEST}/Shell"
SHELL_MESH = "SM_Stadium_Main_"
WALK_LABEL = "SV_Walk_"          # the bowl's treads and aisle stairs (sv_walk.py): the same concrete as the bowl
WALK_FINISH = "BowlConcrete"
WALK_ORIGINAL = "/Game/Venues/Stadium_Main/Sofi_stadium_B_C_Gray"   # what sv_walk.py gives them


def plain(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def shell_finish(table, tex, parent, detailed, name, made):
    """MI_Shell_<name>: one finish of the shell, from look.json's "shell" table."""
    if name in made:
        return made[name]
    row = next(r for r in table["shell"] if r["name"] == name)
    path = f"{SHELL_DEST}/MI_Shell_{name}"
    if EAL.does_asset_exist(path):
        mi = EAL.load_asset(path)
    else:
        mi = unreal.AssetToolsHelpers.get_asset_tools().create_asset(
            f"MI_Shell_{name}", SHELL_DEST, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    MEL.set_material_instance_parent(mi, parent)
    MEL.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*row["color"], 1.0))
    MEL.set_material_instance_scalar_parameter_value(mi, "Roughness", float(row["roughness"]))
    MEL.set_material_instance_scalar_parameter_value(mi, "Metallic", float(row["metallic"]))
    if detailed and tex.get(row["kind"]) is not None:
        detail_values(mi, table["kinds"][row["kind"]], tex[row["kind"]])
    MEL.update_material_instance(mi)
    EAL.save_loaded_asset(mi)
    made[name] = mi
    return mi


def shell(how, table, tex, mats):
    """The purchased stadium model arrives with one flat colour per material. Every part of it that is in the level
    (the bowl, its frame, the roof, the inner structure, also the cut copies the other steps place) gets our own
    finishes instead: cast concrete in formwork panels, paint, seamed cladding. Nothing in the model's own assets
    is changed: the finishes are set on the actors, and --shell original takes them off again."""
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    parts = sorted({r["part"] for r in table.get("shell", [])}, key=len, reverse=True)
    rows = {(r["part"], plain(r["slot"])): r["name"] for r in table.get("shell", [])}
    parent = mats[0] if mats else (EAL.load_asset(MASTERS[0]) if EAL.does_asset_exist(MASTERS[0]) else None)
    if how == "detail" and parent is None:
        warn("shell finishes not applied: M_Prod_Surface is not in the project yet (build the production first)")
        return
    made, n_set, n_back, missed = {}, 0, 0, set()
    for a in sub.get_all_level_actors():
        if how == "detail" and a.get_actor_label().startswith(WALK_LABEL):
            mi = shell_finish(table, tex, parent, bool(mats), WALK_FINISH, made)
            for c in a.get_components_by_class(unreal.InstancedStaticMeshComponent):
                c.set_material(0, mi)
                n_set += 1
            continue
        if how != "detail" and a.get_actor_label().startswith(WALK_LABEL) and EAL.does_asset_exist(WALK_ORIGINAL):
            for c in a.get_components_by_class(unreal.InstancedStaticMeshComponent):
                c.set_material(0, EAL.load_asset(WALK_ORIGINAL))
                n_back += 1
            continue
        if isinstance(a, unreal.StaticMeshActor):
            comp = a.static_mesh_component
            mesh = comp.get_editor_property("static_mesh") if comp else None
            name = mesh.get_name() if mesh else ""
            rest = name[len(SHELL_MESH):]
            part = next((p for p in parts if rest == p or rest.startswith(p + "_")), None) if name.startswith(SHELL_MESH) else None
            if part is None:
                continue
            for i, slot in enumerate(mesh.get_editor_property("static_materials")):
                if how != "detail":
                    comp.set_material(i, slot.get_editor_property("material_interface"))
                    n_back += 1
                    continue
                keys = [plain(slot.get_editor_property("material_slot_name"))]
                src = slot.get_editor_property("material_interface")
                if src:
                    keys.append(plain(src.get_name()))
                finish = next((rows[(part, k)] for k in keys if (part, k) in rows), None)
                if finish is None:
                    missed.add(f"{part}: {slot.get_editor_property('material_slot_name')}")
                    continue
                comp.set_material(i, shell_finish(table, tex, parent, bool(mats), finish, made))
                n_set += 1
    if how == "detail":
        log(f"shell: {n_set} surfaces of the stadium itself given {len(made)} finishes"
            + ("" if mats else " (flat colours: the detail material was not built)"))
        if missed:
            log(f"shell: left as they were: {', '.join(sorted(missed))}")
    else:
        log(f"shell: {n_back} surfaces back on the stadium model's own materials")


# ---------------- lens ----------------
def lens(gi):
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    for a in list(sub.get_all_level_actors()):
        if a.get_actor_label() == POST:
            sub.destroy_actor(a)
    ppv = sub.spawn_actor_from_class(unreal.PostProcessVolume, unreal.Vector(0, 0, 0))
    ppv.set_actor_label(POST)
    ppv.set_folder_path("Show/Look")
    setp(ppv, "unbound", True)
    setp(ppv, "priority", 1.0)
    s = ppv.get_editor_property("settings")
    rows = [("ambient_occlusion_intensity", 0.6), ("ambient_occlusion_radius", 120.0),
            ("screen_space_reflection_intensity", 100.0), ("screen_space_reflection_quality", 60.0),
            ("screen_space_reflection_max_roughness", 0.6),
            ("film_grain_intensity", 0.12), ("scene_fringe_intensity", 0.2),
            ("color_contrast", unreal.Vector4(1.05, 1.05, 1.05, 1.0))]
    refl = getattr(unreal, "ReflectionMethod", None)
    if refl is not None and hasattr(refl, "SCREEN_SPACE"):
        rows.append(("reflection_method", refl.SCREEN_SPACE))
    if gi == "screen":
        dgi = getattr(unreal, "DynamicGlobalIlluminationMethod", None)
        if dgi is not None and hasattr(dgi, "SCREEN_SPACE"):
            rows.append(("dynamic_global_illumination_method", dgi.SCREEN_SPACE))
        else:
            warn("screen-space bounce light is not available in this Unreal")
    n = 0
    for k, v in rows:
        n += bool(setp(s, "override_" + k, True) and setp(s, k, v))
    setp(ppv, "settings", s)
    log(f"lens: {n} of {len(rows)} settings on {POST} (contact shading, reflections, grain, fringe, contrast"
        f"{', bounce light' if gi == 'screen' else ''})")


# ---------------- read-out ----------------
def readout():
    log("look read-out (what this editor renders with):")
    for cv in ("r.DynamicGlobalIlluminationMethod", "r.ReflectionMethod", "r.Shadow.Virtual.Enable",
               "r.AntiAliasingMethod", "r.ScreenPercentage", "r.Mobile.ShadingPath"):
        try:
            log(f"  {cv} = {unreal.SystemLibrary.get_console_variable_int_value(cv)}")
        except Exception as exc:
            log(f"  {cv}: {exc}")
    try:
        saved = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir())
        found = False
        for root, _, files in os.walk(os.path.join(saved, "Config")):
            if "GameUserSettings.ini" not in files:
                continue
            text = open(os.path.join(root, "GameUserSettings.ini"), errors="replace").read()
            m = re.search(r"\[ScalabilityGroups\](.*?)(?:\n\[|\Z)", text, re.S)
            if m:
                found = True
                vals = " ".join(x.strip() for x in m.group(1).strip().splitlines() if x.strip())
                log(f"  quality levels ({os.path.basename(root)}; 0 low .. 3 epic): {vals}")
        if not found:
            log("  quality levels: not saved yet (the editor is on its defaults)")
    except Exception as exc:
        log(f"  quality levels: {exc}")


def main():
    a = args()
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not les.load_level(a.level):
        raise RuntimeError(f"could not load {a.level}")
    table = json.load(open(os.path.join(SRC, "look.json")))
    tex = {}
    if a.surfaces == "detail":
        tex = {k: import_detail(v["tex"]) for k, v in table["kinds"].items()}
    mats = masters(a.surfaces, tex.get("none"))
    if mats:
        instances(mats, table, tex)
    elif a.surfaces == "detail":
        warn("surface detail not applied: no surface material was upgraded")
    shell(a.shell, table, tex, mats)
    if a.lens == "on":
        lens(a.gi)
    else:
        sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        for x in list(sub.get_all_level_actors()):
            if x.get_actor_label() == POST:
                sub.destroy_actor(x)
        log("lens: off")
    readout()
    les.save_current_level()
    log("look pass done: press Play")


main()
