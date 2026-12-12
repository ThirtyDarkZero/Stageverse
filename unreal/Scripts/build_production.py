"""The stadium production (UE 5.3): the show floor, the bowl seats and every LED in the building.

Run headless with the Unreal Editor CLOSED, after build_stage_kit.py --floor has laid the sub-floor:
  UnrealEditor-Cmd <Project>.uproject -run=pythonscript -script="<repo>/unreal/Scripts/build_production.py
      --kit <repo>/content/stages/stadium/stadium_horizon.json --level /Game/Venues/Stadium_Main/Stadium_Main_Blockout"

Step "floor" (pipeline/production/build_floor_assets.py):
  - imports the floor hardware modelled by pipeline/production/build_floor_assets.py (folding chairs, barricade,
    front of house, camera riser, ADA platforms, the StageVerse VIP riser behind front of house) and the black
    drapes over the killed seats (everything upstage of the stage front, and seats whose view the IMAG towers,
    PA, front of house or the VIP riser cut);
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
    It films only with --imag live: it draws the whole stadium a second time every frame, which a Mac cannot keep
    up with. The default, --imag video, leaves it on the riser switched off and the screens play the show's
    produced video (the reel, below) instead. --imag is applied to the camera in the level on every run.
Step "led" renews every screen without touching the seats, adds the screen at the VIP riser (the whole camera
  picture) and puts the wall's picture on the band's riser fronts and the DJ booth (M_Prod_LEDWorld).
  Once build_show.py --led-reels has made the show's reel texture (/Game/Show/Media/MT_ShowLED), run this step again:
  the screens then play each song's own video while its reel runs (MPC_ShowLights ReelOn), one picture across the
  stage wall, under the camera windows and the pixel grid, and still taken down by a blackout.
Step "steel" (pipeline/production/build_steel_assets.py):
  - truss backbones with rakers and ballast behind every LED column, IMAG towers carrying the side PA, main PA wings
    with main and flown sub hangs, delay / follow-spot towers, chain motors, lip fills, pleated deck skirts, edge
    tape, cable ramps; the kit's greybox LED and truss boxes are hidden; seats the steel stands on come out of the
    house (and are covered black).
Step "exterior" (pipeline/production/build_exterior_assets.py; not in the default list, ask for it):
  - show night on the plaza: entry gates A to F (truss portal and header, a walk-through detector, bag table and
    ticket scanner per lane, queue rails, jacketed barricade, flags), merch stands and food trucks between the gates,
    the tour's trailers and sleeper coaches fenced off behind the stage end, and a floodlight at every tower.
Step "lights" (pipeline/production/build_light_assets.py):
  - the touring rig on the steel: profile spots, beams and washes (base, yoke and head instanced per group, heads aimed),
    strobes, blinders, lasers; a beam of light in haze from every fixture (instanced cones, M_Prod_Beam), moving lights
    pan in slow waves at --bpm (M_Prod_Fixture); real volumetric lights only where they count (follow spots, deck
    keys, one skyline beam per column) because the Mac cannot afford hundreds; low fog on the decks, hazers;
    amber aisle step lights on every row; the greybox rig from night_look.py is removed.
Safe to re-run: it rebuilds the Show/Production/<stageKit> folder.
Options: --steps floor,bowl,steel,lights (default all); --still holds the moving lights; --bpm sets their tempo; --nanite builds Nanite meshes (Windows PC / Apple silicon), off for the
Intel Mac; --seat-shadows lets the 128k seats cast shadows (off: too heavy for the Mac).
Each property set is guarded so an engine-version difference logs a warning instead of stopping the build.
"""
import argparse
import json
import re
import os
import shlex
import sys

import unreal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sv_imag  # noqa: E402
import sv_lights  # noqa: E402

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
    "Fixture":      ((0.020, 0.020, 0.022), 0.45, 0.3),   # black powder-coated light fixtures, hazers
    "VipCarpet":    ((0.11, 0.006, 0.012), 0.95, 0.0),    # the VIP riser: deep red event carpet
    "VipGold":      ((0.83, 0.62, 0.28), 0.28, 1.0),      # brass nosings, rope posts, rails
    "VipLeather":   ((0.018, 0.018, 0.02), 0.38, 0.0),    # black leather sofas, stools and rope
}
# M_Prod_LED instances: pixels per metre (LED pitch), brightness under the night exposure
WORLD_LEDS = ("Riser",)
# a face that carries no LED UVs (the band's risers, the DJ booth) gets them from where it stands: metres across the
# stage as the audience sees it, metres above the deck, and the same place "round the building" as the LED columns
# behind it, so chases and waves cross the risers in step with the wall
LED_WORLD_HLSL = r"""
float3 m = WP / 100.0;
float s = (abs(N.y) > 0.7) ? m.x + 100.0 : 45.0 - m.y;
return float4(s, m.z - Zero / 100.0, (45.0 - m.y) / 90.0, PictureH);
"""
# Reel*: how the song's own video (the show's LED reel, see REEL_TEX) sits on the screen while it plays. ReelGain
# how far it takes over from the generated look; ReelBand the share of the picture's height the screen shows (a low
# wide screen shows a band through its middle); ReelStretch how many times wider than 16:9 one repeat is drawn.
LEDS = {
    # 16 mm ribbon boards: a 1.5 m strip, so the reel is a wide band of its colour and motion, not a row of tiny TVs
    "Ribbon":   {"Pitch": 62.5, "Bright": 0.9, "FeedGain": 0.45, "ReelGain": 0.7, "ReelBand": 0.3, "ReelStretch": 6.0},
    # 25 mm centre-hung board, read from 60 m+: the reel fills the board's height between the camera windows
    "SkyBoard": {"Pitch": 40.0, "Bright": 1.0, "FeedGain": 0.45, "ReelGain": 1.0},
    # 10 mm touring panels: the reel is one picture across all the columns (reel_canvas adds the size of that canvas)
    "Stage":    {"Pitch": 100.0, "Bright": 1.0, "FeedGain": 0.45, "ReelGain": 1.0},
    "Vip":      {"Pitch": 256.0, "Bright": 1.0, "FeedGain": 0.45, "ReelGain": 1.0},  # 3.9 mm, one whole picture (camera or video)
    # the band and DJ riser faces (M_Prod_LEDWorld: the same picture, laid out from where the face stands); the reel
    # runs across them in line with the wall behind, a band through its middle
    "Riser":    {"Pitch": 100.0, "Bright": 0.85, "FeedOn": 0.0, "PictureH": 2.4,    # the tallest riser = one whole picture
                 "ReelGain": 1.0, "ReelBand": 0.3},
    # FeedGain: the camera picture is already a finished (tone-mapped) image; at full gain the night exposure
    # clipped it to white on Rob's Mac (2026-11-30), so it runs at 0.45
}
REEL_TEX = "/Game/Show/Media/MT_ShowLED"   # sv_media.py (build_show.py --led-reels): the Media Texture the reels play on
REEL_LEVEL = 0.6       # a reel is a finished picture like the camera feed: full level clips white under the night exposure
REEL_CANVAS = {}       # set by main(): the stage wall as one picture {"ReelAcross", "ReelTall", "ReelMid", "ReelBand"}
# where a screen point sits in the reel's picture. UV1.x round the building is, on the stage, 0..1 across 90 m of it.
# Across > 0: one picture Across metres wide centred Mid metres off the centre line (the stage wall, the risers);
# else the picture repeats along the screen, each repeat mirrored so there is never a seam.
REEL_UV_HLSL = r"""
float2 p = UV3 * 4.0 + UV0;
float tall = (Tall > 0.0) ? Tall : max(UV1.y, 0.2);
float u = (Across > 0.0) ? 0.5 + (UV1.x * 90.0 - 45.0 - Mid) / Across : p.x / (tall * 1.7778 * max(Stretch, 0.01));
float v = 0.5 + (p.y / tall - 0.5) * Band;
u = 1.0 - abs(frac(u * 0.5) * 2.0 - 1.0);
return float2(u, 1.0 - saturate(v));
"""
REEL_MIX_HLSL = """// the song's own visuals take the screen over while its reel plays (ReelOn: the lighting script)
col = lerp(col, Reel * ReelLevel, saturate(ReelOn * ReelGain));
"""
LED_HLSL = r"""
// UV0 metres inside a 4 m panel, UV3 which panel (along, up), UV1.x 0..1 round the building, UV1.y picture
// height (m), UV2 camera picture coords. Metres along / up the whole screen = UV3 * 4 + UV0: the mesh keeps the big
// number and the small number apart so the pixel grid stays sharp at any vertex precision.
float2 p = UV3 * 4.0 + UV0;
float ring = UV1.x;
float H = max(UV1.y, 0.2);
float beat = Beat;   // the show clock (MPC_ShowLights): keyed beats in a show, free-running at BPM otherwise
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
//REEL//
// the picture inside a camera window: the live camera (--imag live), or the show's video, whole, while a reel plays
if (FeedOn > 0.5 && UV2.x >= 0.0 && UV2.x <= 1.0 && UV2.y >= 0.0 && UV2.y <= 1.0) {
    col = lerp(col, Feed * FeedGain, saturate(FeedMix));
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
// LED cabinets, half a metre square: a hairline seam between them and a slight level difference from one to the
// next, both gone at a distance like the pixel grid
float2 cab = p * 2.0;
float2 cw = max(fwidth(cab), 1e-4);
float2 ce = abs(frac(cab) - 0.5);
float seam = max(smoothstep(0.497 - cw.x, 0.497 + cw.x, ce.x), smoothstep(0.497 - cw.y, 0.497 + cw.y, ce.y));
float lot = frac(sin(dot(floor(cab), float2(27.17, 61.31))) * 9731.37);
float closeUp = 1.0 - saturate(max(cw.x, cw.y) * 6.0);
mask *= (1.0 - 0.55 * seam * closeUp) * (1.0 - 0.07 * lot * closeUp);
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
    ap.add_argument("--steps", default="floor,bowl,steel,lights", help="comma list: floor, bowl, steel, lights, exterior, crowd, led (only the LED screens of the bowl step)")
    ap.add_argument("--crowd-fill", type=float, default=0.97,
                    help="share of sold places with a fan in them (lower it if the Mac struggles)")
    ap.add_argument("--still", action="store_true", help="moving lights hold their positions (no pan sweep)")
    ap.add_argument("--bpm", type=float, default=120.0, help="tempo the moving lights and strobes run at")
    ap.add_argument("--seat-shadows", action="store_true")
    ap.add_argument("--imag", choices=("video", "live"), default="video",
                    help="video (default): the IMAG camera does not film and the screens play the show's reel; "
                         "live: it films the stage every frame into RT_IMAG (a second full render: too heavy for a Mac)")
    ap.add_argument("--setlist", default=os.path.join(REPO, "content/choreo/arizona_rae/setlist.json"),
                    help="the show the lighting script is written for (lights step)")
    return ap.parse_args(argv)


def tools():
    return unreal.AssetToolsHelpers.get_asset_tools()


def sub():
    return unreal.get_editor_subsystem(unreal.EditorActorSubsystem)


def actors():
    return sub().get_all_level_actors()


# ---------------- import ----------------
def import_mesh(fbx, name, dest, nanite, plain_tangents=False):
    """plain_tangents: keep the file's normals and use Unreal's own tangents, each triangle counting equally (for
    meshes whose material does not use tangents). MikkTSpace gives slivers and faces with a pinched UV map zero
    tangents; the import then warns, and on a Mac a warning from a headless import opens the Message Log window and
    crashes the editor."""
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
    if plain_tangents:
        setp(sm, "normal_import_method", unreal.FBXNormalImportMethod.FBXNIM_IMPORT_NORMALS)
        setp(sm, "normal_generation_method", unreal.FBXNormalGenerationMethod.BUILT_IN)
        setp(sm, "compute_weighted_normals", False)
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
WPO_PINS = {}   # material path -> the node standing in for its World Position Offset input (see new_material)


def new_material(name, wpo=False):
    """A fresh material. wpo=True: it will move its vertices; where this Unreal's Python hides the World Position
    Offset input (UE 5.3), it is made from the engine template whose WPO is already wired (sv_crowd.wpo_material)
    and Outs connects "wpo" to that template's node instead."""
    path = f"{MAT}/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    if wpo and getattr(unreal.MaterialProperty, "MP_WORLD_POSITION_OFFSET", None) is None:
        import types
        import sv_crowd
        h = types.SimpleNamespace(unreal=unreal, setp=setp, warn=warn, log=log, tools=tools)
        mat, pin = sv_crowd.wpo_material(h, path)
        if mat is not None:
            WPO_PINS[mat.get_path_name()] = pin
            return mat
    return tools().create_asset(name, MAT, unreal.Material, unreal.MaterialFactoryNew())


