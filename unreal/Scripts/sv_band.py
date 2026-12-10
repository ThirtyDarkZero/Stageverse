"""Arizona Rae's live band in the show (used by build_show.py --band).

Reads unreal/SourceArt/Band/band_manifest.json (pipeline/band/build_band.py) and:
  - imports the LED risers (kit frame, placed at the kit origin like the steel) and each player's gear (drum kit,
    keys rig, DJ booth, amps), placed at the player's spot facing the crowd, turned in toward the centre;
  - imports each player (the scanned people in the Thirty Dark Zero FC kit, holding their instruments) with their
    own skeleton, and their two loops (Play, Idle);
  - gives the players and the risers real materials: skin with subsurface scattering where the texture's alpha says
    skin, matte fabric elsewhere; glowing LED fascia; chrome, cymbal brass, gloss drum shells;
  - keys each player in the show sequence: Play for every song at song BPM / 120 from the song's first downbeat
    (so every strum and hit lands on the music), Idle in the gaps and during the walk-on.
"""
import json
import math
import os

import unreal

DEST = "/Game/Band"
# slot: (colour, roughness, metallic, emissive)
SURF = {
    "BandBlack": ((0.02, 0.02, 0.02), 0.6, 0.0, 0.0), "BandCarpet": ((0.012, 0.012, 0.012), 0.95, 0.0, 0.0),
    "BandLED": ((0.05, 0.35, 1.0), 0.3, 0.0, 6.0), "BandTape": ((0.9, 0.9, 0.9), 0.5, 0.0, 0.0),
    "Chrome": ((0.85, 0.85, 0.87), 0.12, 1.0, 0.0), "DrumShell": ((0.03, 0.03, 0.035), 0.12, 0.3, 0.0),
    "DrumHead": ((0.88, 0.86, 0.8), 0.5, 0.0, 0.0), "Cymbal": ((0.75, 0.55, 0.2), 0.22, 1.0, 0.0),
    "KickLogo": ((1.0, 1.0, 1.0), 0.4, 0.0, 4.0), "DrumThrone": ((0.02, 0.02, 0.02), 0.7, 0.0, 0.0),
    "DrumRug": ((0.05, 0.04, 0.04), 1.0, 0.0, 0.0), "Speaker": ((0.03, 0.03, 0.03), 0.9, 0.0, 0.0),
    "AmpHead": ((0.02, 0.02, 0.02), 0.5, 0.0, 0.0), "AmpPanel": ((0.7, 0.6, 0.3), 0.3, 1.0, 0.0),
    "KeysBody": ((0.02, 0.02, 0.02), 0.35, 0.0, 0.0), "KeysWhite": ((0.92, 0.92, 0.9), 0.3, 0.0, 0.0),
    "KeysBlack": ((0.01, 0.01, 0.01), 0.3, 0.0, 0.0), "KeysPanel": ((0.4, 0.05, 0.05), 0.4, 0.0, 2.0),
    "BoothFacade": ((0.9, 0.75, 0.3), 0.3, 0.0, 5.0), "DJGear": ((0.04, 0.04, 0.045), 0.4, 0.2, 0.0),
    "Screen": ((0.2, 0.4, 0.9), 0.2, 0.0, 3.0), "GuitarBody": ((0.01, 0.01, 0.01), 0.08, 0.1, 0.0),
    "BassBody": ((0.75, 0.6, 0.15), 0.1, 0.3, 0.0), "GuitarNeck": ((0.75, 0.55, 0.3), 0.4, 0.0, 0.0),
    "Fretboard": ((0.1, 0.06, 0.03), 0.5, 0.0, 0.0), "Pickguard": ((0.06, 0.06, 0.06), 0.15, 0.0, 0.0),
    "Strap": ((0.03, 0.03, 0.03), 0.8, 0.0, 0.0), "Stick": ((0.8, 0.65, 0.4), 0.5, 0.0, 0.0),
    "Headphones": ((0.02, 0.02, 0.02), 0.3, 0.2, 0.0),
}


def _setp(o, k, v, log):
    try:
        o.set_editor_property(k, v)
    except Exception as e:  # engine-version differences: warn, keep going
        log(f"band: could not set {k}: {e}")


def _tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def _fresh(path):
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)


