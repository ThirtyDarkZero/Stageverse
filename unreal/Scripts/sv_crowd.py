"""The sold-out stadium crowd for build_production.py --steps crowd (UE 5.3, no Nanite).

Reads the bake from pipeline/crowd/bake_crowd.py (unreal/SourceArt/Crowd/Baked/crowd_bake.json): 20 fans (8 men
dressed for a night out, 12 women on the dancers' figures in concert outfits), each a static mesh with 3 LODs plus
a pair of vertex animation textures (VAT) holding 8 crowd moves. One material,
M_CrowdVAT, plays them on the GPU:
  - which move: MPC_ShowLights CrowdEnergy (keyed per section by the lighting script) picks the energy band
    (calm, groove, cheer, peak) with each fan's own temperament, and CrowdHit (the blinder hits) sends the keen half
    into the peak moves (jumps, arms up);
  - when: locked to the show's beat clock (Beat / BPM / FreeRun, like the LED and the lights), so claps and jumps
    land on the music, each fan offset by whole beats so the house doesn't move as one;
  - colour: every fan's clothes take a colour from a palette per instance and per role (the men's and the women's
    garments have their own roles and palettes), skin matches the scanned face, faces use their photo texture;
  - depth: a packed crowd shades itself, so each fan is full colour at head and shoulders and falls away below the
    chest (the shadows are off for speed, this stands in for them), and whatever faces the stage picks up the light
    of the big screens (LedBright), fading with distance: from behind, the floor reads as dark figures with lit edges.
Phone lights: a small light above a share of the fans (Prod_CrowdPhones), most of them out in the quiet songs.
Places a fan at every sold bowl seat (standing at the seat, facing the way it faces; side-view seats sold, killed
seats and production kills empty) and on the floor (every chair, the GA pits at 2.5 people per square metre),
as Hierarchical Instanced Static Mesh components under Prod_CrowdBowl and Prod_CrowdFloor.
"""
import json
import math
import os
import random

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SRC = os.path.join(REPO, "unreal/SourceArt/Crowd")
DEST = "/Game/Production/Crowd"
ROLES = {"top": 0, "outer": 1, "bottom": 2, "shoes": 3, "socks": 4, "belt": 5, "skin": 6, "scan": 7, "hair": 8,
         "wtop": 9, "wbottom": 10, "wdenim": 11, "wouter": 12, "wshoes": 13}
# linear colours, picked per fan and per role. Rob, 2026-12-06: the men are dressed for a night out (shirts, knits,
# slacks, dark denim, dress shoes), the women in concert outfits (the w... roles: fitted tops, minis, shorts, leather,
# boots). Black and white lead, with a few strong colours.
PALETTE = {
    # no khaki, mustard, olive or brown: mixed over 100,000 people those are what turn a crowd to mud
    "top": [(0.010, 0.010, 0.011), (0.012, 0.012, 0.014), (0.014, 0.014, 0.016), (0.78, 0.78, 0.76), (0.72, 0.72, 0.72),
            (0.70, 0.66, 0.56), (0.05, 0.05, 0.055), (0.20, 0.004, 0.02), (0.008, 0.016, 0.085), (0.006, 0.07, 0.05),
            (0.012, 0.012, 0.014), (0.30, 0.42, 0.62), (0.62, 0.36, 0.40)],
    "outer": [(0.012, 0.012, 0.012), (0.014, 0.014, 0.016), (0.78, 0.78, 0.76), (0.70, 0.66, 0.56), (0.008, 0.016, 0.085),
              (0.20, 0.004, 0.02), (0.05, 0.05, 0.055)],
    "bottom": [(0.012, 0.012, 0.014), (0.014, 0.014, 0.016), (0.02, 0.03, 0.06), (0.012, 0.012, 0.014), (0.03, 0.03, 0.034),
               (0.012, 0.018, 0.04), (0.62, 0.58, 0.48)],
    "shoes": [(0.012, 0.012, 0.012), (0.014, 0.012, 0.011), (0.05, 0.022, 0.012), (0.72, 0.72, 0.70), (0.012, 0.012, 0.012)],
    "socks": [(0.012, 0.012, 0.012), (0.70, 0.70, 0.70)],
    "belt": [(0.014, 0.012, 0.010), (0.012, 0.012, 0.012)],
    "hair": [(0.012, 0.008, 0.005), (0.05, 0.03, 0.015), (0.20, 0.12, 0.05)],
    "wtop": [(0.010, 0.010, 0.011), (0.012, 0.012, 0.014), (0.014, 0.014, 0.016), (0.80, 0.80, 0.78), (0.76, 0.76, 0.76),
             (0.80, 0.02, 0.22), (0.55, 0.008, 0.02), (0.60, 0.60, 0.63), (0.85, 0.42, 0.55), (0.02, 0.10, 0.60),
             (0.012, 0.012, 0.014), (0.70, 0.52, 0.20), (0.01, 0.30, 0.16)],
    "wbottom": [(0.010, 0.010, 0.011), (0.012, 0.012, 0.014), (0.014, 0.014, 0.016), (0.80, 0.80, 0.78), (0.80, 0.02, 0.22),
                (0.55, 0.008, 0.02), (0.60, 0.60, 0.63), (0.012, 0.012, 0.014)],
    "wdenim": [(0.16, 0.26, 0.42), (0.08, 0.14, 0.27), (0.30, 0.42, 0.58), (0.78, 0.78, 0.76), (0.014, 0.014, 0.016),
               (0.04, 0.07, 0.15)],
    "wouter": [(0.010, 0.010, 0.011), (0.012, 0.012, 0.014), (0.80, 0.80, 0.78), (0.80, 0.02, 0.22), (0.45, 0.006, 0.02),
               (0.60, 0.60, 0.63)],
    "wshoes": [(0.010, 0.010, 0.011), (0.012, 0.012, 0.014), (0.80, 0.80, 0.78), (0.60, 0.60, 0.63), (0.42, 0.24, 0.12),
               (0.80, 0.02, 0.22), (0.012, 0.012, 0.014)],
}
# how matt each role is (the rest use the material's 0.75): leather, satin, patent and sequins catch the light
# cloth is matte: at 0.5 the women's fitted tops shone like latex and read as paint on skin. Leather trousers, minis
# and boots keep their sheen.
ROUGH = {"wtop": 0.84, "wdenim": 0.88, "wbottom": 0.55, "wouter": 0.6, "wshoes": 0.35, "shoes": 0.45, "top": 0.82,
         "outer": 0.8, "bottom": 0.78}