def surface_master(keep=False):
    """M_Prod_Surface: Color / Roughness / Metallic parameters, for every hard surface on the floor.
    keep: use the one in the project if there is one (parts of the show that this run does not rebuild still wear
    its instances, and deleting it would strip them)."""
    mel = unreal.MaterialEditingLibrary
    if keep and unreal.EditorAssetLibrary.does_asset_exist(f"{MAT}/M_Prod_Surface"):
        return unreal.EditorAssetLibrary.load_asset(f"{MAT}/M_Prod_Surface")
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


SCREEN_HLSL = r"""
// a control screen. UV.x = screen number + 0..1 across, UV.y = 0..1 up: each screen shows its own page, half of them
// channel meters that move, half lists and blocks, on a dark ground with a bezel.
float id = floor(UV.x);
float2 p = float2(frac(UV.x), UV.y);
float kind = frac(sin(id * 12.9898 + 4.1) * 43758.5453);
float2 g = p * (kind < 0.5 ? float2(24.0, 5.0) : float2(7.0, 13.0));
float2 c = floor(g);
float2 f = frac(g);
float h = frac(sin(dot(c + id * 3.7, float2(127.1, 311.7))) * 43758.5453);
float lvl = 0.2 + 0.7 * frac(h + 0.16 * sin(Time * (1.3 + 3.1 * h) + h * 40.0));
float cell = step(0.14, f.x) * step(f.x, 0.86) * step(0.10, f.y) * step(f.y, 0.90);
float on = kind < 0.5 ? step(f.y, lvl) : step(h, 0.6) * step(f.x, 0.3 + 0.55 * h);
float3 col = lerp(Ice, float3(0.25, 1.0, 0.45), step(h, 0.34) * step(kind, 0.5));
col = lerp(col, Red, step(0.94, h));
float bezel = saturate(step(p.x, 0.012) + step(0.988, p.x) + step(p.y, 0.02) + step(0.98, p.y));
return (float3(0.012, 0.022, 0.032) + col * (cell * on * 0.85)) * Bright * (1.0 - bezel);
"""
GLOWS = {"WorkLight": ((0.25, 0.45, 1.0), 1.5),     # blue work light under the FOH roof, rack status lights
         "EdgeLight": ((1.0, 0.62, 0.30), 1.1),     # the warm line under the deck edges, desk lamps
         "FloodLight": ((1.0, 0.96, 0.90), 12.0)}   # the lamp faces of the plaza's floodlight towers
PRINTS = {"BrandBanner": "T_Prod_BrandBanner", "BrandScrim": "T_Prod_BrandScrim",
          "BrandVIP": "T_Prod_BrandVIP",      # STAGEVERSE VIP: the riser's fronts, bar, entrance arch and screen header
          "BrandCase": "T_Prod_BrandCase",    # the white tour stencil on every road case
          "BrandSigns": "T_Prod_BrandSigns"}  # the plaza: gate headers, bag check, tickets, merch, food, crew only


def special_materials(keep=False):
    """The finishes that are not plain surfaces: control screens (their own moving picture), small lights (a plain
    glow) and the printed StageVerse panels (a texture, faintly lit so the name reads in a dark house).
    -> {slot: material}. The look step leaves these alone (they are not instances of M_Prod_Surface).
    keep: the ones already in the project stay where they are and new ones are added (parts of the show this run
    does not rebuild still wear them, and deleting one would strip it from them)."""
    mel = unreal.MaterialEditingLibrary
    eal = unreal.EditorAssetLibrary
    out = {}

    def master(name):
        """-> (material, True if it is new and still needs its graph)."""
        if keep and eal.does_asset_exist(f"{MAT}/{name}"):
            return eal.load_asset(f"{MAT}/{name}"), False
        return new_material(name), True

    def instance(name, parent):
        path = f"{MAT}/{name}"
        if eal.does_asset_exist(path):
            if keep:
                return eal.load_asset(path)
            eal.delete_asset(path)
        mi = tools().create_asset(name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, parent)
        return mi

    # screens
    mat, fresh = master("M_Prod_Screen")
    if fresh:
        setp(mat, "shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
        prm = light_params(mat, -900, 0, {"Bright": 0.9, "Ice": (0.45, 0.82, 1.0), "Red": (1.0, 0.12, 0.18)})
        uv = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -900, -200)
        t = mel.create_material_expression(mat, unreal.MaterialExpressionTime, -900, -100)
        scr = custom(mat, SCREEN_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                     {"UV": (uv, ""), "Time": (t, ""), "Bright": (prm["Bright"], ""), "Ice": (prm["Ice"], ""),
                      "Red": (prm["Red"], "")}, -500, 0, "Control screen")
        mel.connect_material_property(scr, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        mel.recompile_material(mat)
        eal.save_loaded_asset(mat)
    out["Screen"] = mat
    # small lights
    mat, fresh = master("M_Prod_Glow")
    if fresh:
        setp(mat, "shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
        prm = light_params(mat, -700, 0, {"Color": (1.0, 1.0, 1.0), "Bright": 1.0})
        mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -400, 0)
        mel.connect_material_expressions(prm["Color"], "", mul, "A")
        mel.connect_material_expressions(prm["Bright"], "", mul, "B")
        mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
        mel.recompile_material(mat)
        eal.save_loaded_asset(mat)
    for slot, (col, bright) in GLOWS.items():
        mi = instance(f"MI_ProdGlow_{slot}", mat)
        mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*col, 1.0))
        mel.set_material_instance_scalar_parameter_value(mi, "Bright", bright)
        eal.save_loaded_asset(mi)
        out[slot] = mi
    # printed panels
    base = os.path.join(REPO, "unreal/SourceArt/Production/Textures")
    tex = {}
    for slot, name in PRINTS.items():
        png = os.path.join(base, name + ".png")
        if os.path.exists(png):
            tex[slot] = import_texture(png, name, "color")
        else:
            warn(f"{name}.png is missing (run pipeline/production/make_brand_textures.py): {slot} stays plain black")
    if tex:
        mat, fresh = master("M_Prod_Print")
        if fresh:
            ts = mel.create_material_expression(mat, unreal.MaterialExpressionTextureSampleParameter2D, -700, 0)
            setp(ts, "parameter_name", "Print")
            setp(ts, "texture", next(iter(tex.values())))
            mel.connect_material_property(ts, "RGB", unreal.MaterialProperty.MP_BASE_COLOR)
            prm = light_params(mat, -700, 300, {"Lit": 0.22, "Roughness": 0.85})
            mul = mel.create_material_expression(mat, unreal.MaterialExpressionMultiply, -400, 200)
            mel.connect_material_expressions(ts, "RGB", mul, "A")
            mel.connect_material_expressions(prm["Lit"], "", mul, "B")
            mel.connect_material_property(mul, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
            mel.connect_material_property(prm["Roughness"], "", unreal.MaterialProperty.MP_ROUGHNESS)
            mel.recompile_material(mat)
            eal.save_loaded_asset(mat)
        for slot, t_ in tex.items():
            mi = instance(f"MI_ProdPrint_{slot}", mat)
            mel.set_material_instance_texture_parameter_value(mi, "Print", t_)
            eal.save_loaded_asset(mi)
            out[slot] = mi
    log(f"special finishes: {', '.join(sorted(out))}")
    return out


def surface(master, slot, keep=False):
    """MI_Prod_<slot>. keep: an instance already in the project is updated where it is, so everything wearing it
    (seats, lights, parts this run does not rebuild) keeps it and the look step's detail."""
    mel = unreal.MaterialEditingLibrary
    name = f"MI_Prod_{slot}"
    path = f"{MAT}/{name}"
    mi = None
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        if keep:
            mi = unreal.EditorAssetLibrary.load_asset(path)
        else:
            unreal.EditorAssetLibrary.delete_asset(path)
    if mi is None:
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
            ("Roughness", unreal.MaterialSamplerType.SAMPLERTYPE_LINEAR_GRAYSCALE, "R", unreal.MaterialProperty.MP_ROUGHNESS))
    # Linear Grayscale: the roughness map is imported without sRGB; "Grayscale" failed to compile on Metal (2026-12-11)
    # and the floor panels drew the grey checker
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