# ---------------------------------------------------------------- materials
def surface_master(log):
    mel = unreal.MaterialEditingLibrary
    path = f"{DEST}/Materials/M_Band_Surface"
    _fresh(path)
    mat = _tools().create_asset("M_Band_Surface", f"{DEST}/Materials", unreal.Material, unreal.MaterialFactoryNew())
    c = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, -500, 0)
    _setp(c, "parameter_name", "Color", log)
    mel.connect_material_property(c, "", unreal.MaterialProperty.MP_BASE_COLOR)
    for i, (n, prop) in enumerate((("Roughness", unreal.MaterialProperty.MP_ROUGHNESS),
                                   ("Metallic", unreal.MaterialProperty.MP_METALLIC))):
        s = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -500, 200 + 120 * i)
        _setp(s, "parameter_name", n, log)
        mel.connect_material_property(s, "", prop)
    g = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, 500)
    _setp(g, "parameter_name", "Glow", log)
    m = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 450)
    mel.connect_material_expressions(c, "", m, "A")
    mel.connect_material_expressions(g, "", m, "B")
    mel.connect_material_property(m, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def surface_instance(master, slot, log):
    mel = unreal.MaterialEditingLibrary
    name = f"MI_Band_{slot}"
    _fresh(f"{DEST}/Materials/{name}")
    mi = _tools().create_asset(name, f"{DEST}/Materials", unreal.MaterialInstanceConstant,
                               unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, master)
    col, rough, metal, glow = SURF.get(slot, SURF["BandBlack"])
    mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
    mel.set_material_instance_scalar_parameter_value(mi, "Roughness", rough)
    mel.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
    mel.set_material_instance_scalar_parameter_value(mi, "Glow", glow)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)
    return mi


def textured_master(log):
    """M_Band_Textured: the Hyper3D gear and instruments keep their own textures (Albedo; Emissive x Glow where
    screens and LEDs light up)."""
    mel = unreal.MaterialEditingLibrary
    path = f"{DEST}/Materials/M_Band_Textured"
    _fresh(path)
    mat = _tools().create_asset("M_Band_Textured", f"{DEST}/Materials", unreal.Material, unreal.MaterialFactoryNew())
    _setp(mat, "used_with_skeletal_mesh", True, log)
    t = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
    _setp(t, "parameter_name", "Albedo", log)
    mel.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    for i, (n, prop) in enumerate((("Roughness", unreal.MaterialProperty.MP_ROUGHNESS),
                                   ("Metallic", unreal.MaterialProperty.MP_METALLIC))):
        sc = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -500, 250 + 120 * i)
        _setp(sc, "parameter_name", n, log)
        mel.connect_material_property(sc, "", prop)
    e = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 500)
    _setp(e, "parameter_name", "Emissive", log)
    black = unreal.EditorAssetLibrary.load_asset("/Engine/EngineResources/Black")
    if black:
        _setp(e, "texture", black, log)
    g = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -700, 750)
    _setp(g, "parameter_name", "Glow", log)
    m = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 600)
    mel.connect_material_expressions(e, "RGB", m, "A")
    mel.connect_material_expressions(g, "", m, "B")
    mel.connect_material_property(m, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


_TEXTURED = []


def textured_instance(slot, src, log):
    """Tex_<name> slot -> MI_Band_Tex_<name> with T_Gear_<name>.png (and _E.png) from the band folder."""
    if not _TEXTURED:
        _TEXTURED.append(textured_master(log))
    mel = unreal.MaterialEditingLibrary
    name = slot[len("Tex_"):]
    dest = f"{DEST}/Gear"
    mi_name = f"MI_Band_Tex_{name}"
    _fresh(f"{DEST}/Materials/{mi_name}")
    mi = _tools().create_asset(mi_name, f"{DEST}/Materials", unreal.MaterialInstanceConstant,
                               unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, _TEXTURED[0])
    png = os.path.join(src, f"T_Gear_{name}.png")
    if os.path.exists(png):
        mel.set_material_instance_texture_parameter_value(mi, "Albedo", import_texture(png, dest, log))
    else:
        log(f"band: no {png}")
    epng = os.path.join(src, f"T_Gear_{name}_E.png")
    glow = 0.0
    if os.path.exists(epng):
        mel.set_material_instance_texture_parameter_value(mi, "Emissive", import_texture(epng, dest, log))
        glow = 4.0  # screens and LEDs read under the show lights
    mel.set_material_instance_scalar_parameter_value(mi, "Glow", glow)
    metal = 0.8 if name in ("drum_kit",) else 0.0
    mel.set_material_instance_scalar_parameter_value(mi, "Roughness", 0.4)
    mel.set_material_instance_scalar_parameter_value(mi, "Metallic", metal)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)
    return mi


RISER_LED_MI = "/Game/Production/Materials/MI_Prod_LED_Riser"  # built by build_production.py's LED step
RISER_LED_KEYS = ("BandLED", "BoothFacade")  # without it these keep their flat glow