SHADE = 0.72          # how far a fan's colour falls away from the shoulders down (0 = not at all)
GLOW = 0.5            # screen light on what faces the stage, at the stage (nits per unit of colour, at LedBright 1)
GLOW_REACH_M = 60.0   # ... and the distance at which it has halved
GLOW_TINT = (0.78, 0.88, 1.0)
PHONE_SHARE = {"Floor": 0.16, "Bowl": 0.07}   # fans holding a phone light up
PHONE_BRIGHT = 12.0


def skin_tone(rgb):
    """The tone the bake read off a scanned neck sits in shadow: far too red. Real skin keeps green above about 0.56
    of red and blue above about 0.38, from the lightest to the darkest, so lift the two to there."""
    r, g, b = (float(x) for x in rgb)
    return (r, max(g, 0.56 * r), max(b, 0.38 * r))


VAT_HLSL = r"""
// which move, which frame: the show clock and the crowd's energy, per fan
float beat = FreeRun > 0.5 ? Time * BPM / 60.0 : Beat;
float r1 = frac(Rnd * 13.17 + 0.37);
float r2 = frac(Rnd * 71.31 + 0.11);
float r3 = frac(Rnd * 37.93 + 0.53);
float lvl = Energy * 3.4 - 0.2 + (r1 - 0.5) * 1.1 + Hit * step(0.3, r2) * 2.0;
int band = (int)clamp(floor(lvl + 0.5), 0.0, 3.0);
%(TABLES)s
int c = %(PICK)s;
float beats = max(1.0, round(SEC[c] * BPM / 60.0));
float ph = frac((beat + floor(r2 * beats) + (r1 - 0.5) * 0.12) / beats);
float f = ph * FR[c];
float f0 = floor(f);
float a = f - f0;
float f1 = fmod(f0 + 1.0, FR[c]);
float u = (UV.x + 0.5) / Width;
float v0 = ((ST[c] + f0) * Rows + UV.y + 0.5) / Height;
float v1 = ((ST[c] + f1) * Rows + UV.y + 0.5) / Height;
float3 o = lerp(Tex.SampleLevel(TexSampler, float2(u, v0), 0).rgb, Tex.SampleLevel(TexSampler, float2(u, v1), 0).rgb, a);
%(OUT)s
"""
POS_OUT = "return float3(o.x * AxisX, o.y * AxisY, o.z);"
NRM_OUT = "float3 n = o * 2.0 - 1.0; return normalize(float3(n.x * AxisX, n.y * AxisY, n.z));"
COLOR_HLSL = r"""
// clothes: a palette colour per fan and role; skin: the face's tone; scans: their photo
float r = frac(Rnd * (17.0 + Role * 7.31) + Role * 0.173);
%(PAL)s
if (abs(Role - 7.0) < 0.5) col = Photo;
else if (abs(Role - 6.0) < 0.5) col = Skin;
// a packed crowd shades itself: full colour at head and shoulders, falling away below the chest
return col * lerp(1.0 - Shade, 1.0, smoothstep(0.34, 0.80, H));
"""
GLOW_HLSL = r"""
// the big screens light the house: what faces the stage picks it up, fading with distance
float3 toS = Stage - WP;
float d = max(length(toS), 1.0);
float wrap = saturate(dot(normalize(N), toS / d) * 0.7 + 0.3);
float reach = d / (Reach * 100.0);
return Base * Tint * (Glow * Led * wrap * wrap / (1.0 + reach * reach));
"""
PHONE_HLSL = r"""
// a phone light: most of them out in the quiet songs, a few always filming; each flickers as the hand moves
float share = max(0.15, 1.0 - abs(Energy - 0.42) / 0.35);
float on = step(frac(Rnd * 7.13 + 0.29), share);
float tw = 0.72 + 0.28 * sin(Time * (1.7 + 2.9 * frac(Rnd * 31.7)) + Rnd * 61.0);
return float4(Tint * (Bright * tw * on), on);
"""


def palette_code():
    lines = []
    for role, cols in PALETTE.items():
        n = len(cols)
        arr = ", ".join(f"float3({c[0]}, {c[1]}, {c[2]})" for c in cols)
        lines.append(f"float3 P{ROLES[role]}[{n}] = {{{arr}}};")
    pick = []
    for role, cols in PALETTE.items():
        k = ROLES[role]
        pick.append(f"if (abs(Role - {k}.0) < 0.5) col = P{k}[min((int)(r * {len(cols)}.0), {len(cols) - 1})];")
    return "\n".join(lines) + "\nfloat3 col = float3(0.02, 0.02, 0.02);\n" + "\n".join(pick)


def clip_code(bake):
    clips = bake["clips"]
    n = len(clips)
    tab = (f"float ST[{n}] = {{{', '.join(str(float(c['start'])) for c in clips)}}};\n"
           f"float FR[{n}] = {{{', '.join(str(float(c['frames'])) for c in clips)}}};\n"
           f"float SEC[{n}] = {{{', '.join(str(float(c['seconds'])) for c in clips)}}};")
    bands = {}
    for i, c in enumerate(clips):
        bands.setdefault(int(c["band"]), []).append(i)
    pick = "0"
    for b in sorted(bands, reverse=True):   # nested: band == b ? (one of its clips by r3) : ...
        ids = bands[b]
        sel = f"{ids[0]}"
        for j in range(1, len(ids)):
            sel = f"(r3 >= {j / len(ids):.4f} ? {ids[j]} : {sel})"
        pick = f"(band == {b} ? {sel} : {pick})"
    return tab, pick