def slot_key(mats, name):
    """The material for an imported slot name: an exact match first, else the longest matching prefix (the importer
    can append a suffix). Shortest-first matching gave the black "SteelBlack" steel the grey "Steel" finish."""
    if name in mats:
        return name
    hits = [k for k in mats if name.startswith(k)]
    return max(hits, key=len) if hits else None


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
        key = slot_key(mats, name)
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
            key = slot_key(mats, name)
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


EXT_FLOOD_LUX = 170.0   # what a plaza floodlight puts on the ground under it: bright pools under a night sky
LED_ZERO_CM = 0.0   # set by main(): the top of the stage deck, where the riser picture counts up from


def led_master(rt, mpc=None):
    """M_Prod_LED: graphics + the picture in the camera windows (the live camera with --imag live, else the show's
    video while a reel plays), shown through an LED pixel grid (see LED_HLSL). With the show's
    MPC_ShowLights it runs on the show clock and the lighting script picks its look and level (LedLook, LedBright).
    M_Prod_LEDWorld is the same wall for faces that carry no LED UVs (the band and DJ risers): it lays the picture
    out from where the face stands. -> {role: material instance}"""
    mel = unreal.MaterialEditingLibrary
    reel = show_reel(mpc)
    masters = {False: led_material("M_Prod_LED", rt, mpc, False, reel)}
    try:
        masters[True] = led_material("M_Prod_LEDWorld", rt, mpc, True, reel)
    except Exception as exc:   # the building's screens must not wait on the risers
        warn(f"riser LED material not built ({exc}): the band risers keep their plain glow")
    out = {}
    for role, params in LEDS.items():
        if (role in WORLD_LEDS) not in masters:
            continue
        params = dict(params)
        if role == "Stage":                  # one picture across the whole wall
            params.update(REEL_CANVAS)
        elif role == "Riser":                # in line with the wall behind, across; a band of it over their own height
            params.update({k: v for k, v in REEL_CANVAS.items() if k in ("ReelAcross", "ReelMid")})
        if reel is None:
            params = {k: v for k, v in params.items() if not k.startswith("Reel")}
        name = f"MI_Prod_LED_{role}"
        path = f"{MAT}/{name}"
        if unreal.EditorAssetLibrary.does_asset_exist(path):
            unreal.EditorAssetLibrary.delete_asset(path)
        mi = tools().create_asset(name, MAT, unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
        mel.set_material_instance_parent(mi, masters[role in WORLD_LEDS])
        for k, v in params.items():
            mel.set_material_instance_scalar_parameter_value(mi, k, v)
        if role in WORLD_LEDS:
            mel.set_material_instance_scalar_parameter_value(mi, "Zero", LED_ZERO_CM)
        unreal.EditorAssetLibrary.save_loaded_asset(mi)
        out[role] = mi
    return out


def show_reel(mpc):
    """The show's LED reel texture, if build_show.py --led-reels has made it and the show's MPC_ShowLights can tell
    the screens when a reel plays (its scalar ReelOn: added here if the lighting build has not yet). -> texture or
    None (the screens are then built as before: generated looks and the camera picture)."""
    eal = unreal.EditorAssetLibrary
    if os.environ.get("SV_NO_REEL"):  # a test: the screens' own graphics only, the reel texture left out
        log("LED screens: SV_NO_REEL set, the show's reel is not wired (generated looks only)")
        return None
    if mpc is None or not eal.does_asset_exist(REEL_TEX):
        return None
    try:
        ps = list(mpc.get_editor_property("scalar_parameters") or [])
        if not any(str(q.get_editor_property("parameter_name")) == "ReelOn" for q in ps):
            q = unreal.CollectionScalarParameter()
            q.set_editor_property("parameter_name", "ReelOn")
            q.set_editor_property("default_value", 0.0)
            mpc.set_editor_property("scalar_parameters", ps + [q])
            eal.save_loaded_asset(mpc)
            log("MPC_ShowLights: added ReelOn (0 until a song's reel plays)")
        tex = eal.load_asset(REEL_TEX)
        try:  # an ordinary (sRGB) texture, sampled as Color (sv_media.py makes it so too)
            if tex is not None and not tex.get_editor_property("new_style_output"):
                tex.set_editor_property("new_style_output", True)
                eal.save_loaded_asset(tex)
                log("MT_ShowLED: switched to new-style output (sampled as Color)")
        except Exception as exc:
            warn(f"MT_ShowLED: could not switch to new-style output ({exc}); sampled as External")
    except Exception as exc:
        warn(f"LED reels not wired ({exc}): the screens keep their generated looks")
        return None
    if tex is not None:
        log("LED screens: the show's reel (MT_ShowLED) takes over from the generated looks while a song's reel plays")
    return tex


def reel_canvas(kit):
    """The stage wall as one 16:9 picture that fills it edge to edge (the part that does not fit is cropped off the
    top and bottom, or off the sides of a tall wall)."""
    cols = [e for e in kit.get("elements", []) if e.get("kind") == "led_surface" and e.get("shape", "rect") == "rect"
            and not str(e.get("id", "")).startswith("imag")]
    if not cols:
        return {}
    y0 = min(e["y"] - e["d"] / 2 for e in cols)
    y1 = max(e["y"] + e["d"] / 2 for e in cols)
    tall = max(e["h"] for e in cols)
    across = max(y1 - y0, tall * 16.0 / 9.0)
    return {"ReelAcross": round(across, 2), "ReelTall": float(tall), "ReelMid": round((y0 + y1) / 2, 2),
            "ReelBand": round(min(1.0, tall / (across * 9.0 / 16.0)), 4)}


def led_material(name, rt, mpc, world, reel=None):
    mel = unreal.MaterialEditingLibrary
    mat = new_material(name)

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

    if world:
        lay = custom(mat, LED_WORLD_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT4,
                     {"WP": (expr(unreal.MaterialExpressionWorldPosition, -2100, 0), ""),
                      "N": (expr(unreal.MaterialExpressionVertexNormalWS, -2100, 120), ""),
                      "Zero": (scalar("Zero", 0.0, -500), ""), "PictureH": (scalar("PictureH", 2.4, -400), "")},
                     -1800, 0, "Picture laid out from the world position")

        def pick(code, y):
            return custom(mat, code, unreal.CustomMaterialOutputType.CMOT_FLOAT2, {"L": (lay, "")}, -1500, y, "")
        uvs = [pick("return L.xy;", 0), pick("return L.zw;", 120), pick("return float2(-1.0, -1.0);", 240),
               pick("return float2(0.0, 0.0);", 360)]
    else:
        uvs = []
        for k in range(4):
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
    bright = scalar("Bright", 1.0, 600)
    if mpc is not None:
        def cp(name, y):
            e = expr(unreal.MaterialExpressionCollectionParameter, -1500, y)
            setp(e, "collection", mpc)
            setp(e, "parameter_name", name)
            return e
        beat = custom(mat, CLOCK_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT1,
                      {"Time": (time, ""), "Beat": (cp("Beat", 1500), ""), "BPM": (cp("BPM", 1580), ""),
                       "FreeRun": (cp("FreeRun", 1660), "")}, -1200, 1500, "Show clock")
        look = cp("LedLook", 800)
        lvl = expr(unreal.MaterialExpressionMultiply, -900, 600)
        mel.connect_material_expressions(bright, "", lvl, "A")
        mel.connect_material_expressions(cp("LedBright", 700), "", lvl, "B")
        bright = lvl
    else:  # no show rig yet: free-running at 120 BPM, automatic looks
        beat = custom(mat, "return T * BPM / 60.0;", unreal.CustomMaterialOutputType.CMOT_FLOAT1,
                      {"T": (time, ""), "BPM": (scalar("BPM", 120.0, 700), "")}, -1200, 1500, "Clock")
        look = scalar("Look", -1.0, 800)
    ins = {"UV0": (uvs[0], ""), "UV1": (uvs[1], ""), "UV2": (uvs[2], ""), "UV3": (uvs[3], ""), "Beat": (beat, ""),
           "Feed": (feed, "RGB"),
           "Pitch": (scalar("Pitch", 50.0, 500), ""), "Bright": (bright, ""), "Look": (look, ""),
           "FeedOn": (scalar("FeedOn", 1.0, 900), ""), "FeedGain": (scalar("FeedGain", 1.0, 1000), ""),
           "Ice": (vector("Ice", (0.66, 0.91, 1.0), 1100), ""), "Red": (vector("Red", (1.0, 0.12, 0.18), 1200), ""),
           "Paste": (vector("Paste", (0.95, 0.93, 0.91), 1300), "")}
    if reel is not None and mpc is not None:
        ruv = custom(mat, REEL_UV_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT2,
                     {"UV0": (uvs[0], ""), "UV1": (uvs[1], ""), "UV3": (uvs[3], ""),
                      "Across": (scalar("ReelAcross", 0.0, 1800), ""), "Tall": (scalar("ReelTall", 0.0, 1880), ""),
                      "Mid": (scalar("ReelMid", 0.0, 1960), ""), "Band": (scalar("ReelBand", 1.0, 2040), ""),
                      "Stretch": (scalar("ReelStretch", 1.0, 2120), "")}, -1200, 1900, "Where this point sits in the reel")
        rs = expr(unreal.MaterialExpressionTextureSample, -900, 1900)
        setp(rs, "texture", reel)
        # a Media Texture is sampled as "External"; made with its new-style output it is an sRGB texture, sampled
        # as "Color" (UE 5.3 on Metal, 2026-12-11: "Sampler type is Linear Color, should be Color for MT_ShowLED",
        # the screens' materials failed to compile and every LED surface drew the grey checker)
        kind = "SAMPLERTYPE_EXTERNAL"
        try:
            if reel.get_editor_property("new_style_output"):
                kind = "SAMPLERTYPE_COLOR"
        except Exception:
            pass
        kind = getattr(unreal.MaterialSamplerType, kind, None)
        if kind is not None:
            setp(rs, "sampler_type", kind)
        mel.connect_material_expressions(ruv, "", rs, "UVs")
        ins.update({"Reel": (rs, "RGB"), "ReelOn": (cp("ReelOn", 2300), ""), "ReelGain": (scalar("ReelGain", 1.0, 2200), ""),
                    "ReelLevel": (scalar("ReelLevel", REEL_LEVEL, 2400), "")})
    # what a camera window shows. Live: the IMAG camera's picture. Video (the default: the camera does not film, so
    # its picture would stand still or black): the show's video filling the window while a reel plays, and the
    # screen's own graphics the rest of the time.
    code = LED_HLSL.replace("//REEL//\n", REEL_MIX_HLSL if "Reel" in ins else "")
    mix = expr(unreal.MaterialExpressionConstant, -900, -150)
    setp(mix, "r", 1.0 if IMAG_LIVE else 0.0)
    ins["FeedMix"] = (mix, "")
    if not IMAG_LIVE and "Reel" in ins:
        setp(feed, "texture", reel)
        if kind is not None:
            setp(feed, "sampler_type", kind)
        ins["FeedMix"] = ins["ReelOn"]
        code = code.replace("Feed * FeedGain", "Feed * ReelLevel")
    led = expr(unreal.MaterialExpressionCustom, -500, 300)
    setp(led, "code", code)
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
    return mat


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


IMAG_LIVE = False   # --imag live sets it (main)


def imag_filming(cam, live):
    """The IMAG camera films every frame only when live: a second full render of the stadium each frame."""
    cc = cam.get_editor_property("capture_component2d")
    setp(cc, "capture_every_frame", live)
    setp(cc, "capture_on_movement", live)


def apply_imag_mode():
    """--imag on the IMAG camera already in the level (the bowl step makes it; other steps leave it standing)."""
    cam = sv_imag.find_camera(actors())
    if cam is None:
        return
    imag_filming(cam, IMAG_LIVE)
    log("IMAG camera: live, filming the stage every frame into RT_IMAG" if IMAG_LIVE else
        "IMAG camera: switched off (--imag video): the screens play the show's video, not a live picture")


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
    imag_filming(cam, IMAG_LIVE)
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
    led_step(a, kit, src, folder, venue_loc, floor_z_cm, mats)
    imag_camera(f"{folder}/IMAG", floor_z_cm, a.kit, render_target())
    return n


LED_LABELS = ("Prod_RibbonLED", "Prod_SkyBoardLED", "Prod_StageLED", "Prod_VIPScreenLED", "Prod_RibbonFrame",
              "Prod_SkyBoardFrame")
LED_ROLES = {"RibbonLED": "Ribbon", "SkyBoardLED": "SkyBoard", "StageLED": "Stage", "VIPScreenLED": "Vip"}
RISER_SLOTS = ("BandLED", "BoothFacade")    # sv_band.py: the band risers' fascia and the DJ booth's front


def riser_leds(leds):
    """The band's risers and the DJ booth carry the same picture as the LED wall behind them (they were a flat blue
    and gold glow). They are built by sv_band.py (actors SV_Band_*), which keeps this material when it rebuilds."""
    n = 0
    if "Riser" not in leds:
        return n
    for x in actors():
        if not isinstance(x, unreal.StaticMeshActor) or not x.get_actor_label().startswith("SV_Band_"):
            continue
        comp = x.static_mesh_component
        mesh = comp.get_editor_property("static_mesh")
        if not mesh:
            continue
        for i, sl in enumerate(mesh.get_editor_property("static_materials")):
            slot = str(sl.get_editor_property("material_slot_name"))
            if any(slot == k or slot.startswith(k + "_") or slot.startswith(k + ".") for k in RISER_SLOTS):
                comp.set_material(i, leds["Riser"])
                n += 1
    if n:
        log(f"band risers and DJ booth: {n} LED faces now play the show visuals with the wall")
    else:
        log("band risers: none in this level yet (build the band, then run --steps led)")
    return n


def led_step(a, kit, src, folder, venue_loc, floor_z_cm, mats):
    """Every LED screen of the building and the stage, the screen at the VIP riser, and the cabinet frames round
    the bowl's screens. Runs inside the bowl step, and on its own (--steps led) to renew the screens without
    touching the seats."""
    bm = json.load(open(os.path.join(src, "bowl_manifest.json")))
    fm = json.load(open(os.path.join(src, "manifest.json")))
    dest = f"{DEST}/{kit['stageKit']}"
    for x in list(actors()):
        if x.get_actor_label() in LED_LABELS:
            sub().destroy_actor(x)
    rt = render_target()
    mpc = unreal.EditorAssetLibrary.load_asset(sv_lights.MPC_PATH) if unreal.EditorAssetLibrary.does_asset_exist(sv_lights.MPC_PATH) else None
    leds = led_master(rt, mpc)
    for p in bm["led"] + fm.get("led", []):
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(src, p["file"]), name, dest, False)
        full_precision_uvs(mesh)
        uv_sets = 0
        try:
            uv_sets = int(static_mesh_tools().get_num_uv_channels(mesh, 0))
        except Exception:
            pass
        if uv_sets and uv_sets < 4:
            warn(f"{name}: imported with {uv_sets} UV sets, the LED picture needs 4 (pull the repository again)")
        loc = unreal.Vector(0, 0, floor_z_cm) if p["frame"] == "floor" else unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z)
        role = LED_ROLES[p["role"]]
        place(mesh, name.replace("SM_Prod_", "Prod_"), f"{folder}/Bowl", loc, {"LED": leds[role]}, p["bbox_m"])
        log(f"{name}: {p['tris']:,} triangles of LED ({role})")
    riser_leds(leds)
    for p in bm.get("frames", []):
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(src, p["file"]), name, dest, False)
        act = place(mesh, name.replace("SM_Prod_", "Prod_"), f"{folder}/Bowl",
                    unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z), mats, p["bbox_m"])
        setp(act.static_mesh_component, "cast_shadow", False)
        log(f"{name}: cabinet frames round the screens ({p['tris']:,} triangles)")
    # the kit's greybox LED boxes become black cabinets behind the new LED faces
    ids = {e["id"] for e in kit["elements"] if e["kind"] == "led_surface"}
    for x in actors():
        lab = x.get_actor_label()
        if lab.startswith(kit["stageKit"] + "_") and lab[len(kit["stageKit"]) + 1:] in ids and isinstance(x, unreal.StaticMeshActor):
            x.static_mesh_component.set_material(0, mats["Console"])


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