def _material_for(slot, master, cache, src, log):
    """The band material for a slot name: Tex_<name> gets its Hyper3D textures, the rest a flat SURF colour."""
    if slot.startswith("Tex_"):
        key = slot.split(".")[0]
        if key not in cache:
            cache[key] = textured_instance(key, src, log)
        return cache[key]
    key = next((k for k in SURF if slot == k or slot.startswith(k + "_") or slot.startswith(k + ".")), None) or "BandBlack"
    if key in RISER_LED_KEYS:  # the risers' LED faces play the show's visual production (build_production.py)
        if key not in cache and unreal.EditorAssetLibrary.does_asset_exist(RISER_LED_MI):
            cache[key] = unreal.EditorAssetLibrary.load_asset(RISER_LED_MI)
            log(f"band: {key} -> {RISER_LED_MI}")
        if key in cache:
            return cache[key]
    if key not in cache:  # not setdefault: surface_instance deletes and remakes the asset a cached one is
        cache[key] = surface_instance(master, key, log)
    return cache[key]


def _is_person(slot):
    return slot.startswith("M_rp") or slot.startswith("M_Person") or "rigged" in slot


SKIN_HLSL = r"""
float3 c = pow(saturate(C), 1.0 / 2.2);
float mx = max(max(c.r, c.g), c.b);
float mn = min(min(c.r, c.g), c.b);
float sat = (mx - mn) / max(mx, 1e-3);
float s = smoothstep(-0.01, 0.02, c.r - c.g) * smoothstep(-0.02, 0.01, c.g - c.b * 0.85)
        * smoothstep(0.15, 0.22, sat) * (1.0 - smoothstep(0.7, 0.8, sat))
        * smoothstep(0.13, 0.18, mx) * smoothstep(0.04, 0.08, c.r - c.b);
return UseAlpha > 0.5 ? A : s;
"""


def person_master(log):
    """M_SV_Person, the realism pass for everyone on stage (band, dancers, Arizona): their own albedo, and a skin
    mask (the texture's alpha for the band, otherwise worked out from the colour in the shader). Skin gets
    subsurface scattering with a warm scatter colour, a soft sheen (roughness 0.42, specular 0.38); hair and fabric
    stay matte (roughness 0.8, specular 0.25), so faces stop looking like painted plastic under the show lights."""
    mel = unreal.MaterialEditingLibrary
    path = f"{DEST}/Materials/M_SV_Person"
    _fresh(path)
    mat = _tools().create_asset("M_SV_Person", f"{DEST}/Materials", unreal.Material, unreal.MaterialFactoryNew())
    _setp(mat, "shading_model", unreal.MaterialShadingModel.MSM_SUBSURFACE, log)
    _setp(mat, "used_with_skeletal_mesh", True, log)
    t = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, 0)
    _setp(t, "parameter_name", "Albedo", log)
    mel.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    ua = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -900, 300)
    _setp(ua, "parameter_name", "UseAlpha", log)
    sk = mel.create_material_expression(mat, unreal.MaterialExpressionCustom, -600, 200)
    _setp(sk, "code", SKIN_HLSL, log)
    _setp(sk, "output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT1, log)
    _setp(sk, "description", "skin mask", log)
    ins = []
    for n in ("C", "A", "UseAlpha"):
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", n)
        ins.append(ci)
    _setp(sk, "inputs", ins, log)
    mel.connect_material_expressions(t, "RGB", sk, "C")
    mel.connect_material_expressions(t, "A", sk, "A")
    mel.connect_material_expressions(ua, "", sk, "UseAlpha")

    def lerp(a, b, y):
        n = mel.create_material_expression(mat, unreal.MaterialExpressionLinearInterpolate, -300, y)
        for pin, v in (("A", a), ("B", b)):
            k = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -450, y + (0 if pin == "A" else 60))
            _setp(k, "r", v, log)
            mel.connect_material_expressions(k, "", n, pin)
        mel.connect_material_expressions(sk, "", n, "Alpha")
        return n

    # fine detail (pores, beard, knit, lace) from the Hyper3D normal map; a flat normal when a slot has none
    nm = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, -300)
    _setp(nm, "parameter_name", "Normal", log)
    flat = unreal.EditorAssetLibrary.load_asset("/Engine/EngineMaterials/FlatNormal")
    if flat:
        _setp(nm, "texture", flat, log)
    _setp(nm, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, log)
    mel.connect_material_property(nm, "RGB", unreal.MaterialProperty.MP_NORMAL)
    mel.connect_material_property(lerp(0.8, 0.42, 200), "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(lerp(0.25, 0.38, 350), "", unreal.MaterialProperty.MP_SPECULAR)
    mel.connect_material_property(lerp(0.0, 0.6, 500), "", unreal.MaterialProperty.MP_OPACITY)  # scatter amount
    sc = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -300, 650)
    mel.connect_material_expressions(t, "RGB", sc, "A")
    k = mel.create_material_expression(mat, unreal.MaterialExpressionConstant3Vector, -500, 720)
    _setp(k, "constant", unreal.LinearColor(1.0, 0.35, 0.25, 1), log)
    mel.connect_material_expressions(k, "", sc, "B")
    try:
        mel.connect_material_property(sc, "", unreal.MaterialProperty.MP_SUBSURFACE_COLOR)
    except Exception as e:
        log(f"realism: no subsurface colour pin ({e})")
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