def import_texture(h, path, name, hdr):
    unreal = h.unreal
    task = unreal.AssetImportTask()
    for k, v in (("filename", path), ("destination_path", f"{DEST}/VAT"), ("destination_name", name),
                 ("replace_existing", True), ("automated", True), ("save", True)):
        h.setp(task, k, v)
    h.tools().import_asset_tasks([task])
    tex = unreal.EditorAssetLibrary.load_asset(f"{DEST}/VAT/{name}")
    if not tex:
        raise RuntimeError(f"could not import {path}")
    T = unreal.TextureCompressionSettings
    h.setp(tex, "compression_settings", T.TC_HDR if hdr else getattr(T, "TC_VECTOR_DISPLACEMENTMAP", T.TC_HDR))
    h.setp(tex, "srgb", False)
    h.setp(tex, "filter", unreal.TextureFilter.TF_NEAREST)
    h.setp(tex, "mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
    h.setp(tex, "never_stream", True)
    unreal.EditorAssetLibrary.save_loaded_asset(tex)
    return tex


def seed_new_fan(h, name):
    """A fan the project has not held before starts as a copy of one it has, and the import then replaces the copy.
    On Rob's Mac (2026-12-07) the eight fans that already existed re-imported cleanly and the first brand-new one
    (F09) took the editor down inside the import; a copy puts every fan on the path that is known to work."""
    eal = h.unreal.EditorAssetLibrary
    path = f"{DEST}/Meshes/{name}"
    if eal.does_asset_exist(path):
        return
    donors = sorted(str(p).split(".")[0] for p in eal.list_assets(f"{DEST}/Meshes", False, False)
                    if str(p).split("/")[-1].startswith("SM_Crowd_"))
    if not donors:
        return                      # a first build: nothing to copy, a plain import (as on 2026-12-01)
    try:
        if eal.duplicate_asset(donors[0], path):
            eal.save_asset(path, False)
            h.log(f"crowd: {name} is new here: started from a copy of {donors[0].split('/')[-1]}")
    except Exception as exc:
        h.warn(f"crowd: could not start {name} from a copy ({exc}); importing it fresh")


def import_fan(h, v):
    """LOD0 import, then the baked LOD1/2 in place of auto-reduced ones (they share LOD0's texture addresses)."""
    unreal = h.unreal
    base = os.path.join(SRC, "Baked")
    name = f"SM_Crowd_{v['id']}"
    # the crowd is lit with the baked normals, not tangents: import with plain tangents so slivers cannot raise a
    # warning (see import_mesh)
    seed_new_fan(h, name)
    mesh = h.import_mesh(os.path.join(base, v["lods"][0]["file"]), name, f"{DEST}/Meshes", False, True)
    smt = h.static_mesh_tools()
    try:
        opts = unreal.EditorScriptingMeshReductionOptions()
        h.setp(opts, "auto_compute_lod_screen_size", False)
        rs = []
        for pct, size in ((1.0, 1.0), (0.3, 0.09), (0.1, 0.03)):
            r = unreal.EditorScriptingMeshReductionSettings()
            h.setp(r, "percent_triangles", pct)
            h.setp(r, "screen_size", size)
            rs.append(r)
        h.setp(opts, "reduction_settings", rs)
        smt.set_lods(mesh, opts)
        for lod in (1, 2):
            smt.import_lod(mesh, lod, os.path.join(base, v["lods"][lod]["file"]))
            rset = smt.get_lod_reduction_settings(mesh, lod)
            h.setp(rset, "percent_triangles", 1.0)
            smt.set_lod_reduction_settings(mesh, lod, rset)
    except Exception as exc:
        h.warn(f"{name}: LOD0 only ({exc})")
    for lod in range(3):   # VAT addresses are whole numbers in UV 1: keep them exact
        try:
            bs = smt.get_lod_build_settings(mesh, lod)
            h.setp(bs, "use_full_precision_u_vs", True)
            h.setp(bs, "generate_lightmap_u_vs", False)
            smt.set_lod_build_settings(mesh, lod, bs)
        except Exception:
            pass
    # the moves reach outside the rest pose (arms up, jumps): grow the bounds so fans aren't culled mid-jump
    h.setp(mesh, "positive_bounds_extension", unreal.Vector(70, 70, 90))
    h.setp(mesh, "negative_bounds_extension", unreal.Vector(70, 70, 20))
    unreal.EditorAssetLibrary.save_loaded_asset(mesh)
    return mesh


def axes(h, mesh, v):
    """Compare the imported mesh's bounds with the bake's (Unreal axes as the bake assumed them): +-1 per axis."""
    try:
        b = mesh.get_bounding_box()
        lo = [float(b.min.x), float(b.min.y)]
        hi = [float(b.max.x), float(b.max.y)]
    except Exception as exc:
        h.warn(f"{mesh.get_name()}: bounds unreadable ({exc}); assuming the bake's axes")
        return 1.0, 1.0
    (ex0, ey0, _), (ex1, ey1, _) = v["boundsUE_cm"]
    out = []
    for got0, got1, e0, e1 in ((lo[0], hi[0], ex0, ex1), (lo[1], hi[1], ey0, ey1)):
        same = abs(got0 - e0) + abs(got1 - e1)
        flip = abs(got0 + e1) + abs(got1 + e0)
        out.append(-1.0 if flip + 0.5 < same else 1.0)
    if out != [1.0, 1.0]:
        h.log(f"{mesh.get_name()}: imported mirrored, the crowd material flips its moves to match ({out})")
    return out


WPO_TEMPLATE = "/Engine/MaterialTemplates/VertexAnimation/SimpleBuldge"


def wpo_material(h, path):
    """A new material whose World Position Offset input is already wired, for an Unreal whose Python hides
    MP_WORLD_POSITION_OFFSET and MP_MATERIAL_ATTRIBUTES (UE 5.3: UMETA(Hidden)), so no script can connect it.

    The engine's own vertex animation template SimpleBuldge has its WPO input fed by one Multiply node. A copy keeps
    that link; everything else in the copy is deleted, and the Multiply (B = 1) becomes the WPO pin: whatever is
    connected to its A moves the vertices. Returns (material, multiply) or (None, None)."""
    unreal = h.unreal
    eal, mel = unreal.EditorAssetLibrary, unreal.MaterialEditingLibrary
    # load_asset, not does_asset_exist: in the commandlet the asset registry does not list /Engine content
    src = unreal.load_asset(WPO_TEMPLATE)
    if not src:
        h.warn(f"{path}: {WPO_TEMPLATE} not in this Unreal, no World Position Offset")
        return None, None
    d, n = path.rsplit("/", 1)
    mat = h.tools().duplicate_asset(n, d, src)
    if not mat:
        h.warn(f"{path}: could not copy {WPO_TEMPLATE}")
        return None, None
    try:
        mine = [e for e in unreal.ObjectIterator(unreal.MaterialExpression) if e.get_outer() == mat]
        used = set()
        for e in mine:
            used.update(i.get_name() for i in mel.get_inputs_for_material_expression(mat, e) if i)
        shown = set()
        for p in (x for x in dir(unreal.MaterialProperty) if x.startswith("MP_")):
            n = mel.get_material_property_input_node(mat, getattr(unreal.MaterialProperty, p))
            if n:
                shown.add(n.get_name())
        # the WPO feed: the Multiply nothing else reads and that is on none of the outputs Python can see
        keep = [e for e in mine if isinstance(e, unreal.MaterialExpressionMultiply)
                and e.get_name() not in used and e.get_name() not in shown]
        if len(keep) != 1:
            raise RuntimeError(f"expected one World Position Offset node in the template, found {len(keep)}")
        keep = keep[0]
        for e in mine:
            if e != keep:
                mel.delete_material_expression(mat, e)
        h.setp(keep, "const_b", 1.0)
        h.setp(keep, "desc", "World Position Offset (the link kept from the engine template)")
        for k, val in (("blend_mode", unreal.BlendMode.BLEND_OPAQUE),
                       ("shading_model", unreal.MaterialShadingModel.MSM_DEFAULT_LIT), ("two_sided", False)):
            h.setp(mat, k, val)
        return mat, keep
    except Exception as exc:
        h.warn(f"{path}: World Position Offset template failed ({exc}), it will not move")
        eal.delete_asset(path)
        return None, None


def master(h, bake, mpc, defaults, stage_cm=(-7000.0, 0.0, 1200.0)):
    """M_CrowdVAT: the moves from the VAT pair, colour by role, lit with the baked normals, shaded down the body,
    and catching the screens' light from stage_cm (world, the middle of the screens)."""
    unreal = h.unreal
    mel = unreal.MaterialEditingLibrary
    path = f"{DEST}/M_CrowdVAT"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    mat, wpo_pin = None, None
    if getattr(unreal.MaterialProperty, "MP_WORLD_POSITION_OFFSET", None) is None:
        mat, wpo_pin = wpo_material(h, path)
    if mat is None:
        mat = h.tools().create_asset("M_CrowdVAT", DEST, unreal.Material, unreal.MaterialFactoryNew())
    for k, val in (("used_with_instanced_static_meshes", True), ("tangent_space_normal", False),
                   ("used_with_static_lighting", False)):
        h.setp(mat, k, val)

    def ex(cls, x, y):
        return mel.create_material_expression(mat, cls, x, y)

    def scalar(name, val, y):
        e = ex(unreal.MaterialExpressionScalarParameter, -2400, y)
        h.setp(e, "parameter_name", name)
        h.setp(e, "default_value", float(val))
        return e

    def cp(name, y):
        e = ex(unreal.MaterialExpressionCollectionParameter, -2400, y)
        h.setp(e, "collection", mpc)
        h.setp(e, "parameter_name", name)
        return e

    def tex_obj(name, y):
        e = ex(unreal.MaterialExpressionTextureObjectParameter, -2400, y)
        h.setp(e, "parameter_name", name)
        h.setp(e, "texture", defaults[name])      # a parameter needs a default texture to compile
        h.setp(e, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_COLOR)
        return e

    uv = ex(unreal.MaterialExpressionTextureCoordinate, -2400, -400)
    h.setp(uv, "coordinate_index", 1)
    rnd = ex(unreal.MaterialExpressionPerInstanceRandom, -2400, -300)
    t = ex(unreal.MaterialExpressionTime, -2400, -200)
    common = {"UV": (uv, ""), "Rnd": (rnd, ""), "Time": (t, ""), "Beat": (cp("Beat", -100), ""),
              "BPM": (cp("BPM", 0), ""), "FreeRun": (cp("FreeRun", 100), ""), "Energy": (cp("CrowdEnergy", 200), ""),
              "Hit": (cp("CrowdHit", 300), ""), "Rows": (scalar("Rows", 2, 400), ""),
              "Height": (scalar("Height", 754, 500), ""), "Width": (scalar("Width", bake["width"], 600), ""),
              "AxisX": (scalar("AxisX", 1, 700), ""), "AxisY": (scalar("AxisY", 1, 800), "")}
    tab, pick = clip_code(bake)
    out = h.Outs(mat)
    # moves
    pos = custom_tex(h, mat, VAT_HLSL % {"TABLES": tab, "PICK": pick, "OUT": POS_OUT}, common,
                     tex_obj("Pos", 900), -1600, 0, "Crowd move (VAT)")
    wpo = ex(unreal.MaterialExpressionTransform, -1200, 0)
    h.setp(wpo, "transform_source_type", unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL)
    h.setp(wpo, "transform_type", unreal.MaterialVectorCoordTransform.TRANSFORM_WORLD)
    mel.connect_material_expressions(pos, "", wpo, "")
    if wpo_pin is not None:
        if mel.connect_material_expressions(wpo, "", wpo_pin, "A"):
            h.log("crowd: moves wired to World Position Offset (through the engine template's WPO link)")
        else:
            h.warn("crowd: could not connect the moves to the World Position Offset node: the crowd stands still")
    elif not out.can_wpo():
        h.warn("this Unreal's Python cannot reach World Position Offset: the crowd stands still")
    elif out.connect(wpo, "wpo"):
        h.log("crowd: moves wired to World Position Offset")
    else:
        h.warn("crowd: World Position Offset pin not connected: the crowd stands still (run check_crowd.py)")
    # lit with the baked normals (worked out per vertex, handed to the pixels)
    world_n = None
    try:
        nrm = custom_tex(h, mat, VAT_HLSL % {"TABLES": tab, "PICK": pick, "OUT": NRM_OUT}, common,
                         tex_obj("Nrm", 1000), -1600, 500, "Crowd normal (VAT)")
        vi = ex(unreal.MaterialExpressionVertexInterpolator, -1350, 500)
        mel.connect_material_expressions(nrm, "", vi, "VS")
        nw = ex(unreal.MaterialExpressionTransform, -1100, 500)
        h.setp(nw, "transform_source_type", unreal.MaterialVectorCoordTransformSource.TRANSFORMSOURCE_LOCAL)
        h.setp(nw, "transform_type", unreal.MaterialVectorCoordTransform.TRANSFORM_WORLD)
        mel.connect_material_expressions(vi, "", nw, "")
        if not out.connect(nw, "normal"):
            raise RuntimeError("no Normal pin")
        world_n = nw
    except Exception as exc:
        h.setp(mat, "tangent_space_normal", True)
        h.warn(f"crowd: lit with rest-pose normals ({exc})")
    # how far up the fan a pixel is (0 feet .. 1 head): the rest pose's height, read per vertex
    try:
        pre = ex(unreal.MaterialExpressionPreSkinnedPosition, -1900, 2100)
        hv = h.custom(mat, "return saturate(P.z / max(FanH, 1.0));", unreal.CustomMaterialOutputType.CMOT_FLOAT1,
                      {"P": (pre, ""), "FanH": (scalar("FanHeight", 178, 2200), "")}, -1700, 2100, "Height up the fan")
        up = ex(unreal.MaterialExpressionVertexInterpolator, -1500, 2100)
        if not mel.connect_material_expressions(hv, "", up, "VS"):
            raise RuntimeError("the height did not connect")
    except Exception as exc:
        up = ex(unreal.MaterialExpressionConstant, -1500, 2100)
        h.setp(up, "r", 1.0)
        h.warn(f"crowd: no shading down the body ({exc})")
    # colour
    photo = ex(unreal.MaterialExpressionTextureSampleParameter2D, -1700, 1300)
    h.setp(photo, "parameter_name", "Photo")
    h.setp(photo, "sampler_type", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)   # the copies are plain sRGB colour
    if defaults.get("Photo"):
        h.setp(photo, "texture", defaults["Photo"])
    uv0 = ex(unreal.MaterialExpressionTextureCoordinate, -1900, 1300)
    mel.connect_material_expressions(uv0, "", photo, "UVs")
    skin = ex(unreal.MaterialExpressionVectorParameter, -1700, 1550)
    h.setp(skin, "parameter_name", "Skin")
    h.setp(skin, "default_value", unreal.LinearColor(0.45, 0.3, 0.22, 1.0))
    col = h.custom(mat, COLOR_HLSL % {"PAL": palette_code()}, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                   {"Rnd": (rnd, ""), "Role": (scalar("Role", 0, 1700), ""), "Photo": (photo, "RGB"),
                    "Skin": (skin, ""), "H": (up, ""), "Shade": (scalar("Shade", SHADE, 1800), "")},
                   -1300, 1300, "Crowd colour")
    out.connect(col, "base")
    out.connect(scalar("Roughness", 0.75, 1900), "rough")
    # 40 unshadowed floods on 100,000 rough fans add up to a grey sheen: halve the mirror-like part
    if not out.connect(scalar("Specular", 0.22, 2000), "spec"):
        h.log("crowd: Specular pin not reachable, left at the default")
    # the screens' light on whatever faces the stage
    try:
        if world_n is None:
            world_n = ex(unreal.MaterialExpressionVertexNormalWS, -1100, 2500)
        wp = ex(unreal.MaterialExpressionWorldPosition, -1700, 2500)
        st = ex(unreal.MaterialExpressionVectorParameter, -1700, 2650)
        h.setp(st, "parameter_name", "StagePos")
        h.setp(st, "default_value", unreal.LinearColor(float(stage_cm[0]), float(stage_cm[1]), float(stage_cm[2]), 1.0))
        tint = ex(unreal.MaterialExpressionVectorParameter, -1700, 2850)
        h.setp(tint, "parameter_name", "GlowTint")
        h.setp(tint, "default_value", unreal.LinearColor(*GLOW_TINT, 1.0))
        glow = h.custom(mat, GLOW_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                        {"Base": (col, ""), "N": (world_n, ""), "WP": (wp, ""), "Stage": (st, ""), "Tint": (tint, ""),
                         "Glow": (scalar("Glow", GLOW, 3050), ""), "Reach": (scalar("GlowReach", GLOW_REACH_M, 3150), ""),
                         "Led": (cp("LedBright", 3250), "")}, -1300, 2500, "Screen light on the crowd")
        if not out.connect(glow, "emit"):
            raise RuntimeError("no Emissive pin")
    except Exception as exc:
        h.warn(f"crowd: no screen light on the fans ({exc})")
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


PHONE_MESH = "/Engine/BasicShapes/Cube"   # 1 m cube, 12 triangles: scaled to under 3 cm, the bloom makes the light


def phone_material(h, mpc):
    """M_CrowdPhone: an unlit point of light that the crowd's energy switches on and off."""
    unreal = h.unreal
    mel = unreal.MaterialEditingLibrary
    path = f"{DEST}/M_CrowdPhone"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    mat = h.tools().create_asset("M_CrowdPhone", DEST, unreal.Material, unreal.MaterialFactoryNew())
    for k, val in (("used_with_instanced_static_meshes", True), ("shading_model", unreal.MaterialShadingModel.MSM_UNLIT),
                   ("blend_mode", unreal.BlendMode.BLEND_MASKED)):
        h.setp(mat, k, val)

    def ex(cls, x, y):
        return mel.create_material_expression(mat, cls, x, y)
    rnd = ex(unreal.MaterialExpressionPerInstanceRandom, -900, 0)
    t = ex(unreal.MaterialExpressionTime, -900, 100)
    en = ex(unreal.MaterialExpressionCollectionParameter, -900, 200)
    h.setp(en, "collection", mpc)
    h.setp(en, "parameter_name", "CrowdEnergy")
    br = ex(unreal.MaterialExpressionScalarParameter, -900, 300)
    h.setp(br, "parameter_name", "Bright")
    h.setp(br, "default_value", PHONE_BRIGHT)
    tint = ex(unreal.MaterialExpressionVectorParameter, -900, 400)
    h.setp(tint, "parameter_name", "Tint")
    h.setp(tint, "default_value", unreal.LinearColor(0.92, 0.96, 1.0, 1.0))
    c = h.custom(mat, PHONE_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT4,
                 {"Rnd": (rnd, ""), "Time": (t, ""), "Energy": (en, ""), "Bright": (br, ""), "Tint": (tint, "")},
                 -500, 100, "Phone light")
    rgb = ex(unreal.MaterialExpressionComponentMask, -250, 50)
    for k, val in (("r", True), ("g", True), ("b", True), ("a", False)):
        h.setp(rgb, k, val)
    al = ex(unreal.MaterialExpressionComponentMask, -250, 200)
    for k, val in (("r", False), ("g", False), ("b", False), ("a", True)):
        h.setp(al, k, val)
    mel.connect_material_expressions(c, "", rgb, "")
    mel.connect_material_expressions(c, "", al, "")
    out = h.Outs(mat)
    out.connect(rgb, "emit")
    if not out.connect(al, "mask"):      # the unlit cube then stays as a 3 cm black dot when its light is off
        h.setp(mat, "blend_mode", unreal.BlendMode.BLEND_OPAQUE)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def phones(h, mpc, folder, origin, spots, share, rng, tag):
    """A light in a raised hand above a share of the fans at spots [(x, y, z, yaw)] -> how many."""
    unreal = h.unreal
    mesh = unreal.load_asset(PHONE_MESH)
    if not mesh:
        h.warn(f"crowd phones: {PHONE_MESH} not in this Unreal, no phone lights")
        return 0
    mat = PHONE_MATS.get("m")
    if mat is None:
        mat = PHONE_MATS["m"] = phone_material(h, mpc)
    xf = []
    for x, y, z, yaw in spots:
        if rng.random() > share:
            continue
        a = math.radians(yaw)
        fwd = rng.uniform(15.0, 32.0)                       # held up in front of the face
        xf.append(unreal.Transform(
            unreal.Vector(x + math.cos(a) * fwd + rng.uniform(-12, 12), y + math.sin(a) * fwd + rng.uniform(-12, 12),
                          z + rng.uniform(168.0, 205.0)),
            unreal.Rotator(0.0, 0.0, yaw + rng.uniform(-20, 20)), unreal.Vector(0.012, 0.028, 0.028)))
    if not xf:
        return 0
    host = sub_actor(h, f"Prod_CrowdPhones{tag}", origin, folder)
    comp = h.add_instanced_component(host, f"Phones_{tag}")
    comp.set_static_mesh(mesh)
    h.setp(comp, "mobility", unreal.ComponentMobility.STATIC)
    h.setp(comp, "cast_shadow", False)
    try:
        comp.set_collision_profile_name("NoCollision")
    except Exception:
        pass
    comp.set_material(0, mat)
    for k in range(0, len(xf), 20000):
        comp.add_instances(xf[k:k + 20000], False)
    return len(xf)


PHONE_MATS = {}


def custom_tex(h, mat, code, inputs, tex, x, y, desc):
    """A Custom node that also takes a texture object (input "Tex": the HLSL sees Tex and TexSampler)."""
    ins = dict(inputs)
    ins["Tex"] = (tex, "")
    return h.custom(mat, code, h.unreal.CustomMaterialOutputType.CMOT_FLOAT3, ins, x, y, desc)


def scan_textures():
    out = {}
    p = os.path.join(SRC, "Scanned3DPeoplePack/crowd_sources.json")
    if os.path.exists(p):
        for t in json.load(open(p)).get("textures", []):
            out[os.path.basename(t["file"]).replace("_dif.png", "")] = t["asset"]
    return out


def photo_copies(h, photos):
    """Our own copy of each scanned face photo, set up the way the crowd material samples it: a plain colour texture
    (sRGB, default compression, not virtual-textured). Rob's render of 2026-12-09 showed grey, faceless heads and
    "headless" men: a photo whose settings do not match the material's sampler makes Unreal draw that fan's head with
    its default grey material, which does not move with the fan. Copies leave the pack itself untouched."""
    unreal = h.unreal
    eal = unreal.EditorAssetLibrary
    out = {}
    for key, asset in photos.items():
        src = eal.load_asset(asset) if asset else None
        if not src:
            h.warn(f"crowd photo {key}: {asset} is missing; that face gets a flat skin colour")
            continue
        try:
            info = (f"srgb {src.get_editor_property('srgb')}, compression {src.get_editor_property('compression_settings')}, "
                    f"virtual {src.get_editor_property('virtual_texture_streaming')}")
        except Exception:
            info = "settings unreadable"
        dst = f"{DEST}/Photos/T_CrowdPhoto_{key}"[:120]
        if eal.does_asset_exist(dst):
            eal.delete_asset(dst)
        tex = eal.duplicate_asset(asset, dst)
        if not tex:
            h.warn(f"crowd photo {key}: could not copy it ({info}); using the pack's own")
            out[key] = asset
            continue
        for k, val in (("srgb", True), ("compression_settings", unreal.TextureCompressionSettings.TC_DEFAULT),
                       ("virtual_texture_streaming", False)):
            try:
                h.setp(tex, k, val)
            except Exception as exc:
                h.warn(f"crowd photo {key}: {k} not set ({exc})")
        eal.save_loaded_asset(tex)
        h.log(f"crowd photo {key}: copied from the pack ({info}) as a plain colour texture")
        out[key] = dst
    return out


def fan_materials(h, mat, v, pos, nrm, ax, photos):
    """One material instance per slot of one fan."""
    unreal = h.unreal
    mel = unreal.MaterialEditingLibrary
    out = {}
    for s in v["slots"]:
        name = f"MI_Crowd_{v['id']}_{s['name']}"[:60]
        path = f"{DEST}/Materials/{name}"
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            unreal.EditorAssetLibrary.delete_asset(path)
        m = h.tools().create_asset(name, f"{DEST}/Materials", unreal.MaterialInstanceConstant,
                                   unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(m, mat)
        mel.set_material_instance_texture_parameter_value(m, "Pos", pos)
        mel.set_material_instance_texture_parameter_value(m, "Nrm", nrm)
        for k, val in (("Rows", v["rowsPerFrame"]), ("Height", v["height"]), ("AxisX", ax[0]), ("AxisY", ax[1]),
                       ("Role", ROLES.get(s["role"], 0)), ("FanHeight", v["boundsUE_cm"][1][2])):
            mel.set_material_instance_scalar_parameter_value(m, k, float(val))
        if v.get("skinRGB"):
            tone = v["skinRGB"] if v.get("skinExact") else skin_tone(v["skinRGB"])
            mel.set_material_instance_vector_parameter_value(m, "Skin", unreal.LinearColor(*tone, 1.0))
        if s["role"] in ROUGH:
            mel.set_material_instance_scalar_parameter_value(m, "Roughness", float(ROUGH[s["role"]]))
        if s["role"] == "scan":
            key = s["name"].replace("_mat", "")
            asset = photos.get(key)
            tex = unreal.EditorAssetLibrary.load_asset(asset) if asset else None
            if tex:
                mel.set_material_instance_texture_parameter_value(m, "Photo", tex)
            else:
                h.warn(f"{name}: no photo texture for {key}; flat skin colour")
                mel.set_material_instance_scalar_parameter_value(m, "Role", float(ROLES["skin"]))
        unreal.EditorAssetLibrary.save_loaded_asset(m)
        out[s["name"]] = m
    return out


# ---------------- where the fans go ----------------
def bowl_spots(tread_m, kills, fill, rng):
    """Every sold seat (clear or side view; not killed, not under steel, not a production kill): standing at the seat
    -> [(x, y, z, yaw)] in the venue frame (cm)."""
    seats = json.load(open(os.path.join(REPO, "unreal/SourceArt/Venues/Stadium_Main/seats.json")))
    out = []
    for sec in seats["sections"]:
        out_k = set(kills.get(sec["id"], []))
        for k, (x, y, z, yaw, _row, view) in enumerate(sec["seats"]):
            if view == 2 or k in out_k or rng.random() > fill:
                continue
            a = math.radians(yaw)
            fwd = 18.0 + rng.uniform(-6, 6)          # in front of the seat, between the rows
            out.append((x + math.cos(a) * fwd + rng.uniform(-4, 4), y + math.sin(a) * fwd + rng.uniform(-4, 4),
                        z - tread_m * 100.0, yaw + rng.uniform(-9, 9)))
    return out


def floor_spots(plan, fill, rng):
    """Floor chairs and the GA pits (2.5 people per m2, jittered grid), facing the stage (-X) -> kit-frame cm."""
    out = []
    for x, y, _row in plan["chairs"]:
        if rng.random() <= fill:
            out.append((x * 100.0 + rng.uniform(-5, 5), -y * 100.0 + rng.uniform(-5, 5), 0.0, 180.0 + rng.uniform(-10, 10)))
    step = 1.0 / math.sqrt(plan["standards"]["ga_per_m2"])
    for p in plan["gaPits"]:
        x0, x1 = sorted((p["x0"], p["x1"]))
        y0, y1 = sorted((p["y0"], p["y1"]))
        n = 0
        x = x0 + step / 2
        while x < x1:
            y = y0 + step / 2
            while y < y1:
                if rng.random() <= fill and n < p["capacity"]:
                    # the pit packs tighter toward the stage, everyone turned to it
                    out.append(((x + rng.uniform(-0.18, 0.18)) * 100.0, -(y + rng.uniform(-0.18, 0.18)) * 100.0, 0.0,
                                180.0 + rng.uniform(-25, 25)))
                    n += 1
                y += step
            x += step
    # guests on the VIP riser's decks behind front of house, watching the stage over it and the screen in front
    for x, y, z in plan.get("vipSpots", []):
        if rng.random() <= fill:
            out.append((x * 100.0, -y * 100.0, z * 100.0, 180.0 + rng.uniform(-12, 12)))
    return out


def place(h, host, spots, fans, rng, tag):
    """Spread the spots over the fans and give each fan one instanced component."""
    unreal = h.unreal
    buckets = {f[0]["id"]: [] for f in fans}
    ids = list(buckets)
    for x, y, z, yaw in spots:
        # mesh faces +Y; yaw is the way the fan faces. Heights vary a little.
        sc = rng.uniform(0.95, 1.05)
        buckets[ids[rng.randrange(len(ids))]].append(
            unreal.Transform(unreal.Vector(x, y, z), unreal.Rotator(0.0, 0.0, yaw - 90.0), unreal.Vector(sc, sc, sc)))
    n = 0
    for v, mesh, mats in fans:
        xf = buckets[v["id"]]
        if not xf:
            continue
        comp = h.add_instanced_component(host, f"Crowd_{tag}_{v['id']}")
        comp.set_static_mesh(mesh)
        h.setp(comp, "mobility", unreal.ComponentMobility.STATIC)
        h.setp(comp, "cast_shadow", False)
        try:
            comp.set_collision_profile_name("NoCollision")
        except Exception:
            pass
        for i, sl in enumerate(mesh.get_editor_property("static_materials")):
            nm = str(sl.get_editor_property("material_slot_name"))
            m = mats.get(nm) or next((mm for k, mm in mats.items() if nm.startswith(k) or k.startswith(nm)), None)
            if m:
                comp.set_material(i, m)
        for k in range(0, len(xf), 20000):
            comp.add_instances(xf[k:k + 20000], False)
        n += len(xf)
    return n


def build(h, a, kit, folder, venue_loc, floor_z_cm, mpc, tread_m, kills):
    unreal = h.unreal
    bake_path = os.path.join(SRC, "Baked/crowd_bake.json")
    if not os.path.exists(bake_path):
        raise RuntimeError(f"no crowd bake at {bake_path}")
    bake = json.load(open(bake_path))
    bake_ = json.load(open(bake_path))
    used = {s["name"].replace("_mat", "") for v in bake_["variants"] for s in v["slots"] if s["role"] == "scan"}
    photos = photo_copies(h, {k: p for k, p in scan_textures().items() if k in used})
    vats = {}
    for v in bake["variants"]:
        vats[v["id"]] = (import_texture(h, os.path.join(SRC, "Baked", v["pos"]), f"T_Crowd_{v['id']}_Pos", True),
                         import_texture(h, os.path.join(SRC, "Baked", v["nrm"]), f"T_Crowd_{v['id']}_Nrm", False))
    first = vats[bake["variants"][0]["id"]]
    photo = next((unreal.EditorAssetLibrary.load_asset(p) for p in photos.values()), None) or \
        unreal.EditorAssetLibrary.load_asset("/Engine/EngineResources/WhiteSquareTexture")
    stage = stage_centre(kit, venue_loc, floor_z_cm)
    mat = master(h, bake, mpc, {"Pos": first[0], "Nrm": first[1], "Photo": photo}, stage)
    fans = []
    for v in bake["variants"]:
        mesh = import_fan(h, v)
        pos, nrm = vats[v["id"]]
        ax = axes(h, mesh, v)
        fans.append((v, mesh, fan_materials(h, mat, v, pos, nrm, ax, photos)))
        h.log(f"crowd fan {v['id']}: {v['lods'][0]['vertices']:,} / {v['lods'][1]['vertices']:,} / "
              f"{v['lods'][2]['vertices']:,} vertices, {len(v['slots'])} materials")
    rng = random.Random(2026)
    plan = json.load(open(os.path.splitext(a.kit)[0] + ".floor.json"))
    pk = plan.get("productionKills", {}).get("seats", {})
    all_kills = {s: set(kills.get(s, [])) | set(pk.get(s, [])) for s in set(kills) | set(pk)}
    b_at = unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z)
    f_at = unreal.Vector(0, 0, floor_z_cm)
    b_spots = bowl_spots(tread_m, all_kills, a.crowd_fill, rng)
    f_spots = floor_spots(plan, a.crowd_fill, rng)
    nb = place(h, sub_actor(h, "Prod_CrowdBowl", b_at, folder), b_spots, fans, rng, "Bowl")
    nf = place(h, sub_actor(h, "Prod_CrowdFloor", f_at, folder), f_spots, fans, rng, "Floor")
    PHONE_MATS.clear()
    prng = random.Random(4117)
    np_ = (phones(h, mpc, folder, b_at, b_spots, PHONE_SHARE["Bowl"], prng, "Bowl")
           + phones(h, mpc, folder, f_at, f_spots, PHONE_SHARE["Floor"], prng, "Floor"))
    h.log(f"crowd: {nb:,} fans in the bowl, {nf:,} on the floor ({nb + nf:,}), {len(fans)} different fans, "
          f"{len(bake['clips'])} moves driven by CrowdEnergy / CrowdHit on the show clock, {np_:,} phone lights")
    return nb + nf


def stage_centre(kit, venue_loc, floor_z_cm):
    """The middle of the stage's screens in the world (cm): where the crowd's screen light comes from."""
    led = [e for e in kit.get("elements", []) if e.get("kind") == "led_surface"]
    if not led:
        return (-7000.0, 0.0, floor_z_cm + 1200.0)
    x = sum(e["x"] for e in led) / len(led)
    y = sum(e["y"] for e in led) / len(led)
    z = sum(e.get("z", 0.0) + e.get("h", 0.0) / 2.0 for e in led) / len(led)
    return (x * 100.0, -y * 100.0, floor_z_cm + z * 100.0)


def sub_actor(h, label, loc, folder):
    unreal = h.unreal
    host = h.sub().spawn_actor_from_class(unreal.StaticMeshActor, loc)
    host.set_actor_label(label)
    host.set_folder_path(folder)
    h.setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
    return host