def exterior_step(a, kit, src, folder, venue_loc, mats):
    """Show night outside the building (pipeline/production/build_exterior_assets.py): the entry gates, the merch
    and food rows and the tour's truck compound on the plaza, and a floodlight where every tower stands."""
    import math
    f = os.path.join(src, "exterior_manifest.json")
    if not os.path.exists(f):
        warn("exterior: no exterior_manifest.json (run pipeline/production/build_exterior_assets.py); nothing placed")
        return 0
    em = json.load(open(f))
    dest = f"{DEST}/{kit['stageKit']}"
    loc = unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z)
    for p in em["parts"]:
        name = os.path.splitext(p["file"])[0]
        mesh = import_mesh(os.path.join(src, p["file"]), name, dest, a.nanite)
        place(mesh, name.replace("SM_Prod_", "Prod_"), f"{folder}/Exterior", loc, mats, p["bbox_m"])
        log(f"{name}: {p['tris']:,} triangles placed")
    n = 0
    for i, h in enumerate(em.get("lamps", [])):
        p, t = h["pos"], h["aim"]                      # metres, venue frame: Unreal's y runs the other way
        at = unreal.Vector(venue_loc.x + p[0] * 100.0, venue_loc.y - p[1] * 100.0, venue_loc.z + p[2] * 100.0)
        d = (t[0] - p[0], -(t[1] - p[1]), t[2] - p[2])
        yaw = math.degrees(math.atan2(d[1], d[0]))
        pitch = math.degrees(math.atan2(d[2], math.hypot(d[0], d[1])))
        x = sub().spawn_actor_from_class(unreal.SpotLight, at, unreal.Rotator(0.0, pitch, yaw))
        x.set_actor_label(f"Prod_ExtFlood_{i + 1:02d}")
        x.set_folder_path(f"{folder}/Exterior")
        c = x.get_editor_property("spot_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        up = max(p[2] - t[2], 1.5)                     # a tall tower throws further than a stand's header light
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", round(EXT_FLOOD_LUX * up * up)),
                     ("light_color", unreal.Color(255, 244, 228, 255)),
                     ("outer_cone_angle", 58.0), ("inner_cone_angle", 30.0),
                     ("attenuation_radius", max(1200.0, 450.0 * up)), ("volumetric_scattering_intensity", 0.0),
                     ("cast_shadows", False)):           # unshadowed and short-ranged: the Mac can afford them
            setp(c, k, v)
        n += 1
    log(f"exterior: {len(em['parts'])} parts on the plaza, {n} floodlights")
    return n