_MASTER = []


def person_look_slots(comp, label, log, tex, slots):
    if not _MASTER:
        _MASTER.append(person_master(log))
    mel = unreal.MaterialEditingLibrary
    name = f"MI_SV_Person_{label}"
    _fresh(f"{DEST}/Looks/{name}")
    mi = _tools().create_asset(name, f"{DEST}/Looks", unreal.MaterialInstanceConstant,
                               unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, _MASTER[0])
    mel.set_material_instance_texture_parameter_value(mi, "Albedo", tex)
    mel.set_material_instance_scalar_parameter_value(mi, "UseAlpha", 1.0)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)
    for i in slots:
        comp.set_material(i, mi)


def _is_normal_map(t):
    n = t.get_name().lower()
    return n.endswith("_n") or "normal" in n


FACET_HLSL = r"""
// one random tilt per pave stone: cells of UVFacets (1 unit = 1 stone), a hashed tilt per cell
float2 i = floor(UV);
float2 h = frac(sin(float2(dot(i, float2(127.1, 311.7)), dot(i, float2(269.5, 183.3)))) * 43758.5453) * 2.0 - 1.0;
float3 f = normalize(float3(h * Tilt, 1.0));
float3 n = N * 2.0 - 1.0;  // Rodin's normal (stone shapes), unpacked
return lerp(n, normalize(float3(n.xy + f.xy, n.z)), On);
"""


def jewel_master(log):
    """M_SV_Accessory: Rob's chains, pendants and watch. Rodin's own colour and normal maps (pave, engraving, the
    watch dial and brand), with Metallic/Roughness/Specular per instance. Facets=1 (the ice) adds a random tilt per
    stone from the second UV set (UVFacets, one unit per stone, written by hyper_jewellery.py), so each stone flashes
    on its own under the show lights instead of the piece reading as chrome, which goes black on a dark stage."""
    mel = unreal.MaterialEditingLibrary
    path = f"{DEST}/Materials/M_SV_Accessory"
    _fresh(path)
    mat = _tools().create_asset("M_SV_Accessory", f"{DEST}/Materials", unreal.Material, unreal.MaterialFactoryNew())
    _setp(mat, "used_with_skeletal_mesh", True, log)
    white = unreal.EditorAssetLibrary.load_asset("/Engine/EngineResources/WhiteSquareTexture")
    flat = unreal.EditorAssetLibrary.load_asset("/Engine/EngineMaterials/FlatNormal")
    t = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, -300)
    _setp(t, "parameter_name", "Albedo", log)
    if white:
        _setp(t, "texture", white, log)
    mel.connect_material_property(t, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
    nm = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, 0)
    _setp(nm, "parameter_name", "Normal", log)
    if flat:
        _setp(nm, "texture", flat, log)
    _setp(nm, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, log)
    uv1 = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -900, 250)
    _setp(uv1, "coordinate_index", 1, log)
    fc = mel.create_material_expression(mat, unreal.MaterialExpressionCustom, -500, 100)
    _setp(fc, "code", FACET_HLSL, log)
    _setp(fc, "output_type", unreal.CustomMaterialOutputType.CMOT_FLOAT3, log)
    _setp(fc, "description", "ice facets", log)
    ins = []
    for n in ("UV", "N", "Tilt", "On"):
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", n)
        ins.append(ci)
    _setp(fc, "inputs", ins, log)
    # the normal sampler unpacks to -1..1; repack so the custom node sees 0..1 like a texture
    rp = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -700, 0)
    mel.connect_material_expressions(nm, "RGB", rp, "A")
    k5 = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -800, 80)
    _setp(k5, "r", 0.5, log)
    mel.connect_material_expressions(k5, "", rp, "B")
    ad = mel.create_material_expression(mat, unreal.MaterialExpressionAdd, -600, 0)
    mel.connect_material_expressions(rp, "", ad, "A")
    mel.connect_material_expressions(k5, "", ad, "B")
    mel.connect_material_expressions(uv1, "", fc, "UV")
    mel.connect_material_expressions(ad, "", fc, "N")
    y = 300
    for name, v, pin in (("Tilt", 0.3, "Tilt"), ("Facets", 0.0, "On")):
        sp = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -800, y)
        _setp(sp, "parameter_name", name, log)
        _setp(sp, "default_value", v, log)
        mel.connect_material_expressions(sp, "", fc, pin)
        y += 100
    mel.connect_material_property(fc, "", unreal.MaterialProperty.MP_NORMAL)
    for name, v, prop in (("Metallic", 0.6, unreal.MaterialProperty.MP_METALLIC),
                          ("Roughness", 0.05, unreal.MaterialProperty.MP_ROUGHNESS),
                          ("Specular", 1.0, unreal.MaterialProperty.MP_SPECULAR)):
        sp = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, -300, y)
        _setp(sp, "parameter_name", name, log)
        _setp(sp, "default_value", v, log)
        mel.connect_material_property(sp, "", prop)
        y += 100
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


# slot name -> (Metallic, Roughness, Specular, Facets): pave diamonds on white gold, and the carbon/rubber watch
ACCESSORY = {"jewel": (0.6, 0.05, 1.0, 1.0), "watch": (0.0, 0.35, 0.5, 0.0)}


def accessory_look(comp, i, cur, label, kind, log):
    if not _JEWEL:
        _JEWEL.append(jewel_master(log))
    mel = unreal.MaterialEditingLibrary
    try:
        used = [u for u in mel.get_used_textures(cur) if isinstance(u, unreal.Texture2D)]
    except Exception:
        used = []
    name = f"MI_SV_{kind.title()}_{label}_{i}"
    _fresh(f"{DEST}/Looks/{name}")
    mi = _tools().create_asset(name, f"{DEST}/Looks", unreal.MaterialInstanceConstant,
                               unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(mi, _JEWEL[0])
    for u in used:
        if _is_normal_map(u):
            try:
                u.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                u.set_editor_property("srgb", False)
                unreal.EditorAssetLibrary.save_loaded_asset(u)
            except Exception as e:
                log(f"realism: normal map settings ({e})")
            mel.set_material_instance_texture_parameter_value(mi, "Normal", u)
        else:
            mel.set_material_instance_texture_parameter_value(mi, "Albedo", u)
    for pname, v in zip(("Metallic", "Roughness", "Specular", "Facets"), ACCESSORY[kind]):
        mel.set_material_instance_scalar_parameter_value(mi, pname, v)
    unreal.EditorAssetLibrary.save_loaded_asset(mi)
    comp.set_material(i, mi)


_JEWEL = []


def person_look(comp, label, log, tex=None, use_alpha=False):
    """Give a skeletal mesh component the M_SV_Person look, keeping each slot's own albedo texture (found from its
    current material) unless tex is given, and its normal map when it has one (Hyper3D people). A slot whose material
    is M_Jewel_* (Rob's chains and pendants) or M_Watch gets M_SV_Accessory with its own textures. Overrides on the
    actor only; the imported assets stay as they are."""
    if not _MASTER:
        _MASTER.append(person_master(log))
    mel = unreal.MaterialEditingLibrary
    n = 0
    for i, cur in enumerate(comp.get_materials()):
        kind = next((k for k in ACCESSORY if cur is not None and k in cur.get_name().lower()), None)
        if kind:
            accessory_look(comp, i, cur, label, kind, log)
            n += 1
            continue
        albedo, normal = tex, None
        used = []
        if cur is not None:
            try:
                used = [u for u in mel.get_used_textures(cur) if isinstance(u, unreal.Texture2D)]
            except Exception:
                used = []
        normals = [u for u in used if _is_normal_map(u)]
        normal = normals[0] if normals else None
        if albedo is None:
            colour = [u for u in used if not _is_normal_map(u)]
            if colour:  # the biggest texture is the albedo atlas on the scans and on the Hyper3D people
                albedo = max(colour, key=lambda u: u.blueprint_get_size_x() * u.blueprint_get_size_y())
        if albedo is None:
            continue
        name = f"MI_SV_Person_{label}_{i}"
        _fresh(f"{DEST}/Looks/{name}")
        mi = _tools().create_asset(name, f"{DEST}/Looks", unreal.MaterialInstanceConstant,
                                   unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, _MASTER[0])
        mel.set_material_instance_texture_parameter_value(mi, "Albedo", albedo)
        if normal is not None:
            try:
                normal.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                normal.set_editor_property("srgb", False)
                unreal.EditorAssetLibrary.save_loaded_asset(normal)
            except Exception as e:
                log(f"realism: normal map settings ({e})")
            mel.set_material_instance_texture_parameter_value(mi, "Normal", normal)
        mel.set_material_instance_scalar_parameter_value(mi, "UseAlpha", 1.0 if use_alpha else 0.0)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
        comp.set_material(i, mi)
        n += 1
    log(f"realism: {label} {n} material(s) on the skin/fabric/jewel look")
    return n


def import_texture(png, dest, log):
    name = os.path.splitext(os.path.basename(png))[0]
    task = unreal.AssetImportTask()
    for k, v in (("filename", png), ("destination_path", dest), ("destination_name", name), ("replace_existing", True),
                 ("automated", True), ("save", True)):
        task.set_editor_property(k, v)
    _tools().import_asset_tasks([task])
    return unreal.EditorAssetLibrary.load_asset(f"{dest}/{name}")


# ---------------------------------------------------------------- imports
def import_static(fbx, dest, log):
    name = os.path.splitext(os.path.basename(fbx))[0]
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", dest), ("destination_name", name), ("replace_existing", True),
                 ("automated", True), ("save", True)):
        task.set_editor_property(k, v)
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", False), ("import_materials", False),
                 ("import_textures", False), ("import_animations", False),
                 ("automated_import_should_detect_type", False)):
        _setp(ui, k, v, log)
    _setp(ui, "mesh_type_to_import", unreal.FBXImportType.FBXIT_STATIC_MESH, log)
    sm = ui.get_editor_property("static_mesh_import_data")
    for k, v in (("combine_meshes", True), ("generate_lightmap_u_vs", False), ("auto_generate_collision", False),
                 ("remove_degenerates", False)):
        _setp(sm, k, v, log)
    task.set_editor_property("options", ui)
    _tools().import_asset_tasks([task])
    return unreal.EditorAssetLibrary.load_asset(f"{dest}/{name}")