# ---------------- lights ----------------
# The pan sweep every moving light shares (heads, yokes and their beams turn together about the head's pivot):
# D = vertex - instance pivot (cm), P = instance pivot. A slow sine about the vertical axis, phase-shifted along
# the rig so the group moves as a wave; Sweep is the half-swing in degrees, Bars the bars per cycle at BPM.
SWEEP_HLSL = r"""
float cyc = Beat / max(Bars * 4.0, 0.25);
float ph = P.y * 0.0004 + P.x * 0.0002;
float a = radians(Sweep * Pan) * sin(6.2831853 * (cyc + ph));
float c = cos(a), s = sin(a);
float3 r = float3(D.x * c - D.y * s, D.x * s + D.y * c, D.z);
return r - D;
"""
# the show clock: the sequence keys Beat (beats since the first downbeat); with no show playing it runs free at BPM
CLOCK_HLSL = r"""
return FreeRun > 0.5 ? Time * BPM / 60.0 : Beat;
"""
# A = lens level, beam level, sweep (deg), strobe (flashes per beat); B.x = chase (+ toward the audience, - back);
# C = colour. Strobe flashes last 0.15 of a beat; the chase is a pulse running along the rig once every 2 beats.
FX_EMIT_HLSL = r"""
float on = A.w > 0.0 ? ((frac(Beat * A.w) / A.w) < 0.15 ? 1.0 : 0.0) : 1.0;
float ch = 1.0;
if (abs(B.x) > 0.01) {
    float ph = frac(Beat * 0.5 - sign(B.x) * P.x / 1600.0);
    ch = lerp(1.0, 0.15 + exp(-ph * 6.0), saturate(abs(B.x)));
}
return C.rgb * A.x * on * ch * IsLens + Own * OwnBright;
"""
# a beam of light in haze: brightest at the lens, fading along the beam; bright where the cone faces the eye, soft
# at its silhouette; a slow drift so the haze looks alive; soft where it meets the floor or the seats (Fade)
BEAM_HLSL = r"""
float fall = (exp(-3.0 * U) + 1.5 * exp(-40.0 * U)) * saturate(1.0 - U) * saturate(1.0 - U);
float face = abs(dot(normalize(N), normalize(V)));
face = face * face;
float drift = 0.8 + 0.2 * sin(Beat * 0.37 + U * 9.0);
float on = A.w > 0.0 ? ((frac(Beat * A.w) / A.w) < 0.15 ? 1.0 : 0.0) : 1.0;
float ch = 1.0;
if (abs(B.x) > 0.01) {
    float ph = frac(Beat * 0.5 - sign(B.x) * P.x / 1600.0);
    ch = lerp(1.0, 0.15 + exp(-ph * 6.0), saturate(abs(B.x)));
}
return C.rgb * A.y * Haze * fall * face * drift * Fade * on * ch;
"""


def select_code(n, prefix):
    """HLSL picking input <prefix><Group> (no arrays: Metal-safe)."""
    lines = [f"float4 r = {prefix}0;"]
    lines += [f"if (G > {k - 0.5}) r = {prefix}{k};" for k in range(1, n)]
    return "\n".join(lines + ["return r;"])
# low fog: two octaves of drifting value noise, thinning toward the deck edges (E = 0 at the edge, 1 inside)
FOG_HLSL = r"""
float2 p = UV * 0.35 + float2(T * 0.05, T * 0.021);
float2 i = floor(p); float2 f = frac(p); f = f * f * (3.0 - 2.0 * f);
float a = frac(sin(dot(i, float2(127.1, 311.7))) * 43758.5453);
float b = frac(sin(dot(i + float2(1, 0), float2(127.1, 311.7))) * 43758.5453);
float c = frac(sin(dot(i + float2(0, 1), float2(127.1, 311.7))) * 43758.5453);
float d = frac(sin(dot(i + float2(1, 1), float2(127.1, 311.7))) * 43758.5453);
float n = lerp(lerp(a, b, f.x), lerp(c, d, f.x), f.y);
float2 q = UV * 0.9 - float2(T * 0.08, -T * 0.03) + 17.0;
i = floor(q); f = frac(q); f = f * f * (3.0 - 2.0 * f);
a = frac(sin(dot(i, float2(127.1, 311.7))) * 43758.5453);
b = frac(sin(dot(i + float2(1, 0), float2(127.1, 311.7))) * 43758.5453);
c = frac(sin(dot(i + float2(0, 1), float2(127.1, 311.7))) * 43758.5453);
d = frac(sin(dot(i + float2(1, 1), float2(127.1, 311.7))) * 43758.5453);
n = 0.65 * n + 0.35 * lerp(lerp(a, b, f.x), lerp(c, d, f.x), f.y);
return saturate((n - 0.25) * 1.6) * smoothstep(0.0, 1.0, E) * Density;
"""
LIGHT_PARTS = {"spot": "Spot", "beam": "Beam", "wash": "Wash"}


def custom(mat, code, out_type, inputs, x, y, desc):
    mel = unreal.MaterialEditingLibrary
    e = mel.create_material_expression(mat, unreal.MaterialExpressionCustom, x, y)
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
        mel.connect_material_expressions(src, pin, e, n)
    return e


def light_params(mat, x, y0, names):
    mel = unreal.MaterialEditingLibrary
    out = {}
    for k, (name, v) in enumerate(names.items()):
        if isinstance(v, tuple):
            e = mel.create_material_expression(mat, unreal.MaterialExpressionVectorParameter, x, y0 + 110 * k)
            setp(e, "default_value", unreal.LinearColor(*v, 1.0))
        else:
            e = mel.create_material_expression(mat, unreal.MaterialExpressionScalarParameter, x, y0 + 110 * k)
            setp(e, "default_value", float(v))
        setp(e, "parameter_name", name)
        out[name] = e
    return out


class Outs:
    """Wires a material's outputs. UE 5.3 Python hides MP_WORLD_POSITION_OFFSET, so where it is missing every output
    goes through one MakeMaterialAttributes node (which has a World Position Offset pin) into the material's
    attributes input instead; if that is hidden too, the material is built without WPO."""
    PINS = {"base": ("MP_BASE_COLOR", "BaseColor"), "rough": ("MP_ROUGHNESS", "Roughness"),
            "metal": ("MP_METALLIC", "Metallic"), "emit": ("MP_EMISSIVE_COLOR", "EmissiveColor"),
            "wpo": ("MP_WORLD_POSITION_OFFSET", "WorldPositionOffset"), "normal": ("MP_NORMAL", "Normal"),
            "spec": ("MP_SPECULAR", "Specular"), "mask": ("MP_OPACITY_MASK", "OpacityMask")}

    def __init__(self, mat):
        self.mel = unreal.MaterialEditingLibrary
        self.mp = unreal.MaterialProperty
        self.make = None
        self.wpo_pin = WPO_PINS.get(mat.get_path_name())   # made by new_material(..., wpo=True) on UE 5.3
        attrs = getattr(self.mp, "MP_MATERIAL_ATTRIBUTES", None)
        if self.wpo_pin is None and getattr(self.mp, "MP_WORLD_POSITION_OFFSET", None) is None and attrs is not None:
            try:
                mat.set_editor_property("use_material_attributes", True)
                self.make = self.mel.create_material_expression(mat, unreal.MaterialExpressionMakeMaterialAttributes, -400, 300)
                self.mel.connect_material_property(self.make, "", attrs)
                log(f"{mat.get_name()}: outputs wired through Make Material Attributes (World Position Offset)")
            except Exception as exc:
                warn(f"{mat.get_name()}: material attributes not available ({exc})")
                self.make = None
                setp(mat, "use_material_attributes", False)

    def can_wpo(self):
        return (self.wpo_pin is not None or self.make is not None
                or getattr(self.mp, "MP_WORLD_POSITION_OFFSET", None) is not None)

    def connect(self, expr, key, pin=""):
        if key == "wpo" and self.wpo_pin is not None:
            ok = self.mel.connect_material_expressions(expr, pin, self.wpo_pin, "A")
            if not ok:
                warn("could not connect to the World Position Offset node from the engine template")
            return ok
        if self.make is not None:
            want = self.PINS[key][1]
            # the pin's name as this Unreal spells it (with or without spaces), else the name we expect
            names = [want, " ".join(w for w in re.findall(r"[A-Z][a-z]*", want))]
            try:
                real = [str(n) for n in self.mel.get_material_expression_input_names(self.make)]
                names = [n for n in real if n.replace(" ", "").lower() == want.lower()] + names
            except Exception:
                pass
            for n in names:
                if self.mel.connect_material_expressions(expr, pin, self.make, n):
                    return True
            warn(f"Make Material Attributes: could not connect {want} (tried {names})")
            return False
        prop = getattr(self.mp, self.PINS[key][0], None)
        if prop is None:
            return False
        return self.mel.connect_material_property(expr, pin, prop)