def import_person(fbx, dest, log):
    """The player's skeletal mesh with its own new skeleton (same import scale as place_performer.py)."""
    name = os.path.splitext(os.path.basename(fbx))[0]
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", True), ("import_as_skeletal", True), ("import_animations", False),
                 ("import_materials", False), ("import_textures", False),
                 ("automated_import_should_detect_type", False)):
        _setp(ui, k, v, log)
    _setp(ui, "mesh_type_to_import", unreal.FBXImportType.FBXIT_SKELETAL_MESH, log)
    sk = ui.skeletal_mesh_import_data
    _setp(sk, "convert_scene", True, log)
    _setp(sk, "convert_scene_unit", False, log)
    _setp(sk, "import_uniform_scale", 100.0, log)
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", dest), ("destination_name", name), ("automated", True),
                 ("replace_existing", True), ("save", True), ("options", ui)):
        task.set_editor_property(k, v)
    _tools().import_asset_tasks([task])
    for p in task.get_editor_property("imported_object_paths"):
        o = unreal.EditorAssetLibrary.load_asset(p)
        if isinstance(o, unreal.SkeletalMesh):
            # the task's save writes only the mesh: the new skeleton and physics asset would stay unsaved, and the
            # clips imported onto that skeleton then fail to load in the next session (as place_performer.py does)
            for dep in (o.get_editor_property("skeleton"), o.get_editor_property("physics_asset")):
                if dep:
                    unreal.EditorAssetLibrary.save_loaded_asset(dep, only_if_is_dirty=False)
            unreal.EditorAssetLibrary.save_directory(dest, only_if_is_dirty=False, recursive=True)
            return o
    raise RuntimeError(f"band: no skeletal mesh came out of {fbx}")


def import_clip(fbx, skeleton, dest, log):
    name = os.path.splitext(os.path.basename(fbx))[0]
    ui = unreal.FbxImportUI()
    for k, v in (("import_mesh", False), ("import_animations", True), ("import_materials", False),
                 ("import_textures", False), ("automated_import_should_detect_type", False)):
        _setp(ui, k, v, log)
    _setp(ui, "skeleton", skeleton, log)
    _setp(ui, "mesh_type_to_import", unreal.FBXImportType.FBXIT_ANIMATION, log)
    ad = ui.anim_sequence_import_data
    _setp(ad, "convert_scene", True, log)
    _setp(ad, "convert_scene_unit", False, log)
    _setp(ad, "import_uniform_scale", 100.0, log)
    task = unreal.AssetImportTask()
    for k, v in (("filename", fbx), ("destination_path", dest), ("destination_name", name), ("automated", True),
                 ("replace_existing", True), ("save", True), ("options", ui)):
        task.set_editor_property(k, v)
    _tools().import_asset_tasks([task])
    for p in task.get_editor_property("imported_object_paths"):
        o = unreal.EditorAssetLibrary.load_asset(p)
        if isinstance(o, unreal.AnimSequence):
            return o
    return unreal.EditorAssetLibrary.load_asset(f"{dest}/{name}")


def apply_surfaces(comp, mesh, master, cache, log, src=""):
    for i, slot in enumerate(mesh.get_editor_property("static_materials")):
        n = str(slot.get_editor_property("material_slot_name"))
        comp.set_material(i, _material_for(n, master, cache, src, log))


# ---------------------------------------------------------------- the show
def first_downbeat_ms(plan, plan_path):
    """The song's first downbeat (ms) from its analysis (content/analysis/<artist>/<plan stem>.beats.json)."""
    try:
        base = os.path.dirname(os.path.abspath(plan_path))
        repo = os.path.abspath(os.path.join(base, "..", "..", ".."))
        slug = os.path.basename(base)
        stem = os.path.splitext(os.path.basename(plan_path))[0]
        b = json.load(open(os.path.join(repo, "content/analysis", slug, f"{stem}.beats.json")))
        return float(b["downbeats"][0])
    except Exception:
        return 0.0


def body_blocker(sub, pa, comp, mesh, folder, log):
    """The player blocks a line (a camera's sightline, someone walking) where the player is, and nowhere else.
    The physics asset Unreal makes on import at import_uniform_scale 100 comes out about 100x too big: the bassist's
    collision reached some 30 m off the riser, and build_video.py's sightline check sent 410 of 487 shots to re-shoot
    as 'blocked by SV_Band_Bass' (Rob 2026-12-09). So the skeletal mesh does not collide, and an invisible cylinder the
    size of the player's mesh stands in for the body (label SV_Band_<role>_Body, rebuilt with the band)."""
    try:
        comp.set_collision_profile_name("NoCollision")
        comp.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
    except Exception as e:
        log(f"band: could not turn off {pa.get_actor_label()}'s physics-asset collision ({e})")
    cyl = unreal.EditorAssetLibrary.load_asset("/Engine/BasicShapes/Cylinder")  # 100 cm across and tall, pivot centred
    if not cyl:
        log(f"band: no /Engine/BasicShapes/Cylinder: {pa.get_actor_label()} has no collision")
        return
    b = mesh.get_bounds()
    loc = pa.get_actor_location()
    across = max(30.0, min(60.0, 2 * min(b.box_extent.x, b.box_extent.y)))  # the torso, not the arms or the bass neck
    tall = 2 * b.box_extent.z
    ba = sub.spawn_actor_from_class(unreal.StaticMeshActor,
                                    unreal.Vector(loc.x + b.origin.x, loc.y + b.origin.y, loc.z + b.origin.z),
                                    pa.get_actor_rotation())
    ba.set_actor_label(f"{pa.get_actor_label()}_Body")
    ba.set_folder_path(folder)
    c = ba.static_mesh_component
    c.set_mobility(unreal.ComponentMobility.MOVABLE)
    c.set_static_mesh(cyl)
    ba.set_actor_scale3d(unreal.Vector(across / 100.0, across / 100.0, tall / 100.0))
    c.set_collision_profile_name("BlockAll")
    c.set_editor_property("cast_shadow", False)
    c.set_visibility(False)
    ba.set_actor_hidden_in_game(True)
    ba.attach_to_actor(pa, "", unreal.AttachmentRule.KEEP_WORLD, unreal.AttachmentRule.KEEP_WORLD,
                       unreal.AttachmentRule.KEEP_WORLD, False)