def show_inputs(mat, mpc, groups):
    """The show clock and the group's A/B/C vectors from MPC_ShowLights, picked by the instance's Group parameter."""
    mel = unreal.MaterialEditingLibrary
    prm = light_params(mat, -2300, 1300, {"Group": 0.0})

    def cp(name, y):
        e = mel.create_material_expression(mat, unreal.MaterialExpressionCollectionParameter, -2600, y)
        setp(e, "collection", mpc)
        setp(e, "parameter_name", name)
        return e
    t = mel.create_material_expression(mat, unreal.MaterialExpressionTime, -2300, 1400)
    clock = custom(mat, CLOCK_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT1,
                   {"Time": (t, ""), "Beat": (cp("Beat", 1400), ""), "BPM": (cp("BPM", 1480), ""),
                    "FreeRun": (cp("FreeRun", 1560), "")}, -2000, 1400, "Show clock")
    vec = {}
    for k, part in enumerate("ABC"):
        ins = {"G": (prm["Group"], "")}
        for i, g in enumerate(groups):
            ins[f"{part}{i}"] = (cp(f"{g}_{part}", 1700 + 3000 * k + 80 * i), "")
        vec[part] = custom(mat, select_code(len(groups), part), unreal.CustomMaterialOutputType.CMOT_FLOAT4, ins,
                           -2000, 1700 + 3000 * k, f"Group {part}")
    return clock, vec


def sweep_wpo(mat, outs, clock, sweep_src, bars, pan, piv):
    """World position offset that pans a moving light about its own pivot (see SWEEP_HLSL)."""
    mel = unreal.MaterialEditingLibrary
    if not outs.can_wpo():
        if not globals().get("_WPO_WARNED"):
            warn("this Unreal's Python cannot reach World Position Offset: moving lights are built without the pan sweep")
            globals()["_WPO_WARNED"] = True
        return
    wp = mel.create_material_expression(mat, unreal.MaterialExpressionWorldPosition, -1600, 900)
    try:
        wp.set_editor_property("world_position_shader_offset", unreal.WorldPositionIncludedOffsets.WPT_EXCLUDE_ALL_SHADER_OFFSETS)
    except Exception as exc:
        warn(f"world position node: {exc}")
    d = mel.create_material_expression(mat, unreal.MaterialExpressionSubtract, -1400, 950)
    mel.connect_material_expressions(wp, "", d, "A")
    mel.connect_material_expressions(piv, "", d, "B")
    sw = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -1400, 1050)
    for k, v in (("r", False), ("g", False), ("b", True), ("a", False)):
        setp(sw, k, v)
    mel.connect_material_expressions(sweep_src, "", sw, "")
    e = custom(mat, SWEEP_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
               {"D": (d, ""), "P": (piv, ""), "Beat": (clock, ""), "Sweep": (sw, ""), "Bars": (bars, ""), "Pan": (pan, "")},
               -1100, 950, "Pan sweep")
    if outs.connect(e, "wpo"):
        log(f"{mat.get_name()}: pan sweep wired to World Position Offset")
    else:
        warn(f"{mat.get_name()}: pan sweep not connected, these lights hold still")


def fixture_master(mpc, groups):
    """M_Prod_Fixture: black fixture bodies and glowing lenses, run by the show (MPC_ShowLights)."""
    mel = unreal.MaterialEditingLibrary
    mat = new_material("M_Prod_Fixture", wpo=True)
    setp(mat, "used_with_instanced_static_meshes", True)
    prm = light_params(mat, -2300, 0, {"Color": (0.02, 0.02, 0.022), "Roughness": 0.45, "Metallic": 0.3, "IsLens": 0.0,
                                       "Pan": 1.0, "Bars": 4.0, "Own": (0.0, 0.0, 0.0), "OwnBright": 0.0})
    outs = Outs(mat)
    outs.connect(prm["Color"], "base")
    outs.connect(prm["Roughness"], "rough")
    outs.connect(prm["Metallic"], "metal")
    clock, v = show_inputs(mat, mpc, groups)
    piv = mel.create_material_expression(mat, unreal.MaterialExpressionObjectPositionWS, -1600, 1000)
    sweep_wpo(mat, outs, clock, v["A"], prm["Bars"], prm["Pan"], piv)
    em = custom(mat, FX_EMIT_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                {"A": (v["A"], ""), "B": (v["B"], ""), "C": (v["C"], ""), "Beat": (clock, ""), "P": (piv, ""),
                 "IsLens": (prm["IsLens"], ""), "Own": (prm["Own"], ""), "OwnBright": (prm["OwnBright"], "")},
                -1100, 300, "Lens")
    outs.connect(em, "emit")
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def beam_master(mpc, groups):
    """M_Prod_Beam: a beam of light in haze on the unit beam cone (additive, unlit, two-sided), run by the show."""
    mel = unreal.MaterialEditingLibrary
    mat = new_material("M_Prod_Beam", wpo=True)
    for k, v in (("used_with_instanced_static_meshes", True), ("blend_mode", unreal.BlendMode.BLEND_ADDITIVE),
                 ("shading_model", unreal.MaterialShadingModel.MSM_UNLIT), ("two_sided", True)):
        setp(mat, k, v)
    prm = light_params(mat, -2300, 0, {"Haze": 1.0, "Pan": 1.0, "Bars": 4.0, "FadeDistance": 150.0})
    outs = Outs(mat)
    clock, v = show_inputs(mat, mpc, groups)
    piv = mel.create_material_expression(mat, unreal.MaterialExpressionObjectPositionWS, -1600, 1000)
    sweep_wpo(mat, outs, clock, v["A"], prm["Bars"], prm["Pan"], piv)
    uv = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1600, 300)
    u = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -1400, 300)
    for k, val in (("r", True), ("g", False), ("b", False), ("a", False)):
        setp(u, k, val)
    mel.connect_material_expressions(uv, "", u, "")
    n = mel.create_material_expression(mat, unreal.MaterialExpressionVertexNormalWS, -1600, 420)
    cv = mel.create_material_expression(mat, unreal.MaterialExpressionCameraVectorWS, -1600, 520)
    one = mel.create_material_expression(mat, unreal.MaterialExpressionConstant, -1600, 620)
    setp(one, "r", 1.0)
    fade = mel.create_material_expression(mat, unreal.MaterialExpressionDepthFade, -1400, 620)
    mel.connect_material_expressions(one, "", fade, "Opacity")
    mel.connect_material_expressions(prm["FadeDistance"], "", fade, "FadeDistance")
    em = custom(mat, BEAM_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT3,
                {"U": (u, ""), "N": (n, ""), "V": (cv, ""), "A": (v["A"], ""), "B": (v["B"], ""), "C": (v["C"], ""),
                 "Beat": (clock, ""), "P": (piv, ""), "Haze": (prm["Haze"], ""), "Fade": (fade, "")},
                -1100, 300, "Beam in haze")
    outs.connect(em, "emit")
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def low_fog_material():
    """M_Prod_LowFog: soft drifting low fog, lit by the rig (translucent, volumetric lighting)."""
    mel = unreal.MaterialEditingLibrary
    mat = new_material("M_Prod_LowFog")
    for k, v in (("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT), ("two_sided", True)):
        setp(mat, k, v)
    try:
        mat.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_VOLUMETRIC_NON_DIRECTIONAL)
    except Exception as exc:
        warn(f"low fog lighting mode: {exc}")
    prm = light_params(mat, -1900, 0, {"Color": (0.75, 0.78, 0.82), "Glow": (0.004, 0.006, 0.012), "Density": 0.35})
    mel.connect_material_property(prm["Color"], "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(prm["Glow"], "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)
    uv0 = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1600, 300)
    uv1 = mel.create_material_expression(mat, unreal.MaterialExpressionTextureCoordinate, -1600, 420)
    setp(uv1, "coordinate_index", 1)
    e = mel.create_material_expression(mat, unreal.MaterialExpressionComponentMask, -1400, 420)
    for k, v in (("r", True), ("g", False), ("b", False), ("a", False)):
        setp(e, k, v)
    mel.connect_material_expressions(uv1, "", e, "")
    t = mel.create_material_expression(mat, unreal.MaterialExpressionTime, -1600, 520)
    fog = custom(mat, FOG_HLSL, unreal.CustomMaterialOutputType.CMOT_FLOAT1,
                 {"UV": (uv0, ""), "E": (e, ""), "T": (t, ""), "Density": (prm["Density"], "")}, -1100, 300, "Low fog")
    fade = mel.create_material_expression(mat, unreal.MaterialExpressionDepthFade, -800, 300)
    mel.connect_material_expressions(fog, "", fade, "Opacity")
    mel.connect_material_property(fade, "", unreal.MaterialProperty.MP_OPACITY)
    mel.recompile_material(mat)
    unreal.EditorAssetLibrary.save_loaded_asset(mat)
    return mat