def build(ctx):
    """ctx: dict with a, seq, sub, songs, plan_paths, offsets, end_ms, fr, world_pt, to_yaw, anim_track, log."""
    a, log, sub = ctx["a"], ctx["log"], ctx["sub"]
    src = a.band if os.path.isdir(a.band) else os.path.dirname(a.band)
    man = json.load(open(os.path.join(src, "band_manifest.json")))
    for x in sub.get_all_level_actors():
        if x.get_actor_label().startswith("SV_Band_"):
            sub.destroy_actor(x)
    master, cache = surface_master(log), {}
    world_pt, to_yaw = ctx["world_pt"], ctx["to_yaw"]
    folder = f"Show/{man['stageKit']}/Band"
    risers = import_static(os.path.join(src, man["risers"]), f"{DEST}/Meshes", log)
    ra = sub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*world_pt(0, 0, 0)))
    ra.set_actor_label("SV_Band_Risers")
    ra.set_folder_path(folder)
    ra.static_mesh_component.set_static_mesh(risers)
    apply_surfaces(ra.static_mesh_component, risers, master, cache, log)
    seq = ctx["seq"]
    n = 0
    for pl in man["players"]:
        role = pl["role"]
        x, y, z = pl["at_m"]
        h = math.radians(pl["heading_deg"])
        loc = unreal.Vector(*world_pt(x, y, z))
        yaw = to_yaw(math.cos(h), -math.sin(h))  # kit heading -> world (kit +y is world -y)
        rot = unreal.Rotator(0, 0, yaw)
        gear = import_static(os.path.join(src, pl["gear"]), f"{DEST}/Meshes", log)
        ga = sub.spawn_actor_from_class(unreal.StaticMeshActor, loc, rot)
        ga.set_actor_label(f"SV_Band_{role}_Gear")
        ga.set_folder_path(folder)
        ga.static_mesh_component.set_static_mesh(gear)
        apply_surfaces(ga.static_mesh_component, gear, master, cache, log, src)
        dest = f"{DEST}/{role}"
        mesh = import_person(os.path.join(src, pl["mesh"]), dest, log)
        skel = mesh.get_editor_property("skeleton")
        tex = import_texture(os.path.join(src, f"T_Band_{role}.png"), dest, log)
        imp = ctx.get("import_anim")  # build_show.import_anim: the clip import that works on Rob's Mac
        clips = {m: (imp(os.path.join(src, c["file"]), skel, f"{dest}/Anims") if imp else
                     import_clip(os.path.join(src, c["file"]), skel, f"{dest}/Anims", log))
                 for m, c in pl["clips"].items()}
        pa = sub.spawn_actor_from_class(unreal.SkeletalMeshActor, loc, rot)
        pa.set_actor_label(f"SV_Band_{role}")
        pa.set_folder_path(folder)
        comp = pa.get_editor_property("skeletal_mesh_component")
        try:
            comp.set_skeletal_mesh_asset(mesh)
        except Exception:
            comp.set_editor_property("skeletal_mesh", mesh)
        body_blocker(sub, pa, comp, mesh, folder, log)
        mats = mesh.get_editor_property("materials")
        for i, m in enumerate(mats):
            slot = str(m.get_editor_property("material_slot_name")).split(".")[0]
            if not _is_person(slot):  # held instruments: guitar, sticks, headphones
                comp.set_material(i, _material_for(slot, master, cache, src, log))
        if tex:  # the person: club-kit texture, skin from its alpha
            skin_slots = [i for i, m in enumerate(mats)
                          if _is_person(str(m.get_editor_property("material_slot_name")))]
            person_look_slots(comp, role, log, tex, skin_slots)
        # the loops: Play for each song at song BPM / 120 from its first downbeat; Idle everywhere else
        spans, t = [], 0.0
        play, idle = clips.get("Play"), clips.get("Idle")
        loop_bpm = float(man.get("loopBpm", 120.0))
        for (p, _), off, ppath in zip(ctx["songs"], ctx["offsets"], ctx["plan_paths"]):
            dur = p["sections"][-1]["endMs"]
            bpm = float(p["bpm"])
            rate = bpm / loop_bpm
            if rate > 1.3:  # very fast songs: play in half time
                rate /= 2
            if off > t and idle:
                spans.append((t, off, idle, 1.0))
            if p.get("changeover") and role != "DJ" and idle:  # the DJ's changeover: the band stands down
                spans.append((off, off + dur, idle, 1.0))
                t = off + dur
                continue
            db = first_downbeat_ms(p, ppath)
            spans.append((off, off + dur, play, rate, db * rate))
            t = off + dur
        if ctx["end_ms"] > t and idle:
            spans.append((t, ctx["end_ms"], idle, 1.0))
        binding = seq.add_possessable(pa)
        ctx["anim_track"](binding, spans)
        n += 1
        log(f"band: {role} ({pl['person']}) on {pl['riser']}, {len(spans)} sections")
    log(f"band: {n} players, risers and gear placed")
    return n