def mi(parent, name, scalars=None, vectors=None):
    mel = unreal.MaterialEditingLibrary
    path = f"{MAT}/Lights/{name}"
    if unreal.EditorAssetLibrary.does_asset_exist(path):
        unreal.EditorAssetLibrary.delete_asset(path)
    m = tools().create_asset(name, f"{MAT}/Lights", unreal.MaterialInstanceConstant, unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(m, parent)
    for k, v in (scalars or {}).items():
        mel.set_material_instance_scalar_parameter_value(m, k, float(v))
    for k, v in (vectors or {}).items():
        mel.set_material_instance_vector_parameter_value(m, k, unreal.LinearColor(*v, 1.0))
    unreal.EditorAssetLibrary.save_loaded_asset(m)
    return m


def group_materials(lm, still, mpc):
    """Per group: body (pans), lens (glows, pans, strobes), fixed lens (glows, never pans) and beam MIs; plus static
    bodies and menu displays. The show drives them all through MPC_ShowLights; each MI only says which group it is."""
    groups = list(lm["groups"])
    fxm, bm = fixture_master(mpc, groups), beam_master(mpc, groups)
    pan = 0.0 if still else 1.0
    out = {"_static": mi(fxm, "MI_Prod_Fx_Static", {"Pan": 0.0}),
           "_display": mi(fxm, "MI_Prod_Fx_Display", {"Pan": 0.0, "OwnBright": 0.4}, {"Own": (0.35, 0.55, 1.0)})}
    for i, (g, c) in enumerate(lm["groups"].items()):
        base = {"Group": float(i), "Bars": c["bars"], "Pan": pan}
        out[g] = {"body": mi(fxm, f"MI_Prod_Fx_{g}_Body", base),
                  "lens": mi(fxm, f"MI_Prod_Fx_{g}_Lens", dict(base, IsLens=1.0, Roughness=0.1), {"Color": (0.01, 0.01, 0.01)}),
                  "lens_fixed": mi(fxm, f"MI_Prod_Fx_{g}_LensFixed", dict(base, IsLens=1.0, Roughness=0.1, Pan=0.0),
                                   {"Color": (0.01, 0.01, 0.01)}),
                  "beam": mi(bm, f"MI_Prod_Fx_{g}_Beam", base)}
    return out


def ue_xf(pos_m, yaw, tilt, scale=(1.0, 1.0, 1.0)):
    """Floor-frame metres and kit-frame aim (yaw toward +y, tilt up) -> Unreal transform under the rig actor."""
    return unreal.Transform(unreal.Vector(pos_m[0] * 100.0, -pos_m[1] * 100.0, pos_m[2] * 100.0),
                            unreal.Rotator(0.0, tilt, -yaw), unreal.Vector(*scale))


def instanced(host, name, mesh, slot_mats, xforms, bounds=1.0):
    comp = add_instanced_component(host, name)
    comp.set_static_mesh(mesh)
    setp(comp, "mobility", unreal.ComponentMobility.STATIC)
    setp(comp, "cast_shadow", False)
    if bounds != 1.0:
        setp(comp, "bounds_scale", bounds)
    try:
        comp.set_collision_profile_name("NoCollision")
    except Exception:
        pass
    for i, sl in enumerate(mesh.get_editor_property("static_materials")):
        nm = str(sl.get_editor_property("material_slot_name"))
        key = slot_key(slot_mats, nm)
        if key:
            comp.set_material(i, slot_mats[key])
    comp.add_instances(xforms, False)
    return comp


def real_light(f, folder, floor_z_cm, pivot_m):
    """A real spotlight on a fixture: the follow spots, the deck keys and the column-top skyline beams."""
    import math
    r = f["real"]
    loc = unreal.Vector(pivot_m[0] * 100.0, -pivot_m[1] * 100.0, floor_z_cm + pivot_m[2] * 100.0)
    rot = unreal.Rotator(0.0, f["tilt"], -f["yaw"])
    a = sub().spawn_actor_from_class(unreal.SpotLight, loc, rot)
    a.set_actor_label(f"Light_{f['id']}")
    a.set_folder_path(folder)
    c = a.get_editor_property("spot_light_component")
    c.set_mobility(unreal.ComponentMobility.MOVABLE)
    col = f.get("_color", (1.0, 1.0, 1.0))
    for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", r["cd"]),
                 ("light_color", unreal.Color(int(col[0] * 255), int(col[1] * 255), int(col[2] * 255), 255)),
                 ("outer_cone_angle", r["cone"]), ("inner_cone_angle", r["cone"] * 0.6),
                 ("attenuation_radius", 25000.0), ("volumetric_scattering_intensity", r["haze"]),
                 ("cast_shadows", bool(r["shadows"]))):
        setp(c, k, v)
    return a


def lights_step(a, kit, src, folder, venue_loc, floor_z_cm, mats):
    import math
    lm = json.load(open(os.path.join(src, "lights_manifest.json")))
    dest = f"{DEST}/{kit['stageKit']}/Lights"
    # the greybox rig from night_look.py gives way to the real one
    old = f"Show/{kit['stageKit']}/Lights"
    n_old = 0
    for x in list(actors()):
        if str(x.get_folder_path()).startswith(old):
            sub().destroy_actor(x)
            n_old += 1
    if n_old:
        log(f"removed {n_old} greybox lights from {old}")
    meshes = {}
    for p in lm["parts"]:
        name = os.path.splitext(p["file"])[0]
        meshes[name] = import_mesh(os.path.join(src, p["file"]), name, dest, False)
    mpc = sv_lights.ensure_mpc(lm, log)
    gm = group_materials(lm, a.still, mpc)
    static = {"Fixture": gm["_static"], "Lens": gm["_display"]}
    full_precision_uvs(meshes["SM_Prod_BeamCone"])
    full_precision_uvs(meshes["SM_Prod_LowFog"])
    # rigging, low fog
    floor_loc = unreal.Vector(0, 0, floor_z_cm)
    rp = next(p for p in lm["parts"] if p["file"] == "SM_Prod_LightRigging.fbx")
    place(meshes["SM_Prod_LightRigging"], "Prod_LightRigging", f"{folder}/Lights", floor_loc, mats, rp["bbox_m"])
    fp = next(p for p in lm["parts"] if p["file"] == "SM_Prod_LowFog.fbx")
    fog = place(meshes["SM_Prod_LowFog"], "Prod_LowFog", f"{folder}/Lights", floor_loc,
                {"LowFog": mi(low_fog_material(), "MI_Prod_LowFog")}, fp["bbox_m"])
    setp(fog.static_mesh_component, "cast_shadow", False)
    # fixtures: one actor per group, instanced parts
    by_group = {}
    for f in lm["fixtures"]:
        by_group.setdefault(f["group"], []).append(f)
    n_fx = n_beams = n_real = 0
    ap = lm["laserAperture"]
    for g, fx in by_group.items():
        cfg, m = lm["groups"][g], gm[g]
        moving = {"Fixture": m["body"], "Lens": m["lens"]}
        fixed = {"Fixture": gm["_static"], "Lens": m["lens_fixed"]}   # strobes, blinders, lasers: the body never pans
        host = sub().spawn_actor_from_class(unreal.StaticMeshActor, floor_loc)
        host.set_actor_label(f"Prod_Lights_{g}")
        host.set_folder_path(f"{folder}/Lights")
        setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
        parts, beams = {}, []
        for f in fx:
            typ, pos = f["type"], f["pos"]
            if typ in LIGHT_PARTS:
                cap = LIGHT_PARTS[typ]
                piv = [pos[0], pos[1], pos[2] + lm["types"][typ]["pivot"]]
                parts.setdefault((f"SM_Prod_Fx_{cap}_Base", "static"), []).append(ue_xf(pos, f["yaw"], 0.0))
                parts.setdefault((f"SM_Prod_Fx_{cap}_Yoke", "moving"), []).append(ue_xf(piv, f["yaw"], 0.0))
                parts.setdefault((f"SM_Prod_Fx_{cap}_Head", "moving"), []).append(ue_xf(piv, f["yaw"], f["tilt"]))
            elif typ == "follow":
                piv = pos
            else:
                piv = pos
                parts.setdefault((f"SM_Prod_Fx_{typ.capitalize()}", "fixed"), []).append(ue_xf(pos, f["yaw"], f["tilt"]))
            if "beam" in f:
                L, h = f["beam"]["len"], f["beam"]["half"]
                r = L * math.tan(math.radians(h))
                beams.append(ue_xf(piv, f["yaw"], f["tilt"], (L, r, r)))
            if "fan" in f:  # laser: a fan of beams from the aperture
                cy, sy = math.cos(math.radians(f["yaw"])), math.sin(math.radians(f["yaw"]))
                o = [pos[0] + ap[0] * cy - ap[1] * sy, pos[1] + ap[0] * sy + ap[1] * cy, pos[2] + ap[2]]
                fn = f["fan"]
                for k in range(fn["count"]):
                    dy = -fn["spread"] / 2 + fn["spread"] * k / max(fn["count"] - 1, 1)
                    r = fn["len"] * math.tan(math.radians(lm["types"]["laser"]["half"]))
                    beams.append(ue_xf(o, f["yaw"] + dy, f["tilt"], (fn["len"], r, r)))
            if "real" in f:
                f["_color"] = cfg["color"]
                real_light(f, f"{folder}/Lights/Real", floor_z_cm, piv)
                n_real += 1
            n_fx += 1
        for (name, kind), xf in parts.items():
            instanced(host, name.replace("SM_Prod_Fx_", ""), meshes[name], {"static": static, "fixed": fixed}.get(kind, moving),
                      xf, 1.5 if kind == "moving" else 1.0)
        if beams:
            instanced(host, "Beams", meshes["SM_Prod_BeamCone"], {"Beam": m["beam"]}, beams, 3.0)
            n_beams += len(beams)
        log(f"lights {g}: {len(fx)} fixtures, {len(beams)} beams")
    # house: aisle step lights on every row end and aisle (venue frame, like the seats)
    al = lm["aisleLights"]["lights"]
    host = sub().spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(venue_loc.x, venue_loc.y, venue_loc.z))
    host.set_actor_label("Prod_AisleLights")
    host.set_folder_path(f"{folder}/Lights")
    setp(host.static_mesh_component, "mobility", unreal.ComponentMobility.STATIC)
    xf = [unreal.Transform(unreal.Vector(x, y, z), unreal.Rotator(0.0, 0.0, yaw), unreal.Vector(1, 1, 1)) for x, y, z, yaw in al]
    instanced(host, "AisleLights", meshes["SM_Prod_Fx_Aisle"], {"Fixture": gm["_static"], "Lens": gm["aisle"]["lens_fixed"]}, xf)
    houses = house_lights(lm, f"{folder}/Lights/House", venue_loc)
    # the LED screens join the show clock: rebuild their material on MPC_ShowLights and put it back on the screens
    relink_leds(folder, led_master(render_target(), mpc))
    # haze: let the volumetric fog reach the far end of the house so the skyline beams read from every seat
    for fa in [x for x in actors() if isinstance(x, unreal.ExponentialHeightFog)]:
        c = fa.get_editor_property("component")
        setp(c, "volumetric_fog_distance", 20000.0)
    c = lm["counts"]
    log(f"lights built: {n_fx} fixtures ({c.get('spot', 0)} spots, {c.get('beam', 0)} beams, {c.get('wash', 0)} washes, "
        f"{c.get('strobe', 0)} strobes, {c.get('blinder', 0)} blinders, {c.get('laser', 0)} lasers, {c.get('follow', 0)} "
        f"follow spots), {n_beams} beams of light, {n_real} real lights, {len(al):,} aisle lights, {len(houses)} house "
        f"lights, patched over {lm['dmxUniverses']} DMX universes.")
    bind_shows(a, lm, folder)


def house_lights(lm, folder, venue_loc):
    """The building's house lights: a ring of warm floods under the roof edge, each aimed at its slice of the bowl.
    Full at walk-in; the show takes them out at the top and brings them back after the last song."""
    out = []
    for h in lm.get("houseLights", {}).get("lights", []):
        p, t = h["pos"], h["aim"]
        loc = unreal.Vector(venue_loc.x + p[0], venue_loc.y + p[1], venue_loc.z + p[2])
        d = unreal.Vector(t[0] - p[0], t[1] - p[1], t[2] - p[2])
        import math
        yaw = math.degrees(math.atan2(d.y, d.x))
        pitch = math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
        a = sub().spawn_actor_from_class(unreal.SpotLight, loc, unreal.Rotator(0.0, pitch, yaw))
        a.set_actor_label(f"Prod_{h['id']}")
        a.set_folder_path(folder)
        c = a.get_editor_property("spot_light_component")
        c.set_mobility(unreal.ComponentMobility.MOVABLE)
        col = h["color"]
        for k, v in (("intensity_units", unreal.LightUnits.CANDELAS), ("intensity", h["cd"]),
                     ("light_color", unreal.Color(int(col[0] * 255), int(col[1] * 255), int(col[2] * 255), 255)),
                     ("outer_cone_angle", h["cone"]), ("inner_cone_angle", h["cone"] * 0.5),
                     ("attenuation_radius", 20000.0), ("volumetric_scattering_intensity", 0.0),
                     ("cast_shadows", False)):
            setp(c, k, v)
        out.append(a)
    if out:
        log(f"house lights: {len(out)} floods round the bowl, one per slice, aimed at every section")
    return out


def relink_leds(folder, leds):
    n = 0
    for x in actors():
        lab = x.get_actor_label()
        role = LED_ROLES.get(lab[len("Prod_"):]) if lab.startswith("Prod_") else None
        if not role or not isinstance(x, unreal.StaticMeshActor):
            continue
        comp = x.static_mesh_component
        for i, sl in enumerate(comp.get_editor_property("static_mesh").get_editor_property("static_materials")):
            if slot_key({"LED": 1}, str(sl.get_editor_property("material_slot_name"))):
                comp.set_material(i, leds[role])
                n += 1
    if n:
        log(f"LED screens on the show clock ({n} faces)")
    else:
        warn("no LED screens in this level yet: run --steps bowl and they will pick up the show clock")
    riser_leds(leds)


def bind_shows(a, lm, folder):
    """Key the lighting script into every built show (SV_Show_*) in this level and write it out for the crew."""
    if not os.path.exists(a.setlist):
        warn(f"no setlist at {a.setlist}: lights built, no lighting script keyed")
        return
    songs, title = sv_lights.songs_from_setlist(a.setlist)
    script = os.path.join(os.path.dirname(a.setlist), "lighting_script.md")
    real = sv_lights.find_real_lights(actors())
    shows = [x for x in actors() if isinstance(x, unreal.LevelSequenceActor) and x.get_actor_label().startswith("SV_Show_")]
    if not shows:
        sv_lights.write_script(*sv_lights.cue_list(lm, songs)[:2], script, title)
        warn(f"no built show in this level: the lighting script is written ({script}) and the rig runs its walk-in look. "
             "Rebuild the show (build_show.py) and the lights will follow it.")
        return
    for lsa in shows:
        try:
            seq = lsa.get_sequence()
        except Exception:
            seq = lsa.get_editor_property("level_sequence_asset")
        if not seq:
            continue
        fps = seq.get_display_rate().numerator / max(seq.get_display_rate().denominator, 1)
        n = sv_lights.bind(seq, lm, songs, fps, real, log, script, title)
        unreal.EditorAssetLibrary.save_loaded_asset(seq)
        log(f"lighting script keyed into {seq.get_name()}: {n} cues; written to {script}")


def crowd_step(a, kit, src, folder, venue_loc, floor_z_cm):
    """The sold-out crowd (sv_crowd.py): baked fans at every sold seat and on the floor, moving with the show."""
    import types
    import sv_crowd
    clear_sub(f"{folder}/Crowd")
    lm = json.load(open(os.path.join(src, "lights_manifest.json")))
    mpc = sv_lights.ensure_mpc(lm, log)        # adds CrowdEnergy / CrowdHit if the lights step ran before them
    bm = json.load(open(os.path.join(src, "bowl_manifest.json")))
    h = types.SimpleNamespace(unreal=unreal, setp=setp, log=log, warn=warn, tools=tools, sub=sub, custom=custom,
                              Outs=Outs, import_mesh=import_mesh, static_mesh_tools=static_mesh_tools,
                              add_instanced_component=add_instanced_component)
    n = sv_crowd.build(h, a, kit, f"{folder}/Crowd", venue_loc, floor_z_cm, mpc, bm["seat"]["tread_below_seat_m"],
                       structure_kills())
    streaming_pool(1500)
    log(f"crowd built: {n:,} fans. Re-run build_show.py (or the lights step) so the show keys the crowd's energy.")


def streaming_pool(mb):
    """The crowd's 44 move textures stay resident (never streamed), which tips the default 1000 MB texture pool
    over budget. Raise it in the project's DefaultEngine.ini (kept if already bigger)."""
    try:
        ini = os.path.join(unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_config_dir()),
                           "DefaultEngine.ini")
        text = open(ini).read() if os.path.exists(ini) else ""
        m = re.search(r"^r\.Streaming\.PoolSize\s*=\s*(\d+)", text, re.M)
        if m and int(m.group(1)) >= mb:
            return
        if m:
            text = text[:m.start()] + f"r.Streaming.PoolSize={mb}" + text[m.end():]
        elif re.search(r"^\[SystemSettings\]\s*$", text, re.M):
            text = re.sub(r"^\[SystemSettings\]\s*$", f"[SystemSettings]\nr.Streaming.PoolSize={mb}", text, 1, re.M)
        else:
            text = text.rstrip() + f"\n\n[SystemSettings]\nr.Streaming.PoolSize={mb}\n"
        open(ini, "w").write(text)
        log(f"texture streaming pool set to {mb} MB in {ini}")
    except Exception as exc:
        warn(f"could not raise the texture streaming pool ({exc})")


def clear_sub(folder):
    for x in list(actors()):
        f = str(x.get_folder_path())
        if f == folder or f.startswith(folder + "/"):
            sub().destroy_actor(x)


def deck_top_m(kit):
    for e in kit.get("elements", []):
        if e.get("id") in ("main_deck", "deck", "main") or (e.get("kind") == "deck" and "main" in str(e.get("id", ""))):
            return float(e.get("z", 0.0)) + float(e.get("h", 0.0))
    m = kit.get("marks", {})
    c = m.get("center") if isinstance(m, dict) else next((k for k in m if k.get("id") == "center"), None)
    if isinstance(c, dict):
        return float(c.get("z", 2.5))
    if isinstance(c, (list, tuple)) and len(c) > 2:
        return float(c[2])
    return 2.5


def main():
    global STEEL_MANIFEST, LED_ZERO_CM, IMAG_LIVE
    a = args()
    IMAG_LIVE = a.imag == "live"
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
    LED_ZERO_CM = floor_z_cm + deck_top_m(kit) * 100.0
    REEL_CANVAS.update(reel_canvas(kit))

    eal = unreal.EditorAssetLibrary
    keep = not ({"floor", "bowl", "steel", "lights"} <= steps)
    if steps <= {"led", "crowd"} and all(eal.does_asset_exist(f"{MAT}/MI_Prod_{slot}") for slot in SURFACES):
        # only the LED screens or the crowd: keep the surface finishes as they are (and the look step's detail)
        mats = {slot: eal.load_asset(f"{MAT}/MI_Prod_{slot}") for slot in SURFACES}
    else:
        # a run that rebuilds only part of the show keeps the finishes the rest of it wears and adds the new ones
        master = surface_master(keep)
        mats = {slot: surface(master, slot, keep) for slot in SURFACES}
    if steps & {"floor", "steel", "lights", "exterior"}:
        special = special_materials(keep)
        for slot in list(GLOWS) + list(PRINTS) + ["Screen"]:     # a missing one falls back to a plain finish
            mats[slot] = special.get(slot) or mats["Drape" if slot in PRINTS else "Console"]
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

    if "exterior" in steps:
        clear_sub(f"{folder}/Exterior")
        n = exterior_step(a, kit, src, folder, venue_loc, mats)
        les.save_current_level()
        log(f"exterior built: entry gates A to F, merch and food rows, the tour's truck compound, {n} floodlights.")

    if "lights" in steps:
        clear_sub(f"{folder}/Lights")
        lights_step(a, kit, src, folder, venue_loc, floor_z_cm, mats)
        les.save_current_level()

    if "crowd" in steps:
        crowd_step(a, kit, src, folder, venue_loc, floor_z_cm)
        les.save_current_level()

    if "led" in steps and "bowl" not in steps:
        led_step(a, kit, src, folder, venue_loc, floor_z_cm, mats)
        les.save_current_level()
        log("LED screens renewed: ribbon boards, sky board, stage screens and their cabinet frames.")

    if "bowl" in steps:
        clear_sub(f"{folder}/Bowl")
        clear_sub(f"{folder}/IMAG")
        n = bowl_step(a, kit, src, folder, venue_loc, floor_z_cm, mats)
        les.save_current_level()
        log(f"bowl built: {n:,} seats, ribbon boards, sky board and stage LED. Press Play.")

    apply_imag_mode()
    les.save_current_level()


main()
